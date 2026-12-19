#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    SCREEN_MODE_DATA,
    SCREEN_MODE_FACE,
    SCREEN_MODE_ANSWER,
} screen_mode_t;

void screen_mode_init(void);
void screen_mode_on_response(bool show_as_answer);
void screen_mode_on_activity_end(void);
void screen_mode_set_manual(screen_mode_t mode);
void screen_mode_on_error(void);
void screen_mode_tick(int64_t now_ms);
screen_mode_t screen_mode_current(void);
const char *screen_mode_name(screen_mode_t mode);
