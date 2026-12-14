#include "cjs701.h"

#include <string.h>

#include "board_config.h"
#include "driver/uart.h"
#include "esp_check.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "cjs701";
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static cjs701_reading_t s_latest;
static int64_t s_sampled_at_us;

static uint16_t read_u16(const uint8_t *data)
{
    return ((uint16_t)data[0] << 8) | data[1];
}

esp_err_t cjs701_parse_frame(const uint8_t frame[18])
{
    if (frame == NULL || frame[0] != 0xFF || frame[1] != 0x07) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    uint32_t sum = 0;
    for (size_t index = 0; index < 17; ++index) {
        sum += frame[index];
    }
    if ((uint8_t)sum != frame[17]) {
        return ESP_ERR_INVALID_CRC;
    }

    cjs701_reading_t reading = {
        .valid = true,
        .hcho_mg_m3 = read_u16(&frame[2]) * 0.001f,
        .tvoc_mg_m3 = read_u16(&frame[4]) * 0.001f,
        .eco2_ppm = read_u16(&frame[6]),
        .temp_c = read_u16(&frame[8]) * 0.01f - 100.0f,
        .humidity_pct = read_u16(&frame[10]) * 0.01f,
        .aqi = read_u16(&frame[12]),
        .eco_ppm = read_u16(&frame[14]) * 0.1f,
    };
    taskENTER_CRITICAL(&s_lock);
    s_latest = reading;
    s_sampled_at_us = esp_timer_get_time();
    taskEXIT_CRITICAL(&s_lock);
    return ESP_OK;
}

esp_err_t cjs701_get_latest(cjs701_reading_t *reading)
{
    if (reading == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    taskENTER_CRITICAL(&s_lock);
    *reading = s_latest;
    int64_t sampled_at_us = s_sampled_at_us;
    taskEXIT_CRITICAL(&s_lock);
    if (!reading->valid) {
        return ESP_ERR_NOT_FOUND;
    }
    reading->age_ms =
        (uint32_t)((esp_timer_get_time() - sampled_at_us) / 1000);
    return ESP_OK;
}

static void cjs701_task(void *argument)
{
    (void)argument;
    uint8_t bytes[64];
    uint8_t frame[18];
    size_t frame_length = 0;

    for (;;) {
        int count = uart_read_bytes(
            UART_NUM_1,
            bytes,
            sizeof(bytes),
            pdMS_TO_TICKS(1000)
        );
        for (int index = 0; index < count; ++index) {
            uint8_t byte = bytes[index];
            if (frame_length == 0) {
                if (byte == 0xFF) {
                    frame[frame_length++] = byte;
                }
            } else if (frame_length == 1) {
                if (byte == 0x07) {
                    frame[frame_length++] = byte;
                } else if (byte != 0xFF) {
                    frame_length = 0;
                }
            } else {
                frame[frame_length++] = byte;
                if (frame_length == sizeof(frame)) {
                    esp_err_t result = cjs701_parse_frame(frame);
                    if (result != ESP_OK) {
                        ESP_LOGW(TAG, "invalid frame: %s", esp_err_to_name(result));
                    }
                    frame_length = 0;
                }
            }
        }
    }
}

esp_err_t cjs701_init(void)
{
    const uart_config_t config = {
        .baud_rate = 9600,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_RETURN_ON_ERROR(
        uart_driver_install(UART_NUM_1, 512, 0, 0, NULL, 0),
        TAG,
        "UART install"
    );
    ESP_RETURN_ON_ERROR(
        uart_param_config(UART_NUM_1, &config),
        TAG,
        "UART config"
    );
    ESP_RETURN_ON_ERROR(
        uart_set_pin(
            UART_NUM_1,
            PIN_CJS_TX,
            PIN_CJS_RX,
            UART_PIN_NO_CHANGE,
            UART_PIN_NO_CHANGE
        ),
        TAG,
        "UART pins"
    );
    uart_flush_input(UART_NUM_1);
    BaseType_t created = xTaskCreate(
        cjs701_task,
        "cjs701",
        4096,
        NULL,
        6,
        NULL
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}
