#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

typedef struct {
    bool valid;
    uint32_t age_ms;
    float temperature_c;
    float humidity_pct;
    uint32_t error_count;
} dht22_reading_t;

esp_err_t dht22_init(void);
esp_err_t dht22_get_latest(dht22_reading_t *reading);
