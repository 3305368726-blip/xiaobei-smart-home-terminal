#include "dht22.h"

#include "board_config.h"
#include "driver/gpio.h"
#include "driver/rmt_rx.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"

static const char *TAG = "dht22";
static rmt_channel_handle_t s_rx_channel;
static QueueHandle_t s_rx_done_queue;
static portMUX_TYPE s_lock = portMUX_INITIALIZER_UNLOCKED;
static dht22_reading_t s_latest;
static int64_t s_sampled_at_us;

static bool dht22_rx_done(
    rmt_channel_handle_t channel,
    const rmt_rx_done_event_data_t *event,
    void *user_ctx
)
{
    (void)channel;
    (void)user_ctx;
    BaseType_t task_woken = pdFALSE;
    xQueueSendFromISR(s_rx_done_queue, event, &task_woken);
    return task_woken == pdTRUE;
}

static esp_err_t dht22_measure(dht22_reading_t *reading)
{
    if (reading == NULL || s_rx_channel == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    rmt_symbol_word_t symbols[64];
    const rmt_receive_config_t receive_config = {
        .signal_range_min_ns = 1000,
        .signal_range_max_ns = 200000,
    };

    gpio_set_level(PIN_DHT_DATA, 0);
    esp_rom_delay_us(1200);
    gpio_set_level(PIN_DHT_DATA, 1);

    rmt_rx_done_event_data_t event;
    ESP_RETURN_ON_ERROR(
        rmt_receive(
            s_rx_channel,
            symbols,
            sizeof(symbols),
            &receive_config
        ),
        TAG,
        "RMT receive"
    );
    if (xQueueReceive(s_rx_done_queue, &event, pdMS_TO_TICKS(100)) != pdPASS) {
        return ESP_ERR_TIMEOUT;
    }

    uint64_t bits = 0;
    size_t bit_count = 0;
    bool response_seen = false;
    for (size_t index = 0; index < event.num_symbols; ++index) {
        const rmt_symbol_word_t *symbol = &symbols[index];
        uint16_t levels[2] = {symbol->level0, symbol->level1};
        uint16_t durations[2] = {symbol->duration0, symbol->duration1};
        for (size_t part = 0; part < 2; ++part) {
            if (levels[part] != 1) {
                continue;
            }
            if (!response_seen) {
                if (durations[part] >= 60 && durations[part] <= 100) {
                    response_seen = true;
                }
                continue;
            }
            if (bit_count >= 40 ||
                durations[part] < 20 || durations[part] > 100) {
                return ESP_ERR_INVALID_RESPONSE;
            }
            bits = (bits << 1) | (durations[part] > 45 ? 1ULL : 0ULL);
            ++bit_count;
        }
    }
    if (!response_seen || bit_count != 40) {
        return ESP_ERR_INVALID_RESPONSE;
    }

    uint8_t data[5];
    for (size_t index = 0; index < sizeof(data); ++index) {
        data[index] = (uint8_t)(bits >> (32 - index * 8));
    }
    uint8_t checksum = (uint8_t)(
        data[0] + data[1] + data[2] + data[3]
    );
    if (checksum != data[4]) {
        return ESP_ERR_INVALID_CRC;
    }

    uint16_t humidity_raw = ((uint16_t)data[0] << 8) | data[1];
    uint16_t temperature_raw = ((uint16_t)data[2] << 8) | data[3];
    if (humidity_raw > 1000) {
        return ESP_ERR_INVALID_RESPONSE;
    }
    float temperature;
    if ((temperature_raw & 0x8000) != 0) {
        temperature = -(float)(temperature_raw & 0x7FFF) / 10.0f;
    } else {
        temperature = (float)temperature_raw / 10.0f;
    }
    if (temperature < -40.0f || temperature > 80.0f) {
        return ESP_ERR_INVALID_RESPONSE;
    }

    reading->valid = true;
    reading->temperature_c = temperature;
    reading->humidity_pct = (float)humidity_raw / 10.0f;
    return ESP_OK;
}

static void dht22_task(void *argument)
{
    (void)argument;
    bool failure_logged = false;
    vTaskDelay(pdMS_TO_TICKS(2000));
    for (;;) {
        dht22_reading_t next;
        esp_err_t result = dht22_measure(&next);
        taskENTER_CRITICAL(&s_lock);
        if (result == ESP_OK) {
            next.age_ms = 0;
            next.error_count = s_latest.error_count;
            s_latest = next;
            s_sampled_at_us = esp_timer_get_time();
            failure_logged = false;
        } else {
            ++s_latest.error_count;
        }
        taskEXIT_CRITICAL(&s_lock);
        if (result != ESP_OK && !failure_logged) {
            ESP_LOGW(TAG, "read failed: %s", esp_err_to_name(result));
            failure_logged = true;
        }
        vTaskDelay(pdMS_TO_TICKS(2000));
    }
}

esp_err_t dht22_get_latest(dht22_reading_t *reading)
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

esp_err_t dht22_init(void)
{
    gpio_config_t io_config = {
        .pin_bit_mask = 1ULL << PIN_DHT_DATA,
        .mode = GPIO_MODE_INPUT_OUTPUT_OD,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    ESP_RETURN_ON_ERROR(gpio_config(&io_config), TAG, "GPIO");
    gpio_set_level(PIN_DHT_DATA, 1);

    rmt_rx_channel_config_t channel_config = {
        .gpio_num = PIN_DHT_DATA,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = 1000000,
        .mem_block_symbols = 64,
    };
    ESP_RETURN_ON_ERROR(
        rmt_new_rx_channel(&channel_config, &s_rx_channel),
        TAG,
        "RMT channel"
    );
    s_rx_done_queue = xQueueCreate(1, sizeof(rmt_rx_done_event_data_t));
    if (s_rx_done_queue == NULL) {
        return ESP_ERR_NO_MEM;
    }
    const rmt_rx_event_callbacks_t callbacks = {
        .on_recv_done = dht22_rx_done,
    };
    ESP_RETURN_ON_ERROR(
        rmt_rx_register_event_callbacks(s_rx_channel, &callbacks, NULL),
        TAG,
        "RMT callback"
    );
    ESP_RETURN_ON_ERROR(rmt_enable(s_rx_channel), TAG, "RMT enable");

    BaseType_t created = xTaskCreate(
        dht22_task,
        "dht22",
        4096,
        NULL,
        5,
        NULL
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}
