/* Archived ESP-NOW implementation. */
#include "espnow_link.h"

#include <stdio.h>
#include <string.h>

#include "esp_check.h"
#include "esp_log.h"
#include "esp_now.h"
#include "esp_wifi.h"
#include "nvs.h"

#define PEER_MAC_KEY "espnow_peer_mac"
#define PEER_LMK_KEY "espnow_lmk"

static const char *TAG = "espnow_link";
static espnow_frame_callback_t s_callback;
static void *s_callback_ctx;
static bool s_initialized;
static bool s_peer_configured;
static uint8_t s_peer_mac[6];
static uint8_t s_peer_lmk[16];
static bool s_broadcast_added;

static bool parse_mac(const char *text, uint8_t output[6])
{
    unsigned int values[6];
    if (text == NULL ||
        sscanf(
            text,
            "%x:%x:%x:%x:%x:%x",
            &values[0],
            &values[1],
            &values[2],
            &values[3],
            &values[4],
            &values[5]
        ) != 6) {
        return false;
    }
    for (size_t i = 0; i < 6; ++i) {
        if (values[i] > 0xff) {
            return false;
        }
        output[i] = (uint8_t)values[i];
    }
    return true;
}

static bool parse_key(const char *text, uint8_t output[16])
{
    if (text == NULL || strlen(text) != 32) {
        return false;
    }
    for (size_t i = 0; i < 16; ++i) {
        unsigned int value;
        if (sscanf(text + i * 2, "%2x", &value) != 1) {
            return false;
        }
        output[i] = (uint8_t)value;
    }
    return true;
}

static bool load_configuration(void)
{
    nvs_handle_t handle;
    if (nvs_open("xiaobei", NVS_READONLY, &handle) != ESP_OK) {
        return false;
    }
    char mac_text[24] = {0};
    char key_text[40] = {0};
    size_t mac_size = sizeof(mac_text);
    size_t key_size = sizeof(key_text);
    esp_err_t mac_result = nvs_get_str(handle, PEER_MAC_KEY, mac_text, &mac_size);
    esp_err_t key_result = nvs_get_str(handle, PEER_LMK_KEY, key_text, &key_size);
    nvs_close(handle);
    return mac_result == ESP_OK && key_result == ESP_OK &&
           parse_mac(mac_text, s_peer_mac) && parse_key(key_text, s_peer_lmk);
}

static esp_err_t add_peer(const uint8_t mac[6], bool encrypt)
{
    esp_now_peer_info_t peer = {0};
    memcpy(peer.peer_addr, mac, 6);
    peer.channel = 0;
    peer.ifidx = WIFI_IF_STA;
    peer.encrypt = encrypt;
    if (encrypt) {
        memcpy(peer.lmk, s_peer_lmk, sizeof(peer.lmk));
    }
    esp_now_del_peer(mac);
    return esp_now_add_peer(&peer);
}

static esp_err_t apply_configuration(void)
{
    if (!s_initialized || !s_peer_configured) {
        return s_peer_configured ? ESP_ERR_INVALID_STATE : ESP_OK;
    }
    ESP_RETURN_ON_ERROR(esp_now_set_pmk(s_peer_lmk), TAG, "ESP-NOW PMK");
    ESP_RETURN_ON_ERROR(add_peer(s_peer_mac, true), TAG, "ESP-NOW peer");
    return ESP_OK;
}

static void receive_callback(
    const esp_now_recv_info_t *info,
    const uint8_t *data,
    int len
)
{
    if (info == NULL || data == NULL || len != (int)sizeof(mothership_frame_t) ||
        s_callback == NULL) {
        return;
    }
    if (s_peer_configured && memcmp(info->src_addr, s_peer_mac, 6) != 0) {
        return;
    }
    const mothership_frame_t *frame = (const mothership_frame_t *)data;
    if (frame->magic != MOTHERSHIP_MAGIC ||
        frame->version != MOTHERSHIP_PROTOCOL_VERSION) {
        return;
    }
    s_callback(info->src_addr, frame, s_callback_ctx);
}

esp_err_t espnow_link_init(espnow_frame_callback_t callback, void *user_ctx)
{
    if (s_initialized) {
        return ESP_OK;
    }
    s_callback = callback;
    s_callback_ctx = user_ctx;
    s_peer_configured = load_configuration();

    ESP_RETURN_ON_ERROR(esp_now_init(), TAG, "ESP-NOW init");
    ESP_RETURN_ON_ERROR(esp_now_register_recv_cb(receive_callback), TAG, "ESP-NOW receive callback");

    uint8_t broadcast[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
    if (add_peer(broadcast, false) == ESP_OK) {
        s_broadcast_added = true;
    } else {
        ESP_LOGW(TAG, "broadcast peer unavailable");
    }
    s_initialized = true;
    esp_err_t config_result = apply_configuration();
    if (!s_peer_configured) {
        ESP_LOGW(TAG, "ESP-NOW peer is not configured; use: espnow peer <mac> <32-hex-key>");
    } else if (config_result != ESP_OK) {
        ESP_LOGE(TAG, "ESP-NOW peer configuration failed: %s", esp_err_to_name(config_result));
    }
    return ESP_OK;
}

bool espnow_link_has_peer(void)
{
    return s_initialized && s_peer_configured;
}

esp_err_t espnow_link_send(const mothership_frame_t *frame)
{
    if (!s_initialized || !s_peer_configured || frame == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    return esp_now_send(s_peer_mac, (const uint8_t *)frame, sizeof(*frame));
}

esp_err_t espnow_link_send_broadcast(const mothership_frame_t *frame)
{
    if (!s_initialized || !s_broadcast_added || frame == NULL) {
        return ESP_ERR_INVALID_STATE;
    }
    static const uint8_t broadcast[6] = {0xff, 0xff, 0xff, 0xff, 0xff, 0xff};
    return esp_now_send(broadcast, (const uint8_t *)frame, sizeof(*frame));
}

esp_err_t espnow_link_configure(const char *mac, const char *key_hex)
{
    uint8_t parsed_mac[6];
    uint8_t parsed_key[16];
    if (!parse_mac(mac, parsed_mac) || !parse_key(key_hex, parsed_key)) {
        return ESP_ERR_INVALID_ARG;
    }
    nvs_handle_t handle;
    ESP_RETURN_ON_ERROR(nvs_open("xiaobei", NVS_READWRITE, &handle), TAG, "open NVS");
    esp_err_t result = nvs_set_str(handle, PEER_MAC_KEY, mac);
    if (result == ESP_OK) {
        result = nvs_set_str(handle, PEER_LMK_KEY, key_hex);
    }
    if (result == ESP_OK) {
        result = nvs_commit(handle);
    }
    nvs_close(handle);
    if (result != ESP_OK) {
        return result;
    }
    memcpy(s_peer_mac, parsed_mac, 6);
    memcpy(s_peer_lmk, parsed_key, 16);
    s_peer_configured = true;
    return apply_configuration();
}

esp_err_t espnow_link_get_local_mac(uint8_t mac[6])
{
    return esp_wifi_get_mac(WIFI_IF_STA, mac);
}

esp_err_t espnow_link_get_peer_mac(uint8_t mac[6])
{
    if (!s_peer_configured) {
        return ESP_ERR_NOT_FOUND;
    }
    memcpy(mac, s_peer_mac, 6);
    return ESP_OK;
}
