#pragma once

#include <stdint.h>

#include "esp_err.h"

typedef enum {
    BOARD_STATE_IDLE,
    BOARD_STATE_RECORDING,
    BOARD_STATE_THINKING,
    BOARD_STATE_SPEAKING,
    BOARD_STATE_MUSIC,
    BOARD_STATE_ERROR,
    BOARD_STATE_OFFLINE,
} board_state_t;

typedef enum {
    BOARD_BUTTON_PRESSED,
    BOARD_BUTTON_RELEASED,
    BOARD_BUTTON_LONG_PRESS,
} board_button_event_t;

typedef void (*board_button_callback_t)(board_button_event_t event, void *user_ctx);

esp_err_t board_init(void);
esp_err_t board_button_start(board_button_callback_t callback, void *user_ctx);
void board_set_state(board_state_t state);

