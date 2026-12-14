#include "board.h"

#include <stdbool.h>

#include "board_config.h"
#include "driver/gpio.h"
#include "display.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "board";
static board_button_callback_t s_button_callback;
static void *s_button_user_ctx;

esp_err_t board_init(void)
{
    gpio_config_t button_config = {
        .pin_bit_mask = 1ULL << PIN_BUTTON,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_RETURN_ON_ERROR(gpio_config(&button_config), TAG, "button GPIO");
    board_set_state(BOARD_STATE_IDLE);
    return ESP_OK;
}

void board_set_state(board_state_t state)
{
    display_set_state(state);
}

static void button_task(void *argument)
{
    (void)argument;
    bool stable_pressed = false;
    bool candidate_pressed = false;
    int64_t candidate_since_us = 0;
    int64_t pressed_since_us = 0;
    bool long_press_sent = false;

    for (;;) {
        bool pressed = gpio_get_level(PIN_BUTTON) == 1;
        int64_t now_us = esp_timer_get_time();
        if (pressed != candidate_pressed) {
            candidate_pressed = pressed;
            candidate_since_us = now_us;
        }

        if (candidate_pressed != stable_pressed && now_us - candidate_since_us >= 30000) {
            stable_pressed = candidate_pressed;
            if (stable_pressed) {
                pressed_since_us = now_us;
                long_press_sent = false;
                s_button_callback(BOARD_BUTTON_PRESSED, s_button_user_ctx);
            } else {
                s_button_callback(BOARD_BUTTON_RELEASED, s_button_user_ctx);
            }
        }

        if (stable_pressed && !long_press_sent && now_us - pressed_since_us >= 5000000) {
            long_press_sent = true;
            s_button_callback(BOARD_BUTTON_LONG_PRESS, s_button_user_ctx);
        }

        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

esp_err_t board_button_start(board_button_callback_t callback, void *user_ctx)
{
    if (callback == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    s_button_callback = callback;
    s_button_user_ctx = user_ctx;
    BaseType_t created = xTaskCreate(
        button_task,
        "button",
        3072,
        NULL,
        6,
        NULL
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

