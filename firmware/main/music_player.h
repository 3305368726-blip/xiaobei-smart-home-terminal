#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

typedef void (*music_player_finished_callback_t)(void);

esp_err_t music_player_init(music_player_finished_callback_t finished_callback);
esp_err_t music_player_play(const char *stream_url, const char *title);
void music_player_stop(void);
void music_player_wait_stopped(uint32_t timeout_ms);
bool music_player_is_playing(void);
