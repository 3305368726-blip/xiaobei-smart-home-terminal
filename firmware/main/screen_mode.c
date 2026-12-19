#include "screen_mode.h"

#include "display.h"
#include "esp_timer.h"

#define ANSWER_RETURN_TIMEOUT_MS 30000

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

static void apply_current_mode(void)
{
    display_set_page(display_page_for(s_current_mode));
}

void screen_mode_init(void)
{
    if (s_initialized) {
        apply_current_mode();
        return;
    }
    s_initialized = true;
    s_base_mode = SCREEN_MODE_DATA;
    s_current_mode = SCREEN_MODE_DATA;
    s_auto_answer = false;
    s_return_at_ms = 0;
    apply_current_mode();
}

void screen_mode_on_response(bool show_as_answer)
{
    if (!show_as_answer) {
        return;
    }
    s_current_mode = SCREEN_MODE_ANSWER;
    s_auto_answer = true;
    s_return_at_ms = 0;
    apply_current_mode();
}

void screen_mode_on_activity_end(void)
{
    if (s_current_mode == SCREEN_MODE_ANSWER && s_auto_answer) {
        s_return_at_ms = monotonic_ms() + ANSWER_RETURN_TIMEOUT_MS;
    }
}

void screen_mode_set_manual(screen_mode_t mode)
{
    s_current_mode = mode;
    s_auto_answer = false;
    s_return_at_ms = 0;
    if (mode == SCREEN_MODE_DATA || mode == SCREEN_MODE_FACE) {
        s_base_mode = mode;
    }
    apply_current_mode();
}

void screen_mode_on_error(void)
{
    if (s_current_mode == SCREEN_MODE_ANSWER && s_auto_answer) {
        s_return_at_ms = monotonic_ms() + ANSWER_RETURN_TIMEOUT_MS;
    }
}

void screen_mode_tick(int64_t now_ms)
{
    if (!s_auto_answer || s_return_at_ms <= 0 || now_ms < s_return_at_ms) {
        return;
    }
    s_current_mode = s_base_mode;
    s_auto_answer = false;
    s_return_at_ms = 0;
    apply_current_mode();
}

screen_mode_t screen_mode_current(void)
{
    return s_current_mode;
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
