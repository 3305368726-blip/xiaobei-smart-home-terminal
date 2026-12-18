#include "living_light.h"

#include "board_config.h"
#include "driver/gpio.h"
#include "esp_check.h"

static const char *TAG = "living_light";
static volatile bool s_on;

esp_err_t living_light_init(void)
{
    gpio_config_t config = {
        .pin_bit_mask = 1ULL << PIN_LIVING_LIGHT,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_RETURN_ON_ERROR(gpio_config(&config), TAG, "GPIO");
    return living_light_set(false);
}

esp_err_t living_light_set(bool on)
{
    esp_err_t result = gpio_set_level(PIN_LIVING_LIGHT, on ? 1 : 0);
    if (result == ESP_OK) {
        s_on = on;
    }
    return result;
}

bool living_light_get(void)
{
    return s_on;
}
