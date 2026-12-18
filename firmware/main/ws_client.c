#include "ws_client.h"

#include <stdio.h>
#include <string.h>

#include "esp_crt_bundle.h"
#include "esp_log.h"
#include "esp_websocket_client.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#define TEXT_BUFFER_SIZE 4096
#define WS_SEND_TIMEOUT_MS 8000

static const char *TAG = "websocket";
static esp_websocket_client_handle_t s_client;
static SemaphoreHandle_t s_send_mutex;
static ws_event_callback_t s_callback;
static void *s_callback_ctx;
static char s_text_buffer[TEXT_BUFFER_SIZE];

static void dispatch_event(const ws_event_t *event)
{
    if (s_callback != NULL) {
        s_callback(event, s_callback_ctx);
    }
}

static void websocket_event_handler(
    void *handler_args,
    esp_event_base_t base,
    int32_t event_id,
    void *event_data
)
{
    (void)handler_args;
    (void)base;
    esp_websocket_event_data_t *data = (esp_websocket_event_data_t *)event_data;

    if (event_id == WEBSOCKET_EVENT_CONNECTED) {
        ws_event_t event = {.type = WS_EVENT_CONNECTED};
        dispatch_event(&event);
    } else if (event_id == WEBSOCKET_EVENT_DISCONNECTED) {
        ws_event_t event = {.type = WS_EVENT_DISCONNECTED};
        dispatch_event(&event);
    } else if (event_id == WEBSOCKET_EVENT_ERROR) {
        ESP_LOGW(TAG, "WebSocket error");
        ws_event_t event = {.type = WS_EVENT_ERROR};
        dispatch_event(&event);
    } else if (event_id == WEBSOCKET_EVENT_DATA) {
        if (data->op_code == 0x02) {
            ws_event_t event = {
                .type = WS_EVENT_BINARY,
                .data = (const uint8_t *)data->data_ptr,
                .len = (size_t)data->data_len,
            };
            dispatch_event(&event);
        } else if (data->op_code == 0x01 && data->data_len > 0) {
            size_t total = (size_t)data->payload_len;
            size_t offset = (size_t)data->payload_offset;
            if (offset == 0 || s_text_buffer[0] == '\0') {
                s_text_buffer[0] = '\0';
            }
            if (total + 1 > sizeof(s_text_buffer)) {
                ESP_LOGW(TAG, "text event too large: %u", (unsigned)total);
                return;
            }
            memcpy(s_text_buffer + offset, data->data_ptr, (size_t)data->data_len);
            if (offset + (size_t)data->data_len >= total) {
                s_text_buffer[total] = '\0';
                ws_event_t event = {.type = WS_EVENT_TEXT, .text = s_text_buffer};
                dispatch_event(&event);
                s_text_buffer[0] = '\0';
            }
        }
    }
}

esp_err_t ws_client_start(
    const char *uri,
    const char *token,
    ws_event_callback_t callback,
    void *user_ctx
)
{
    static char authorization[512];
    snprintf(authorization, sizeof(authorization), "Authorization: Bearer %s\r\n", token);
    s_callback = callback;
    s_callback_ctx = user_ctx;
    s_send_mutex = xSemaphoreCreateMutex();
    if (s_send_mutex == NULL) {
        return ESP_ERR_NO_MEM;
    }

    esp_websocket_client_config_t config = {
        .uri = uri,
        .headers = authorization,
        .crt_bundle_attach = esp_crt_bundle_attach,
        .disable_auto_reconnect = false,
        .reconnect_timeout_ms = 3000,
        .network_timeout_ms = 8000,
        .ping_interval_sec = 5,
        .pingpong_timeout_sec = 10,
        .task_stack = 8192,
        .keep_alive_enable = true,
        .keep_alive_idle = 5,
        .keep_alive_interval = 2,
        .keep_alive_count = 3,
    };
    s_client = esp_websocket_client_init(&config);
    if (s_client == NULL) {
        return ESP_ERR_NO_MEM;
    }
    esp_websocket_register_events(
        s_client,
        WEBSOCKET_EVENT_ANY,
        websocket_event_handler,
        NULL
    );
    return esp_websocket_client_start(s_client);
}

bool ws_client_is_connected(void)
{
    return s_client != NULL && esp_websocket_client_is_connected(s_client);
}

esp_err_t ws_client_send_text(const char *text)
{
    if (!ws_client_is_connected()) {
        return ESP_ERR_INVALID_STATE;
    }
    xSemaphoreTake(s_send_mutex, portMAX_DELAY);
    int result = esp_websocket_client_send_text(
        s_client,
        text,
        strlen(text),
        pdMS_TO_TICKS(WS_SEND_TIMEOUT_MS)
    );
    xSemaphoreGive(s_send_mutex);
    return result >= 0 ? ESP_OK : ESP_FAIL;
}

esp_err_t ws_client_send_binary(const uint8_t *data, size_t len)
{
    if (!ws_client_is_connected() || data == NULL || len == 0) {
        return ESP_ERR_INVALID_STATE;
    }
    xSemaphoreTake(s_send_mutex, portMAX_DELAY);
    int result = esp_websocket_client_send_bin(
        s_client,
        (const char *)data,
        len,
        pdMS_TO_TICKS(WS_SEND_TIMEOUT_MS)
    );
    xSemaphoreGive(s_send_mutex);
    return result >= 0 ? ESP_OK : ESP_FAIL;
}

