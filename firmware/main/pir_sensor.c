#include "pir_sensor.h"

#include "board_config.h"
#include "driver/gpio.h"
#include "esp_check.h"

static const char *TAG = "pir";

esp_err_t pir_sensor_init(void)
{
    gpio_config_t config = {
        .pin_bit_mask = 1ULL << PIN_PIR,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_ENABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_RETURN_ON_ERROR(gpio_config(&config), TAG, "PIR GPIO");
    return ESP_OK;
}

bool pir_sensor_motion_detected(void)
{
    return gpio_get_level(PIN_PIR) == 1;
}
