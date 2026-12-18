#include "vacuum_servo.h"

#include <stdint.h>

#include "board_config.h"
#include "driver/ledc.h"
#include "esp_check.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define SERVO_LEDC_MODE LEDC_LOW_SPEED_MODE
#define SERVO_LEDC_TIMER LEDC_TIMER_0
#define SERVO_LEDC_CHANNEL LEDC_CHANNEL_0
#define SERVO_PWM_RESOLUTION_BITS 14
#define SERVO_PWM_MAX_DUTY ((1u << SERVO_PWM_RESOLUTION_BITS) - 1u)
#define SERVO_FREQUENCY_HZ 50
#define SERVO_PERIOD_US 20000
#define SERVO_CENTER_US 1500
#define SERVO_SWEEP_MIN_US 800
#define SERVO_SWEEP_MAX_US 2200
#define SERVO_SWEEP_STEP_US 20
#define SERVO_UPDATE_PERIOD_MS 20

static const char *TAG = "vacuum_servo";
static volatile bool s_enabled;
static volatile uint32_t s_pulse_us = SERVO_CENTER_US;
static volatile int s_direction = 1;

static uint32_t pulse_to_duty(uint32_t pulse_us)
{
    if (pulse_us < 500) {
        pulse_us = 500;
    } else if (pulse_us > 2500) {
        pulse_us = 2500;
    }
    return (
        (uint32_t)(((uint64_t)pulse_us * SERVO_PWM_MAX_DUTY + SERVO_PERIOD_US / 2) /
                   SERVO_PERIOD_US)
    );
}

static esp_err_t write_pulse(uint32_t pulse_us)
{
    ESP_RETURN_ON_ERROR(
        ledc_set_duty(SERVO_LEDC_MODE, SERVO_LEDC_CHANNEL, pulse_to_duty(pulse_us)),
        TAG,
        "set duty"
    );
    return ledc_update_duty(SERVO_LEDC_MODE, SERVO_LEDC_CHANNEL);
}

static void servo_task(void *argument)
{
    (void)argument;
    for (;;) {
        if (s_enabled) {
            int32_t next = (int32_t)s_pulse_us + s_direction * SERVO_SWEEP_STEP_US;
            if (next >= SERVO_SWEEP_MAX_US) {
                next = SERVO_SWEEP_MAX_US;
                s_direction = -1;
            } else if (next <= SERVO_SWEEP_MIN_US) {
                next = SERVO_SWEEP_MIN_US;
                s_direction = 1;
            }
            s_pulse_us = (uint32_t)next;
            esp_err_t result = write_pulse(s_pulse_us);
            if (result != ESP_OK) {
                ESP_LOGW(TAG, "pulse update failed: %s", esp_err_to_name(result));
            }
        } else if (s_pulse_us != SERVO_CENTER_US) {
            s_pulse_us = SERVO_CENTER_US;
            esp_err_t result = write_pulse(SERVO_CENTER_US);
            if (result != ESP_OK) {
                ESP_LOGW(TAG, "center update failed: %s", esp_err_to_name(result));
            }
        }
        vTaskDelay(pdMS_TO_TICKS(SERVO_UPDATE_PERIOD_MS));
    }
}

esp_err_t vacuum_servo_init(void)
{
    ledc_timer_config_t timer = {
        .speed_mode = SERVO_LEDC_MODE,
        .duty_resolution = LEDC_TIMER_14_BIT,
        .timer_num = SERVO_LEDC_TIMER,
        .freq_hz = SERVO_FREQUENCY_HZ,
        .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_RETURN_ON_ERROR(ledc_timer_config(&timer), TAG, "timer");

    ledc_channel_config_t channel = {
        .gpio_num = PIN_VACUUM_SERVO,
        .speed_mode = SERVO_LEDC_MODE,
        .channel = SERVO_LEDC_CHANNEL,
        .intr_type = LEDC_INTR_DISABLE,
        .timer_sel = SERVO_LEDC_TIMER,
        .duty = pulse_to_duty(SERVO_CENTER_US),
        .hpoint = 0,
    };
    ESP_RETURN_ON_ERROR(ledc_channel_config(&channel), TAG, "channel");
    s_enabled = false;
    s_pulse_us = SERVO_CENTER_US;

    BaseType_t created = xTaskCreate(
        servo_task,
        "vacuum_servo",
        3072,
        NULL,
        4,
        NULL
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

esp_err_t vacuum_servo_set(bool enabled)
{
    s_enabled = enabled;
    if (enabled) {
        s_pulse_us = SERVO_SWEEP_MIN_US;
        s_direction = 1;
    } else {
        s_pulse_us = SERVO_CENTER_US;
    }
    return ESP_OK;
}

bool vacuum_servo_get(void)
{
    return s_enabled;
}
