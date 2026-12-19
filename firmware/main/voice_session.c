#include "voice_session.h"

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "answer_screen.h"
#include "audio.h"
#include "board.h"
#include "board_config.h"
#include "cJSON.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "mbedtls/base64.h"
#include "music_player.h"
#include "provisioning.h"
#include "screen_mode.h"
#include "wifi_manager.h"
#include "ws_client.h"

#define MAX_RECORD_SECONDS 15
#define BUTTON_LONG_PRESS_MS 5000
#define VOICE_TURN_PCM_CAPACITY ((size_t)AUDIO_INPUT_SAMPLE_RATE * 2u * MAX_RECORD_SECONDS)
#define VOICE_TX_CHUNK_BYTES 640

typedef struct {
    bool active;
    bool capture_done;
    bool need_start;
    uint32_t generation;
    size_t bytes;
    int64_t duration_ms;
    char turn_id[48];
} voice_turn_snapshot_t;

static const char *TAG = "voice";
static volatile voice_state_t s_state = VOICE_IDLE;
static char s_device_id[80];
static char s_turn_id[48];
static int64_t s_record_started_us;
static bool s_suppress_release;
static bool s_greeting_requested;
static size_t s_audio_bytes;
static uint32_t s_audio_chunks;

static SemaphoreHandle_t s_turn_lock;
static uint8_t *s_turn_pcm;
static bool s_turn_active;
static bool s_capture_done;
static bool s_need_start = true;
static bool s_cancel_pending;
static char s_cancel_turn_id[48];
static size_t s_turn_bytes;
static size_t s_turn_dropped_bytes;
static int64_t s_turn_duration_ms;
static uint32_t s_turn_generation;
static volatile bool s_server_ready;
static size_t s_sent_bytes;
static uint8_t s_display_bitmap[ANSWER_SCREEN_BYTES];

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
    case VOICE_MUSIC:
        board_set_state(BOARD_STATE_MUSIC);
        break;
    case VOICE_ERROR:
        board_set_state(BOARD_STATE_ERROR);
        break;
    }
}

static void reset_turn_locked(void)
{
    s_turn_active = false;
    s_capture_done = false;
    s_need_start = true;
    s_cancel_pending = false;
    s_turn_bytes = 0;
    s_turn_dropped_bytes = 0;
    s_turn_duration_ms = 0;
}

static voice_turn_snapshot_t snapshot_turn(void)
{
    voice_turn_snapshot_t snapshot = {0};
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    snapshot.active = s_turn_active;
    snapshot.capture_done = s_capture_done;
    snapshot.need_start = s_need_start;
    snapshot.generation = s_turn_generation;
    snapshot.bytes = s_turn_bytes;
    snapshot.duration_ms = s_turn_duration_ms;
    snprintf(snapshot.turn_id, sizeof(snapshot.turn_id), "%s", s_turn_id);
    xSemaphoreGive(s_turn_lock);
    return snapshot;
}

static void clear_turn(void)
{
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    reset_turn_locked();
    ++s_turn_generation;
    xSemaphoreGive(s_turn_lock);
    s_sent_bytes = 0;
}

static void mark_retry_needed(uint32_t generation)
{
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    if (s_turn_active && s_turn_generation == generation) {
        s_need_start = true;
    }
    xSemaphoreGive(s_turn_lock);
    s_sent_bytes = 0;
}

static void send_cancel_if_pending(void)
{
    char turn_id[48] = {0};
    bool pending = false;
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    if (s_cancel_pending) {
        pending = true;
        snprintf(turn_id, sizeof(turn_id), "%s", s_cancel_turn_id);
    }
    xSemaphoreGive(s_turn_lock);
    if (!pending) {
        return;
    }

    char message[128];
    snprintf(
        message,
        sizeof(message),
        "{\"type\":\"utterance_cancel\",\"turn_id\":\"%s\"}",
        turn_id
    );
    if (ws_client_send_text(message) == ESP_OK) {
        xSemaphoreTake(s_turn_lock, portMAX_DELAY);
        if (s_cancel_pending && strcmp(s_cancel_turn_id, turn_id) == 0) {
            s_cancel_pending = false;
        }
        xSemaphoreGive(s_turn_lock);
    } else {
        ESP_LOGW(TAG, "utterance_cancel_send_failed");
    }
}

