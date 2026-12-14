/* Archived ESP-NOW interface. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"
#include "mothership_protocol.h"

typedef void (*espnow_frame_callback_t)(
    const uint8_t source_mac[6],
    const mothership_frame_t *frame,
    void *user_ctx
);

esp_err_t espnow_link_init(espnow_frame_callback_t callback, void *user_ctx);
bool espnow_link_has_peer(void);
esp_err_t espnow_link_send(const mothership_frame_t *frame);
esp_err_t espnow_link_send_broadcast(const mothership_frame_t *frame);
esp_err_t espnow_link_configure(const char *mac, const char *key_hex);
esp_err_t espnow_link_get_local_mac(uint8_t mac[6]);
esp_err_t espnow_link_get_peer_mac(uint8_t mac[6]);
