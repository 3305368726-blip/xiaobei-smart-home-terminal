#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

typedef enum {
    WS_EVENT_CONNECTED,
    WS_EVENT_DISCONNECTED,
    WS_EVENT_TEXT,
    WS_EVENT_BINARY,
    WS_EVENT_ERROR,
} ws_event_type_t;

typedef struct {
    ws_event_type_t type;
    const char *text;
    const uint8_t *data;
    size_t len;
} ws_event_t;

typedef void (*ws_event_callback_t)(const ws_event_t *event, void *user_ctx);

esp_err_t ws_client_start(const char *uri, const char *token, ws_event_callback_t callback, void *user_ctx);
bool ws_client_is_connected(void);
esp_err_t ws_client_send_text(const char *text);
esp_err_t ws_client_send_binary(const uint8_t *data, size_t len);

