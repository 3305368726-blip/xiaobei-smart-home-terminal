#include "light_sensor.h"

#include "board_config.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_check.h"

static const char *TAG = "light";
static adc_oneshot_unit_handle_t s_adc;
static adc_channel_t s_channel;

esp_err_t light_sensor_init(void)
{
    adc_unit_t unit;
    ESP_RETURN_ON_ERROR(
        adc_oneshot_io_to_channel(PIN_LIGHT_AO, &unit, &s_channel),
        TAG,
        "ADC channel"
    );
    adc_oneshot_unit_init_cfg_t unit_config = {
        .unit_id = unit,
    };
    ESP_RETURN_ON_ERROR(
        adc_oneshot_new_unit(&unit_config, &s_adc),
        TAG,
        "ADC unit"
    );
    adc_oneshot_chan_cfg_t channel_config = {
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    ESP_RETURN_ON_ERROR(
        adc_oneshot_config_channel(s_adc, s_channel, &channel_config),
        TAG,
        "ADC channel config"
    );
    return ESP_OK;
}

esp_err_t light_sensor_read(light_sensor_reading_t *reading)
{
    if (reading == NULL || s_adc == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    ESP_RETURN_ON_ERROR(
        adc_oneshot_read(s_adc, s_channel, &reading->raw),
        TAG,
        "ADC read"
    );
    reading->millivolts = reading->raw * 3300 / 4095;
    return ESP_OK;
}
