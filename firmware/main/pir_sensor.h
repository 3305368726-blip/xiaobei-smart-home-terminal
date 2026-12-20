#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

#define PIR_DEBOUNCE_MS 300
#define PIR_DISPLAY_HOLD_MS 3000
#define PIR_DEFAULT_OFF_DELAY_MS 120000

typedef struct {
    bool raw_detected;
    bool trigger_detected;
    bool occupied;
    uint64_t last_motion_age_ms;
    uint32_t off_delay_ms;
} pir_sensor_snapshot_t;

esp_err_t pir_sensor_init(void);
void pir_sensor_update(void);
bool pir_sensor_raw_detected(void);
bool pir_sensor_display_occupied(void);
bool pir_sensor_motion_detected(void);
bool pir_sensor_occupied(void);
uint64_t pir_sensor_last_motion_age_ms(void);
void pir_sensor_set_off_delay_ms(uint32_t off_delay_ms);
void pir_sensor_get_snapshot(pir_sensor_snapshot_t *snapshot);