static void voice_tx_task(void *argument)
{
    (void)argument;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(10));
        screen_mode_tick(esp_timer_get_time() / 1000);

        if (!ws_client_is_connected() || !s_server_ready) {
            voice_turn_snapshot_t snapshot = snapshot_turn();
            if (snapshot.active && snapshot.need_start) {
                s_sent_bytes = 0;
            } else if (snapshot.active) {
                mark_retry_needed(snapshot.generation);
            } else {
                s_sent_bytes = 0;
            }
            continue;
        }

        send_cancel_if_pending();
        voice_turn_snapshot_t snapshot = snapshot_turn();
        if (!snapshot.active) {
            s_sent_bytes = 0;
            continue;
        }

        char message[160];
        if (snapshot.need_start) {
            snprintf(
                message,
                sizeof(message),
                "{\"type\":\"utterance_start\",\"turn_id\":\"%s\"}",
                snapshot.turn_id
            );
            if (ws_client_send_text(message) != ESP_OK) {
                ESP_LOGW(TAG, "turn_start_retry bytes=%u", (unsigned)snapshot.bytes);
                mark_retry_needed(snapshot.generation);
                continue;
            }
            ESP_LOGI(TAG, "turn_started turn_id=%s retry=%u",
                     snapshot.turn_id,
                     snapshot.bytes > 0 ? 1u : 0u);
            xSemaphoreTake(s_turn_lock, portMAX_DELAY);
            if (s_turn_active && s_turn_generation == snapshot.generation) {
                s_need_start = false;
            }
            xSemaphoreGive(s_turn_lock);
            s_sent_bytes = 0;
            board_set_state(
                snapshot.capture_done ? BOARD_STATE_THINKING : BOARD_STATE_RECORDING
            );
        }

        bool link_failed = false;
        bool turn_replaced = false;
        for (;;) {
            uint8_t chunk[VOICE_TX_CHUNK_BYTES];
            size_t chunk_len = 0;
            xSemaphoreTake(s_turn_lock, portMAX_DELAY);
            if (!s_turn_active || s_turn_generation != snapshot.generation) {
                turn_replaced = true;
            } else if (s_sent_bytes < s_turn_bytes) {
                chunk_len = s_turn_bytes - s_sent_bytes;
                if (chunk_len > sizeof(chunk)) {
                    chunk_len = sizeof(chunk);
                }
                memcpy(chunk, s_turn_pcm + s_sent_bytes, chunk_len);
            }
            xSemaphoreGive(s_turn_lock);

            if (turn_replaced) {
                s_sent_bytes = 0;
                break;
            }
            if (chunk_len == 0) {
                break;
            }
            if (ws_client_send_binary(chunk, chunk_len) != ESP_OK) {
                ESP_LOGW(
                    TAG,
                    "audio_retry sent=%u total=%u",
                    (unsigned)s_sent_bytes,
                    (unsigned)snapshot.bytes
                );
                link_failed = true;
                break;
            }
            s_sent_bytes += chunk_len;
            vTaskDelay(pdMS_TO_TICKS(10));
        }

        if (turn_replaced) {
            continue;
        }
        if (link_failed) {
            mark_retry_needed(snapshot.generation);
            continue;
        }

        snapshot = snapshot_turn();
        if (!snapshot.active || snapshot.generation != s_turn_generation) {
            s_sent_bytes = 0;
            continue;
        }
        if (!snapshot.capture_done || s_sent_bytes < snapshot.bytes) {
            continue;
        }

        snprintf(
            message,
            sizeof(message),
            "{\"type\":\"utterance_end\",\"turn_id\":\"%s\",\"duration_ms\":%lld}",
            snapshot.turn_id,
            (long long)snapshot.duration_ms
        );
        if (ws_client_send_text(message) != ESP_OK) {
            ESP_LOGW(
                TAG,
                "turn_end_retry bytes=%u duration_ms=%lld",
                (unsigned)snapshot.bytes,
                (long long)snapshot.duration_ms
            );
            mark_retry_needed(snapshot.generation);
            continue;
        }

        ESP_LOGI(
            TAG,
            "turn_ended bytes=%u duration_ms=%lld dropped=%u",
            (unsigned)snapshot.bytes,
            (long long)snapshot.duration_ms,
            (unsigned)s_turn_dropped_bytes
        );
        xSemaphoreTake(s_turn_lock, portMAX_DELAY);
        if (s_turn_active && s_turn_generation == snapshot.generation) {
            reset_turn_locked();
        }
        xSemaphoreGive(s_turn_lock);
        s_sent_bytes = 0;
    }
}

