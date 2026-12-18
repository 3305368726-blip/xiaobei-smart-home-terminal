#include "voice_session.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "audio.h"
#include "board.h"
#include "cJSON.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "provisioning.h"
#include "wifi_manager.h"
#include "ws_client.h"

#define MAX_RECORD_SECONDS 15
#define BUTTON_LONG_PRESS_MS 5000

static const char *TAG = "voice";
static voice_state_t s_state = VOICE_IDLE;
static char s_device_id[80];
static char s_turn_id[48];
static int64_t s_record_started_us;
static bool s_suppress_release;
static bool s_greeting_requested;
static size_t s_turn_bytes;
static size_t s_audio_bytes;
static uint32_t s_audio_chunks;

static void microphone_callback(const uint8_t *pcm, size_t len, void *user_ctx);

static void set_state(voice_state_t state)
{
    s_state = state;
    switch (state) {
    case VOICE_IDLE:
        board_set_state(BOARD_STATE_IDLE);
        break;
    case VOICE_RECORDING:
        board_set_state(BOARD_STATE_RECORDING);
        break;
    case VOICE_THINKING:
        board_set_state(BOARD_STATE_THINKING);
        break;
    case VOICE_SPEAKING:
        board_set_state(BOARD_STATE_SPEAKING);
        break;
    case VOICE_ERROR:
        board_set_state(BOARD_STATE_ERROR);
        break;
    }
}

static void begin_turn(void)
{
    snprintf(s_turn_id, sizeof(s_turn_id), "turn-%08lx", (unsigned long)esp_random());
    s_turn_bytes = 0;
    s_audio_bytes = 0;
    s_audio_chunks = 0;
    char message[128];
    snprintf(
        message,
        sizeof(message),
        "{\"type\":\"utterance_start\",\"turn_id\":\"%s\"}",
        s_turn_id
    );
    if (ws_client_send_text(message) != ESP_OK) {
        ESP_LOGW(TAG, "turn_start_send_failed");
        set_state(VOICE_ERROR);
        return;
    }
    ESP_LOGI(TAG, "turn_started turn_id=%s", s_turn_id);
    s_record_started_us = esp_timer_get_time();
    s_suppress_release = false;
    set_state(VOICE_RECORDING);
    audio_mic_start(microphone_callback, NULL);
}

static int64_t recording_duration_ms(void)
{
    return (esp_timer_get_time() - s_record_started_us) / 1000;
}

static void finish_turn(void)
{
    int64_t duration_ms = recording_duration_ms();
    set_state(VOICE_THINKING);
    audio_mic_stop();
    char message[160];
    snprintf(
        message,
        sizeof(message),
        "{\"type\":\"utterance_end\",\"turn_id\":\"%s\",\"duration_ms\":%lld}",
        s_turn_id,
        (long long)duration_ms
    );
    if (ws_client_send_text(message) != ESP_OK) {
        ESP_LOGW(TAG, "turn_end_send_failed bytes=%u duration_ms=%lld",
                 (unsigned)s_turn_bytes, (long long)duration_ms);
        set_state(VOICE_ERROR);
        return;
    }
    ESP_LOGI(TAG, "turn_ended bytes=%u duration_ms=%lld",
             (unsigned)s_turn_bytes, (long long)duration_ms);
}

static void cancel_turn(void)
{
    audio_mic_stop();
    char message[128];
    snprintf(
        message,
        sizeof(message),
        "{\"type\":\"utterance_cancel\",\"turn_id\":\"%s\"}",
        s_turn_id
    );
    ws_client_send_text(message);
    s_suppress_release = true;
    set_state(VOICE_IDLE);
}

static void request_boot_greeting(void)
{
    if (s_greeting_requested) {
        return;
    }
    if (ws_client_send_text("{\"type\":\"greeting_request\"}") != ESP_OK) {
        ESP_LOGW(TAG, "greeting_request_send_failed");
        return;
    }
    s_greeting_requested = true;
    ESP_LOGI(TAG, "greeting_requested");
}

static void button_callback(board_button_event_t event, void *user_ctx)
{
    (void)user_ctx;
    if (event == BOARD_BUTTON_PRESSED) {
        ESP_LOGI(TAG, "button_pressed wifi=%d ws=%d state=%d",
                 wifi_manager_is_connected(), ws_client_is_connected(), s_state);
        if (!wifi_manager_is_connected() || !ws_client_is_connected()) {
            board_set_state(BOARD_STATE_OFFLINE);
            return;
        }
        if (s_state == VOICE_RECORDING ||
            s_state == VOICE_THINKING ||
            s_state == VOICE_SPEAKING) {
            return;
        }
        begin_turn();
    } else if (event == BOARD_BUTTON_RELEASED) {
        ESP_LOGI(TAG, "button_released state=%d", s_state);
        if (s_suppress_release) {
            s_suppress_release = false;
            return;
        }
        if (s_state == VOICE_RECORDING) {
            finish_turn();
        }
    } else if (event == BOARD_BUTTON_LONG_PRESS && s_state == VOICE_RECORDING) {
        cancel_turn();
    }
}

