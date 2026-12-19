#pragma once

#include "board.h"
#include "esp_err.h"

typedef enum {
    DISPLAY_PAGE_DATA,
    DISPLAY_PAGE_FACE,
    DISPLAY_PAGE_ANSWER,
} display_page_t;

esp_err_t display_init(void);
void display_set_state(board_state_t state);
void display_set_page(display_page_t page);
display_page_t display_get_page(void);

