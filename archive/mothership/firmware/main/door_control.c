/* Archived door-control implementation. */
#include "door_control.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "board_config.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_check.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "nvs.h"

#define SERVO_FREQ_HZ 50
#define SERVO_RESOLUTION LEDC_TIMER_14_BIT
#define SERVO_DUTY_MAX ((1U << 14) - 1U)
#define SERVO_PERIOD_US 20000
#define DOOR_MOVE_TIMEOUT_MS 5000
#define LIMIT_STABLE_MS 120
#define DOOR_TASK_STACK 4096

static const char *TAG = "door";

typedef struct {
    door_action_t action;
    char operation_id[48];
} door_request_t;

static QueueHandle_t s_queue;
static door_event_callback_t s_callback;
static void *s_callback_ctx;
static portMUX_TYPE s_state_lock = portMUX_INITIALIZER_UNLOCKED;
static door_snapshot_t s_state;
static uint32_t s_left_closed_pulse = 1000;
static uint32_t s_left_open_pulse = 2000;
static uint32_t s_right_closed_pulse = 1000;
static uint32_t s_right_open_pulse = 2000;

static void emit_event(door_event_type_t type, door_action_t action, const char *id, const char *reason)
{
    if (s_callback == NULL) {
        return;
    }
    door_event_t event = {
        .type = type,
        .action = action,
    };
    snprintf(event.operation_id, sizeof(event.operation_id), "%s", id == NULL ? "" : id);
    snprintf(event.reason, sizeof(event.reason), "%s", reason == NULL ? "" : reason);
    s_callback(&event, s_callback_ctx);
}

static bool active_low(gpio_num_t pin)
{
    return gpio_get_level(pin) == 0;
}

static bool emergency_active(void)
{
    return active_low(PIN_EMERGENCY);
}

static void update_emergency(void)
{
    bool emergency = emergency_active();
    portENTER_CRITICAL(&s_state_lock);
    s_state.emergency = emergency;
    portEXIT_CRITICAL(&s_state_lock);
}

static void configure_input(gpio_num_t pin)
{
    gpio_config_t config = {
        .pin_bit_mask = 1ULL << pin,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&config));
}

static uint32_t pulse_to_duty(uint32_t pulse_us)
{
    if (pulse_us < 400) {
        pulse_us = 400;
    } else if (pulse_us > 2600) {
        pulse_us = 2600;
    }
    return (pulse_us * SERVO_DUTY_MAX) / SERVO_PERIOD_US;
}

static void set_servo_pulse(ledc_channel_t channel, uint32_t pulse_us)
{
    ledc_set_duty(LEDC_LOW_SPEED_MODE, channel, pulse_to_duty(pulse_us));
    ledc_update_duty(LEDC_LOW_SPEED_MODE, channel);
}

static void stop_servos(void)
{
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, 0);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_1, 0);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_1);
}

static void set_both_states(door_state_t left, door_state_t right)
{
    portENTER_CRITICAL(&s_state_lock);
    s_state.left = left;
    s_state.right = right;
    portEXIT_CRITICAL(&s_state_lock);
}

static bool target_reached(door_action_t action)
{
    if (action == DOOR_ACTION_OPEN) {
        return active_low(PIN_LEFT_OPEN_LIMIT) && active_low(PIN_RIGHT_OPEN_LIMIT);
    }
    return active_low(PIN_LEFT_CLOSED_LIMIT) && active_low(PIN_RIGHT_CLOSED_LIMIT);
}

static void apply_target(door_action_t action)
{
    if (action == DOOR_ACTION_OPEN) {
        set_servo_pulse(LEDC_CHANNEL_0, s_left_open_pulse);
        set_servo_pulse(LEDC_CHANNEL_1, s_right_open_pulse);
    } else {
        set_servo_pulse(LEDC_CHANNEL_0, s_left_closed_pulse);
        set_servo_pulse(LEDC_CHANNEL_1, s_right_closed_pulse);
    }
}

static void door_task(void *argument)
{
    (void)argument;
    door_request_t request;
    for (;;) {
        if (xQueueReceive(s_queue, &request, portMAX_DELAY) != pdTRUE) {
            continue;
        }

        update_emergency();
        if (emergency_active()) {
            set_both_states(DOOR_STATE_FAULT, DOOR_STATE_FAULT);
            emit_event(DOOR_EVENT_FAILED, request.action, request.operation_id, "emergency stop");
            continue;
        }
        if (target_reached(request.action)) {
            door_state_t target = request.action == DOOR_ACTION_OPEN
                                      ? DOOR_STATE_OPEN
                                      : DOOR_STATE_CLOSED;
            set_both_states(target, target);
            emit_event(DOOR_EVENT_COMPLETED, request.action, request.operation_id, "");
            continue;
        }

        if (request.action == DOOR_ACTION_OPEN) {
            set_both_states(DOOR_STATE_OPENING, DOOR_STATE_OPENING);
        } else {
            set_both_states(DOOR_STATE_CLOSING, DOOR_STATE_CLOSING);
        }
        emit_event(DOOR_EVENT_STARTED, request.action, request.operation_id, "");
        apply_target(request.action);

        TickType_t deadline = xTaskGetTickCount() + pdMS_TO_TICKS(DOOR_MOVE_TIMEOUT_MS);
        TickType_t stable_since = 0;
        bool reached = false;
        while (xTaskGetTickCount() < deadline) {
            if (emergency_active()) {
                break;
            }
            if (target_reached(request.action)) {
                if (stable_since == 0) {
                    stable_since = xTaskGetTickCount();
                }
                if ((xTaskGetTickCount() - stable_since) >= pdMS_TO_TICKS(LIMIT_STABLE_MS)) {
                    reached = true;
                    break;
                }
            } else {
                stable_since = 0;
            }
            vTaskDelay(pdMS_TO_TICKS(20));
        }

        stop_servos();
        update_emergency();
        if (reached) {
            door_state_t target = request.action == DOOR_ACTION_OPEN
                                      ? DOOR_STATE_OPEN
                                      : DOOR_STATE_CLOSED;
            set_both_states(target, target);
            emit_event(DOOR_EVENT_COMPLETED, request.action, request.operation_id, "");
        } else {
            set_both_states(DOOR_STATE_FAULT, DOOR_STATE_FAULT);
            emit_event(
                DOOR_EVENT_FAILED,
                request.action,
                request.operation_id,
                emergency_active() ? "emergency stop" : "door movement timeout"
            );
        }
    }
}

