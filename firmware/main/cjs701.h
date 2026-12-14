#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

typedef struct {
    bool valid;
    uint32_t age_ms;
    float hcho_mg_m3;
    float tvoc_mg_m3;
    uint16_t eco2_ppm;
    float temp_c;
    float humidity_pct;
    uint16_t aqi;
    float eco_ppm;
} cjs701_reading_t;

esp_err_t cjs701_init(void);
esp_err_t cjs701_get_latest(cjs701_reading_t *reading);
esp_err_t cjs701_parse_frame(const uint8_t frame[18]);
