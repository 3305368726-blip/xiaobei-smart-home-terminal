#include "pir_sensor.h"

#include "board_config.h"
#include "driver/gpio.h"
#include "esp_check.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"

static const char *TAG = "pir";
static portMUX_TYPE s_state_lock = portMUX_INITIALIZER_UNLOCKED;
static int64_t s_high_since_us = -1;
static int64_t s_last_raw_high_us = -1;
static int64_t s_last_motion_us = -1;
static bool s_raw_detected;
static bool s_trigger_detected;
static bool s_occupied;
static uint32_t s_off_delay_ms = PIR_DEFAULT_OFF_DELAY_MS;

static uint64_t age_ms(int64_t now_us, int64_t previous_us)
{
    if (previous_us < 0 || now_us < previous_us) {
        return UINT64_MAX;
    }
    return (uint64_t)(now_us - previous_us) / 1000ULL;
}

esp_err_t pir_sensor_init(void)
{
    gpio_config_t config = {
        .pin_bit_mask = 1ULL << PIN_PIR,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_RETURN_ON_ERROR(gpio_config(&config), TAG, "PIR GPIO");

    taskENTER_CRITICAL(&s_state_lock);
    s_high_since_us = -1;
    s_last_raw_high_us = -1;
    s_last_motion_us = -1;
    s_raw_detected = false;
    s_trigger_detected = false;
    s_occupied = false;
    s_off_delay_ms = PIR_DEFAULT_OFF_DELAY_MS;
    taskEXIT_CRITICAL(&s_state_lock);
    return ESP_OK;
}

void pir_sensor_update(void)
{
    const bool raw_detected = gpio_get_level(PIN_PIR) == 1;
    const int64_t now_us = esp_timer_get_time();

    taskENTER_CRITICAL(&s_state_lock);
    s_raw_detected = raw_detected;
    if (raw_detected) {
        s_last_raw_high_us = now_us;
        if (s_high_since_us < 0) {
            s_high_since_us = now_us;
        }
        if (now_us - s_high_since_us >= (int64_t)PIR_DEBOUNCE_MS * 1000LL) {
            s_trigger_detected = true;
            s_last_motion_us = now_us;
            s_occupied = true;
        }
    } else {
        s_high_since_us = -1;
        s_trigger_detected = false;
    }

    if (
        s_occupied &&
        s_last_motion_us >= 0 &&
        now_us - s_last_motion_us >= (int64_t)s_off_delay_ms * 1000LL
    ) {
        s_occupied = false;
    }
    taskEXIT_CRITICAL(&s_state_lock);
}

bool pir_sensor_raw_detected(void)
{
    taskENTER_CRITICAL(&s_state_lock);
    const bool detected = s_raw_detected;
    taskEXIT_CRITICAL(&s_state_lock);
    return detected;
}

bool pir_sensor_display_occupied(void)
{
    const int64_t now_us = esp_timer_get_time();
    taskENTER_CRITICAL(&s_state_lock);
    const uint64_t raw_age_ms = age_ms(now_us, s_last_raw_high_us);
    const bool display_occupied =
        s_raw_detected ||
        (raw_age_ms != UINT64_MAX && raw_age_ms < PIR_DISPLAY_HOLD_MS);
    taskEXIT_CRITICAL(&s_state_lock);
    return display_occupied;
}

bool pir_sensor_motion_detected(void)
{
    taskENTER_CRITICAL(&s_state_lock);
    const bool detected = s_trigger_detected;
    taskEXIT_CRITICAL(&s_state_lock);
    return detected;
}

bool pir_sensor_occupied(void)
{
    pir_sensor_snapshot_t snapshot;
    pir_sensor_get_snapshot(&snapshot);
    return snapshot.occupied;
}

uint64_t pir_sensor_last_motion_age_ms(void)
{
    pir_sensor_snapshot_t snapshot;
    pir_sensor_get_snapshot(&snapshot);
    return snapshot.last_motion_age_ms;
}

void pir_sensor_set_off_delay_ms(uint32_t off_delay_ms)
{
    if (off_delay_ms < 1000U) {
        off_delay_ms = 1000U;
    }
    taskENTER_CRITICAL(&s_state_lock);
    s_off_delay_ms = off_delay_ms;
    taskEXIT_CRITICAL(&s_state_lock);
}

void pir_sensor_get_snapshot(pir_sensor_snapshot_t *snapshot)
{
    if (snapshot == NULL) {
        return;
    }
    const int64_t now_us = esp_timer_get_time();
    taskENTER_CRITICAL(&s_state_lock);
    const uint64_t last_motion_age_ms = age_ms(now_us, s_last_motion_us);
    const bool still_occupied =
        s_occupied &&
        last_motion_age_ms != UINT64_MAX &&
        last_motion_age_ms < (uint64_t)s_off_delay_ms;
    *snapshot = (pir_sensor_snapshot_t){
        .raw_detected = s_raw_detected,
        .trigger_detected = s_trigger_detected,
        .occupied = still_occupied,
        .last_motion_age_ms = last_motion_age_ms,
        .off_delay_ms = s_off_delay_ms,
    };
    taskEXIT_CRITICAL(&s_state_lock);
}
