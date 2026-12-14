#pragma once

#include "board.h"
#include "esp_err.h"

esp_err_t display_init(void);
void display_set_state(board_state_t state);