static void microphone_callback(const uint8_t *pcm, size_t len, void *user_ctx)
{
    (void)user_ctx;
    if (s_state != VOICE_RECORDING) {
        return;
    }
    s_turn_bytes += len;
    ws_client_send_binary(pcm, len);
    if (recording_duration_ms() >= MAX_RECORD_SECONDS * 1000) {
        s_suppress_release = true;
        finish_turn();
    }
}

static void handle_server_event(const ws_event_t *event, void *user_ctx)
{
    (void)user_ctx;
    if (event->type == WS_EVENT_CONNECTED) {
        ESP_LOGI(TAG, "websocket_connected");
        char hello[256];
        snprintf(
            hello,
            sizeof(hello),
            "{\"type\":\"hello\",\"protocol\":1,\"device_id\":\"%s\",\"fw_version\":\"0.9.4\"}",
            s_device_id
        );
        ws_client_send_text(hello);
        set_state(VOICE_IDLE);
        return;
    }
    if (event->type == WS_EVENT_DISCONNECTED || event->type == WS_EVENT_ERROR) {
        ESP_LOGW(TAG, "websocket_disconnected_or_error type=%d", event->type);
        audio_mic_stop();
        audio_speaker_stream_finish();
        board_set_state(BOARD_STATE_OFFLINE);
        return;
    }
    if (event->type == WS_EVENT_BINARY) {
        s_audio_bytes += event->len;
        if (s_state == VOICE_SPEAKING) {
            ++s_audio_chunks;
            if (s_audio_chunks <= 3) {
                ESP_LOGI(
                    TAG,
                    "audio_chunk=%u len=%u stack_before=%u",
                    (unsigned)s_audio_chunks,
                    (unsigned)event->len,
                    (unsigned)uxTaskGetStackHighWaterMark(NULL)
                );
            }
            esp_err_t write_result = audio_speaker_enqueue(event->data, event->len);
            if (write_result != ESP_OK) {
                ESP_LOGW(
                    TAG,
                    "audio_write_failed chunk=%u error=%s",
                    (unsigned)s_audio_chunks,
                    esp_err_to_name(write_result)
                );
            } else if (s_audio_chunks <= 3) {
                ESP_LOGI(
                    TAG,
                    "audio_chunk=%u stack_after=%u",
                    (unsigned)s_audio_chunks,
                    (unsigned)uxTaskGetStackHighWaterMark(NULL)
                );
            }
        }
        return;
    }
    if (event->type != WS_EVENT_TEXT || event->text == NULL) {
        return;
    }

    cJSON *root = cJSON_Parse(event->text);
    if (root == NULL) {
        ESP_LOGW(TAG, "invalid server JSON");
        return;
    }
    const cJSON *type = cJSON_GetObjectItemCaseSensitive(root, "type");
    if (cJSON_IsString(type) && strcmp(type->valuestring, "ready") == 0) {
        ESP_LOGI(TAG, "server_ready");
        set_state(VOICE_IDLE);
        request_boot_greeting();
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "state") == 0) {
        const cJSON *state = cJSON_GetObjectItemCaseSensitive(root, "state");
        if (cJSON_IsString(state)) {
            ESP_LOGI(TAG, "server_state=%s", state->valuestring);
            if (strcmp(state->valuestring, "idle") == 0) {
                set_state(VOICE_IDLE);
            } else if (strcmp(state->valuestring, "thinking") == 0) {
                set_state(VOICE_THINKING);
            } else if (strcmp(state->valuestring, "speaking") == 0) {
                set_state(VOICE_SPEAKING);
            }
        }
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "audio_start") == 0) {
        ESP_LOGI(TAG, "audio_start");
        s_audio_bytes = 0;
        s_audio_chunks = 0;
        audio_speaker_stream_start();
        set_state(VOICE_SPEAKING);
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "audio_end") == 0) {
        ESP_LOGI(TAG, "audio_end received_bytes=%u", (unsigned)s_audio_bytes);
        audio_speaker_stream_finish();
        set_state(VOICE_IDLE);
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "error") == 0) {
        const cJSON *code = cJSON_GetObjectItemCaseSensitive(root, "code");
        ESP_LOGW(TAG, "server_error code=%s",
                 cJSON_IsString(code) ? code->valuestring : "unknown");
        set_state(VOICE_ERROR);
    }
    cJSON_Delete(root);
}

esp_err_t voice_session_init(void)
{
    char server_url[256];
    char token[256];
    if (provisioning_get_string("device_id", s_device_id, sizeof(s_device_id)) != ESP_OK ||
        provisioning_get_string("server_url", server_url, sizeof(server_url)) != ESP_OK ||
        provisioning_get_string("device_token", token, sizeof(token)) != ESP_OK) {
        ESP_LOGE(TAG, "missing device provisioning");
        return ESP_ERR_NOT_FOUND;
    }
    ESP_RETURN_ON_ERROR(
        board_button_start(button_callback, NULL),
        TAG,
        "button callback"
    );
    return ws_client_start(server_url, token, handle_server_event, NULL);
}

voice_state_t voice_session_get_state(void)
{
    return s_state;
}

