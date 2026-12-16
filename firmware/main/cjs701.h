#pragma once

#include <stdbool.h>
#include <stddef.h>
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

typedef struct {
    uint32_t rx_bytes;
    uint32_t valid_frames;
    uint32_t checksum_errors;
    uint32_t parse_errors;
    uint32_t last_rx_age_ms;
    bool has_rx;
    size_t tail_len;
    uint8_t tail[24];
} cjs701_diagnostics_t;

esp_err_t cjs701_init(void);
esp_err_t cjs701_get_latest(cjs701_reading_t *reading);
esp_err_t cjs701_parse_frame(const uint8_t frame[18]);
esp_err_t cjs701_parse_frame_preview(
    const uint8_t frame[18],
    cjs701_reading_t *reading
);
void cjs701_get_diagnostics(cjs701_diagnostics_t *diagnostics);
