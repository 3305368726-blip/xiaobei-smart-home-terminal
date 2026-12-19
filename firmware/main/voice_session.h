#pragma once

#include "esp_err.h"

typedef enum {
    VOICE_IDLE,
    VOICE_RECORDING,
    VOICE_THINKING,
    VOICE_SPEAKING,
    VOICE_MUSIC,
    VOICE_ERROR,
} voice_state_t;

esp_err_t voice_session_init(void);
voice_state_t voice_session_get_state(void);