static void begin_turn(void)
{
    audio_mic_stop();
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    ++s_turn_generation;
    snprintf(s_turn_id, sizeof(s_turn_id), "turn-%08lx", (unsigned long)esp_random());
    s_turn_active = true;
    s_capture_done = false;
    s_need_start = true;
    s_cancel_pending = false;
    s_turn_bytes = 0;
    s_turn_dropped_bytes = 0;
    s_turn_duration_ms = 0;
    xSemaphoreGive(s_turn_lock);

    s_sent_bytes = 0;
    s_audio_bytes = 0;
    s_audio_chunks = 0;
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
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    if (s_turn_active && !s_capture_done) {
        s_capture_done = true;
        s_turn_duration_ms = duration_ms;
    }
    xSemaphoreGive(s_turn_lock);
}

static void cancel_turn(void)
{
    audio_mic_stop();
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    snprintf(s_cancel_turn_id, sizeof(s_cancel_turn_id), "%s", s_turn_id);
    s_cancel_pending = true;
    reset_turn_locked();
    ++s_turn_generation;
    xSemaphoreGive(s_turn_lock);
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
        if (s_state == VOICE_MUSIC) {
            ESP_LOGI(TAG, "music_interrupted_by_button");
            music_player_stop();
            set_state(VOICE_IDLE);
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
    if (s_state != VOICE_RECORDING || len == 0 || pcm == NULL) {
        return;
    }

    bool should_finish = false;
    xSemaphoreTake(s_turn_lock, portMAX_DELAY);
    if (s_turn_active && !s_capture_done) {
        size_t available = 0;
        if (s_turn_bytes < VOICE_TURN_PCM_CAPACITY) {
            available = VOICE_TURN_PCM_CAPACITY - s_turn_bytes;
        }
        size_t copy_length = len < available ? len : available;
        if (copy_length > 0) {
            memcpy(s_turn_pcm + s_turn_bytes, pcm, copy_length);
            s_turn_bytes += copy_length;
        }
        if (copy_length < len) {
            s_turn_dropped_bytes += len - copy_length;
        }
    }
    should_finish = recording_duration_ms() >= MAX_RECORD_SECONDS * 1000;
    xSemaphoreGive(s_turn_lock);

    if (should_finish) {
        s_suppress_release = true;
        finish_turn();
    }
}

static screen_mode_t parse_screen_mode(const char *value)
{
    if (value == NULL) {
        return SCREEN_MODE_DATA;
    }
    if (strcmp(value, "face") == 0) {
        return SCREEN_MODE_FACE;
    }
    if (strcmp(value, "answer") == 0) {
        return SCREEN_MODE_ANSWER;
    }
    return SCREEN_MODE_DATA;
}

static void handle_display_page(const cJSON *root)
{
    const cJSON *turn_id = cJSON_GetObjectItemCaseSensitive(root, "turn_id");
    const cJSON *page_index = cJSON_GetObjectItemCaseSensitive(root, "page_index");
    const cJSON *page_count = cJSON_GetObjectItemCaseSensitive(root, "page_count");
    const cJSON *width = cJSON_GetObjectItemCaseSensitive(root, "width");
    const cJSON *height = cJSON_GetObjectItemCaseSensitive(root, "height");
    const cJSON *format = cJSON_GetObjectItemCaseSensitive(root, "format");
    const cJSON *data = cJSON_GetObjectItemCaseSensitive(root, "data");

    if (!cJSON_IsString(turn_id) || turn_id->valuestring == NULL ||
        !cJSON_IsNumber(page_index) || !cJSON_IsNumber(page_count) ||
        !cJSON_IsNumber(width) || !cJSON_IsNumber(height) ||
        !cJSON_IsString(format) || format->valuestring == NULL ||
        !cJSON_IsString(data) || data->valuestring == NULL) {
        ESP_LOGW(TAG, "display_page_invalid fields");
        return;
    }
    int index_value = page_index->valueint;
    int count_value = page_count->valueint;
    if (width->valueint != ANSWER_SCREEN_WIDTH ||
        height->valueint != ANSWER_SCREEN_HEIGHT ||
        strcmp(format->valuestring, "mono1") != 0 ||
        count_value < 1 || count_value > ANSWER_SCREEN_MAX_PAGES ||
        index_value < 0 || index_value >= count_value) {
        ESP_LOGW(TAG, "display_page_invalid format");
        return;
    }

    size_t encoded_length = strlen(data->valuestring);
    size_t decoded_length = 0;
    int decode_result = mbedtls_base64_decode(
        s_display_bitmap,
        sizeof(s_display_bitmap),
        &decoded_length,
        (const unsigned char *)data->valuestring,
        encoded_length
    );
    if (decode_result != 0 || decoded_length != ANSWER_SCREEN_BYTES) {
        ESP_LOGW(
            TAG,
            "display_page_invalid base64=%d decoded=%u",
            decode_result,
            (unsigned)decoded_length
        );
        return;
    }

    esp_err_t store_result = answer_screen_store_page(
        turn_id->valuestring,
        (uint8_t)index_value,
        (uint8_t)count_value,
        s_display_bitmap,
        decoded_length
    );
    if (store_result != ESP_OK) {
        ESP_LOGW(
            TAG,
            "display_page_store_failed error=%s",
            esp_err_to_name(store_result)
        );
        return;
    }
    ESP_LOGI(
        TAG,
        "display_page_stored index=%d count=%d",
        index_value,
        count_value
    );
}

static void handle_server_event(const ws_event_t *event, void *user_ctx)
{
    (void)user_ctx;
    if (event->type == WS_EVENT_CONNECTED) {
        ESP_LOGI(TAG, "websocket_connected");
        s_server_ready = false;
        char hello[256];
        snprintf(
            hello,
            sizeof(hello),
            "{\"type\":\"hello\",\"protocol\":1,\"device_id\":\"%s\",\"fw_version\":\"0.9.8\"}",
            s_device_id
        );
        ws_client_send_text(hello);
        if (!snapshot_turn().active) {
            set_state(VOICE_IDLE);
        }
        return;
    }
    if (event->type == WS_EVENT_DISCONNECTED || event->type == WS_EVENT_ERROR) {
        ESP_LOGW(
            TAG,
            "websocket_disconnected_or_error type=%d audio_bytes=%u audio_chunks=%u",
            event->type,
            (unsigned)s_audio_bytes,
            (unsigned)s_audio_chunks
        );
        s_server_ready = false;
        voice_turn_snapshot_t snapshot = snapshot_turn();
        if (snapshot.active) {
            mark_retry_needed(snapshot.generation);
            if (snapshot.capture_done) {
                s_state = VOICE_IDLE;
            } else if (s_state != VOICE_RECORDING) {
                s_state = VOICE_IDLE;
                audio_mic_stop();
            }
        } else {
            if (s_state == VOICE_MUSIC || music_player_is_playing()) {
                music_player_stop();
                music_player_wait_stopped(1500);
                audio_mic_stop();
                s_state = VOICE_IDLE;
            } else {
                audio_mic_stop();
                audio_speaker_stream_finish();
                s_state = VOICE_IDLE;
            }
        }
        screen_mode_on_error();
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
        s_server_ready = true;
        voice_turn_snapshot_t snapshot = snapshot_turn();
        if (snapshot.active) {
            set_state(snapshot.capture_done ? VOICE_THINKING : VOICE_RECORDING);
        } else {
            set_state(VOICE_IDLE);
            request_boot_greeting();
        }
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "state") == 0) {
        const cJSON *state = cJSON_GetObjectItemCaseSensitive(root, "state");
        if (cJSON_IsString(state)) {
            ESP_LOGI(TAG, "server_state=%s", state->valuestring);
            if (strcmp(state->valuestring, "idle") == 0) {
                if (!snapshot_turn().active) {
                    set_state(VOICE_IDLE);
                }
            } else if (strcmp(state->valuestring, "thinking") == 0) {
                set_state(VOICE_THINKING);
            } else if (strcmp(state->valuestring, "speaking") == 0) {
                set_state(VOICE_SPEAKING);
            }
        }
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "response_text") == 0) {
        const cJSON *show_answer =
            cJSON_GetObjectItemCaseSensitive(root, "show_as_answer");
        bool should_show =
            !cJSON_IsBool(show_answer) || cJSON_IsTrue(show_answer);
        ESP_LOGI(TAG, "response_text show_as_answer=%d", should_show ? 1 : 0);
        if (should_show) {
            const cJSON *turn_id =
                cJSON_GetObjectItemCaseSensitive(root, "turn_id");
            if (cJSON_IsString(turn_id) && turn_id->valuestring != NULL) {
                esp_err_t begin_result = answer_screen_begin(turn_id->valuestring);
                if (begin_result != ESP_OK) {
                    ESP_LOGW(
                        TAG,
                        "answer_screen_begin_failed error=%s",
                        esp_err_to_name(begin_result)
                    );
                }
            }
            screen_mode_on_response(true);
        }
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "display_page") == 0) {
        handle_display_page(root);
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "display_action") == 0) {
        const cJSON *mode = cJSON_GetObjectItemCaseSensitive(root, "mode");
        if (!cJSON_IsString(mode) || mode->valuestring == NULL ||
            (strcmp(mode->valuestring, "data") != 0 &&
             strcmp(mode->valuestring, "face") != 0 &&
             strcmp(mode->valuestring, "answer") != 0)) {
            ESP_LOGW(TAG, "display_action_invalid");
        } else {
            ESP_LOGI(TAG, "display_action mode=%s", mode->valuestring);
            screen_mode_set_manual(parse_screen_mode(mode->valuestring));
        }
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "audio_start") == 0) {
        ESP_LOGI(TAG, "audio_start");
        s_audio_bytes = 0;
        s_audio_chunks = 0;
        music_player_stop();
        music_player_wait_stopped(2500);
        audio_speaker_stream_start();
        set_state(VOICE_SPEAKING);
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "audio_end") == 0) {
        ESP_LOGI(TAG, "audio_end received_bytes=%u", (unsigned)s_audio_bytes);
        audio_speaker_stream_finish();
        screen_mode_on_activity_end();
        set_state(VOICE_IDLE);
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "error") == 0) {
        const cJSON *code = cJSON_GetObjectItemCaseSensitive(root, "code");
        ESP_LOGW(TAG, "server_error code=%s",
                 cJSON_IsString(code) ? code->valuestring : "unknown");
        clear_turn();
        screen_mode_on_error();
        set_state(VOICE_ERROR);
    } else if (cJSON_IsString(type) && strcmp(type->valuestring, "music_action") == 0) {
        const cJSON *action = cJSON_GetObjectItemCaseSensitive(root, "action");
        if (!cJSON_IsString(action)) {
            set_state(VOICE_ERROR);
        } else if (strcmp(action->valuestring, "play") == 0) {
            const cJSON *url = cJSON_GetObjectItemCaseSensitive(root, "stream_url");
            const cJSON *title = cJSON_GetObjectItemCaseSensitive(root, "title");
            if (!cJSON_IsString(url) || url->valuestring == NULL ||
                music_player_play(
                    url->valuestring,
                    cJSON_IsString(title) ? title->valuestring : "Music"
                ) != ESP_OK) {
                ESP_LOGW(TAG, "music_play_failed");
                set_state(VOICE_ERROR);
            } else {
                ESP_LOGI(TAG, "music_started title=%s",
                         cJSON_IsString(title) ? title->valuestring : "Music");
                screen_mode_on_activity_end();
                set_state(VOICE_MUSIC);
            }
        } else if (
            strcmp(action->valuestring, "pause") == 0 ||
            strcmp(action->valuestring, "stop") == 0
        ) {
            ESP_LOGI(TAG, "music_action=%s", action->valuestring);
            music_player_stop();
            music_player_wait_stopped(1500);
            screen_mode_on_activity_end();
            set_state(VOICE_IDLE);
        }
    }
    cJSON_Delete(root);
}

