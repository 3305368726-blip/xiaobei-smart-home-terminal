#pragma once

#include <stdint.h>

#include "esp_err.h"

typedef struct {
    int raw;
    int millivolts;
} light_sensor_reading_t;

esp_err_t light_sensor_init(void);
esp_err_t light_sensor_read(light_sensor_reading_t *reading);
