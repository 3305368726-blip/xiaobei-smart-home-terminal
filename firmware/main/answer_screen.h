#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

#define ANSWER_SCREEN_WIDTH 128
#define ANSWER_SCREEN_HEIGHT 136
#define ANSWER_SCREEN_BYTES (ANSWER_SCREEN_WIDTH * ANSWER_SCREEN_HEIGHT / 8)
#define ANSWER_SCREEN_MAX_PAGES 4
#define ANSWER_SCREEN_TURN_ID_MAX 48

esp_err_t answer_screen_init(void);
esp_err_t answer_screen_begin(const char *turn_id);
esp_err_t answer_screen_store_page(
    const char *turn_id,
    uint8_t page_index,
    uint8_t page_count,
    const uint8_t *pixels,
    size_t length
);
const uint8_t *answer_screen_get_page(uint8_t index, uint8_t *page_count);
bool answer_screen_pages_ready(uint8_t *page_count);
uint32_t answer_screen_generation(void);
void answer_screen_clear(void);