static uint32_t read_pulse(nvs_handle_t handle, const char *key, uint32_t fallback)
{
    int32_t value = 0;
    if (nvs_get_i32(handle, key, &value) != ESP_OK) {
        return fallback;
    }
    if (value < 400 || value > 2600) {
        return fallback;
    }
    return (uint32_t)value;
}

void door_control_reload_calibration(void)
{
    nvs_handle_t handle;
    if (nvs_open("xiaobei", NVS_READONLY, &handle) != ESP_OK) {
        return;
    }
    s_left_closed_pulse = read_pulse(handle, "door_l_close_us", 1000);
    s_left_open_pulse = read_pulse(handle, "door_l_open_us", 2000);
    s_right_closed_pulse = read_pulse(handle, "door_r_close_us", 1000);
    s_right_open_pulse = read_pulse(handle, "door_r_open_us", 2000);
    nvs_close(handle);
}

esp_err_t door_control_init(door_event_callback_t callback, void *user_ctx)
{
    s_callback = callback;
    s_callback_ctx = user_ctx;
    s_state = (door_snapshot_t){
        .left = DOOR_STATE_UNKNOWN,
        .right = DOOR_STATE_UNKNOWN,
        .emergency = false,
    };

    configure_input(PIN_LEFT_OPEN_LIMIT);
    configure_input(PIN_LEFT_CLOSED_LIMIT);
    configure_input(PIN_RIGHT_OPEN_LIMIT);
    configure_input(PIN_RIGHT_CLOSED_LIMIT);
    configure_input(PIN_EMERGENCY);

    ledc_timer_config_t timer = {
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .duty_resolution = SERVO_RESOLUTION,
        .timer_num = LEDC_TIMER_0,
        .freq_hz = SERVO_FREQ_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_RETURN_ON_ERROR(ledc_timer_config(&timer), TAG, "servo timer");

    ledc_channel_config_t left = {
        .gpio_num = PIN_SERVO_LEFT,
        .speed_mode = LEDC_LOW_SPEED_MODE,
        .channel = LEDC_CHANNEL_0,
        .intr_type = LEDC_INTR_DISABLE,
        .timer_sel = LEDC_TIMER_0,
        .duty = 0,
        .hpoint = 0,
    };
    ledc_channel_config_t right = left;
    right.gpio_num = PIN_SERVO_RIGHT;
    right.channel = LEDC_CHANNEL_1;
    ESP_RETURN_ON_ERROR(ledc_channel_config(&left), TAG, "left servo PWM");
    ESP_RETURN_ON_ERROR(ledc_channel_config(&right), TAG, "right servo PWM");

    door_control_reload_calibration();
    update_emergency();
    s_queue = xQueueCreate(4, sizeof(door_request_t));
    if (s_queue == NULL) {
        return ESP_ERR_NO_MEM;
    }
    BaseType_t created = xTaskCreate(door_task, "door_control", DOOR_TASK_STACK, NULL, 6, NULL);
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

bool door_control_request(door_action_t action, const char *operation_id, char *reason, size_t reason_size)
{
    update_emergency();
    door_snapshot_t snapshot = door_control_snapshot();
    if (snapshot.emergency) {
        snprintf(reason, reason_size, "emergency stop is active");
        return false;
    }
    if (snapshot.left == DOOR_STATE_OPENING || snapshot.left == DOOR_STATE_CLOSING ||
        snapshot.right == DOOR_STATE_OPENING || snapshot.right == DOOR_STATE_CLOSING) {
        snprintf(reason, reason_size, "doors are already moving");
        return false;
    }
    door_request_t request = {.action = action};
    snprintf(request.operation_id, sizeof(request.operation_id), "%s", operation_id == NULL ? "" : operation_id);
    if (xQueueSend(s_queue, &request, 0) != pdTRUE) {
        snprintf(reason, reason_size, "door command queue is full");
        return false;
    }
    reason[0] = '\0';
    return true;
}

door_snapshot_t door_control_snapshot(void)
{
    portENTER_CRITICAL(&s_state_lock);
    door_snapshot_t snapshot = s_state;
    portEXIT_CRITICAL(&s_state_lock);
    return snapshot;
}

const char *door_state_name(door_state_t state)
{
    switch (state) {
    case DOOR_STATE_CLOSED:
        return "closed";
    case DOOR_STATE_OPENING:
        return "opening";
    case DOOR_STATE_OPEN:
        return "open";
    case DOOR_STATE_CLOSING:
        return "closing";
    case DOOR_STATE_FAULT:
        return "fault";
    default:
        return "unknown";
    }
}

void door_control_simulate(bool open)
{
    stop_servos();
    door_state_t target = open ? DOOR_STATE_OPEN : DOOR_STATE_CLOSED;
    set_both_states(target, target);
    ESP_LOGW(TAG, "bench simulation: doors=%s", door_state_name(target));
}
