#include "screen_mode.h"

#include "display.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"

#define ANSWER_RETURN_TIMEOUT_MS 30000

static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static bool s_initialized;
static screen_mode_t s_base_mode = SCREEN_MODE_DATA;
static screen_mode_t s_current_mode = SCREEN_MODE_DATA;
static bool s_auto_answer;
static int64_t s_return_at_ms;

static int64_t monotonic_ms(void)
{
    return esp_timer_get_time() / 1000;
}

static display_page_t display_page_for(screen_mode_t mode)
{
    switch (mode) {
    case SCREEN_MODE_FACE:
        return DISPLAY_PAGE_FACE;
    case SCREEN_MODE_ANSWER:
        return DISPLAY_PAGE_ANSWER;
    case SCREEN_MODE_DATA:
    default:
        return DISPLAY_PAGE_DATA;
    }
}

static void apply_mode(screen_mode_t mode)
{
    display_set_page(display_page_for(mode));
}

void screen_mode_init(void)
{
    screen_mode_t mode;
    taskENTER_CRITICAL(&s_lock);
    if (!s_initialized) {
        s_initialized = true;
        s_base_mode = SCREEN_MODE_DATA;
        s_current_mode = SCREEN_MODE_DATA;
        s_auto_answer = false;
        s_return_at_ms = 0;
    }
    mode = s_current_mode;
    taskEXIT_CRITICAL(&s_lock);
    apply_mode(mode);
}

void screen_mode_on_response(bool show_as_answer)
{
    if (!show_as_answer) {
        return;
    }
    taskENTER_CRITICAL(&s_lock);
    s_current_mode = SCREEN_MODE_ANSWER;
    s_auto_answer = true;
    s_return_at_ms = 0;
    screen_mode_t mode = s_current_mode;
    taskEXIT_CRITICAL(&s_lock);
    apply_mode(mode);
}

void screen_mode_on_activity_end(void)
{
    int64_t deadline = monotonic_ms() + ANSWER_RETURN_TIMEOUT_MS;
    taskENTER_CRITICAL(&s_lock);
    if (s_current_mode == SCREEN_MODE_ANSWER && s_auto_answer) {
        s_return_at_ms = deadline;
    }
    taskEXIT_CRITICAL(&s_lock);
}

void screen_mode_set_manual(screen_mode_t mode)
{
    taskENTER_CRITICAL(&s_lock);
    s_current_mode = mode;
    s_auto_answer = false;
    s_return_at_ms = 0;
    if (mode == SCREEN_MODE_DATA || mode == SCREEN_MODE_FACE) {
        s_base_mode = mode;
    }
    taskEXIT_CRITICAL(&s_lock);
    apply_mode(mode);
}

void screen_mode_on_error(void)
{
    int64_t deadline = monotonic_ms() + ANSWER_RETURN_TIMEOUT_MS;
    taskENTER_CRITICAL(&s_lock);
    if (s_current_mode == SCREEN_MODE_ANSWER && s_auto_answer) {
        s_return_at_ms = deadline;
    }
    taskEXIT_CRITICAL(&s_lock);
}

void screen_mode_tick(int64_t now_ms)
{
    bool changed = false;
    screen_mode_t next_mode = SCREEN_MODE_DATA;
    taskENTER_CRITICAL(&s_lock);
    if (s_auto_answer && s_return_at_ms > 0 && now_ms >= s_return_at_ms) {
        s_current_mode = s_base_mode;
        s_auto_answer = false;
        s_return_at_ms = 0;
        next_mode = s_current_mode;
        changed = true;
    }
    taskEXIT_CRITICAL(&s_lock);
    if (changed) {
        apply_mode(next_mode);
    }
}

screen_mode_t screen_mode_current(void)
{
    taskENTER_CRITICAL(&s_lock);
    screen_mode_t mode = s_current_mode;
    taskEXIT_CRITICAL(&s_lock);
    return mode;
}

const char *screen_mode_name(screen_mode_t mode)
{
    switch (mode) {
    case SCREEN_MODE_FACE:
        return "face";
    case SCREEN_MODE_ANSWER:
        return "answer";
    case SCREEN_MODE_DATA:
    default:
        return "data";
    }
}