static void music_finished_callback(void)
{
    if (s_state == VOICE_MUSIC) {
        ESP_LOGI(TAG, "music_finished");
        set_state(VOICE_IDLE);
    }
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

    s_turn_lock = xSemaphoreCreateMutex();
    if (s_turn_lock == NULL) {
        return ESP_ERR_NO_MEM;
    }
    s_turn_pcm = heap_caps_malloc(
        VOICE_TURN_PCM_CAPACITY,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT
    );
    if (s_turn_pcm == NULL) {
        ESP_LOGE(TAG, "unable to allocate %u bytes for voice buffer",
                 (unsigned)VOICE_TURN_PCM_CAPACITY);
        return ESP_ERR_NO_MEM;
    }

    ESP_RETURN_ON_ERROR(
        board_button_start(button_callback, NULL),
        TAG,
        "button callback"
    );
    BaseType_t tx_created = xTaskCreate(
        voice_tx_task,
        "voice_tx",
        6144,
        NULL,
        5,
        NULL
    );
    if (tx_created != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    esp_err_t music_result = music_player_init(music_finished_callback);
    if (music_result != ESP_OK) {
        ESP_LOGW(TAG, "music player unavailable: %s", esp_err_to_name(music_result));
    }
    return ws_client_start(server_url, token, handle_server_event, NULL);
}

voice_state_t voice_session_get_state(void)
{
    return s_state;
}
