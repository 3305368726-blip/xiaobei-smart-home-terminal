#include "music_player.h"

#include <stdio.h>
#include <string.h>

#include "audio.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "provisioning.h"

#define MUSIC_RX_CHUNK_BYTES 2048
#define MUSIC_HTTP_TIMEOUT_MS 1500
#define MUSIC_TASK_STACK 8192

static const char *TAG = "music";
static TaskHandle_t s_task;
static SemaphoreHandle_t s_lock;
static music_player_finished_callback_t s_finished_callback;
static char s_token[256];
static char s_stream_url[384];
static char s_title[64];
static uint32_t s_generation;
static bool s_desired_playing;
static bool s_task_busy;
static volatile bool s_playing;
static uint8_t s_rx_buffer[MUSIC_RX_CHUNK_BYTES];

static bool is_current_generation(uint32_t generation)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    bool current = s_desired_playing && s_generation == generation;
    xSemaphoreGive(s_lock);
    return current;
}

static bool play_stream(const char *url, uint32_t generation)
{
    esp_http_client_config_t config = {
        .url = url,
        .method = HTTP_METHOD_GET,
        .timeout_ms = MUSIC_HTTP_TIMEOUT_MS,
        .buffer_size = 4096,
        .buffer_size_tx = 1024,
        .crt_bundle_attach = esp_crt_bundle_attach,
        .keep_alive_enable = true,
    };
    esp_http_client_handle_t client = esp_http_client_init(&config);
    if (client == NULL) {
        ESP_LOGW(TAG, "HTTP client allocation failed");
        return false;
    }
    char authorization[300];
    snprintf(authorization, sizeof(authorization), "Bearer %s", s_token);
    esp_http_client_set_header(client, "Authorization", authorization);

    bool natural_end = false;
    if (esp_http_client_open(client, 0) != ESP_OK) {
        ESP_LOGW(TAG, "music connect failed");
        esp_http_client_cleanup(client);
        return false;
    }
    esp_http_client_fetch_headers(client);
    int status = esp_http_client_get_status_code(client);
    if (status != 200) {
        ESP_LOGW(TAG, "music stream HTTP status=%d", status);
        esp_http_client_close(client);
        esp_http_client_cleanup(client);
        return false;
    }
    if (!is_current_generation(generation)) {
        esp_http_client_close(client);
        esp_http_client_cleanup(client);
        return false;
    }

    ESP_LOGI(TAG, "stream_started title=%s", s_title);
    audio_speaker_stream_start();
    while (is_current_generation(generation)) {
        int read = esp_http_client_read(
            client,
            (char *)s_rx_buffer,
            sizeof(s_rx_buffer)
        );
        if (read > 0) {
            esp_err_t result = audio_speaker_enqueue(
                s_rx_buffer,
                (size_t)read
            );
            if (result != ESP_OK) {
                ESP_LOGW(
                    TAG,
                    "speaker enqueue failed: %s",
                    esp_err_to_name(result)
                );
                break;
            }
        } else if (read == 0) {
            if (esp_http_client_is_complete_data_received(client)) {
                natural_end = true;
                break;
            }
            if (!is_current_generation(generation)) {
                break;
            }
        } else {
            if (is_current_generation(generation)) {
                ESP_LOGW(TAG, "music read failed");
            }
            break;
        }
    }
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    return natural_end;
}

static void music_task(void *argument)
{
    (void)argument;
    for (;;) {
        ulTaskNotifyTake(pdTRUE, portMAX_DELAY);

        char url[sizeof(s_stream_url)];
        xSemaphoreTake(s_lock, portMAX_DELAY);
        if (!s_desired_playing) {
            xSemaphoreGive(s_lock);
            continue;
        }
        uint32_t generation = s_generation;
        snprintf(url, sizeof(url), "%s", s_stream_url);
        s_task_busy = true;
        xSemaphoreGive(s_lock);

        audio_speaker_set_music_mode(true);
        bool natural_end = play_stream(url, generation);

        xSemaphoreTake(s_lock, portMAX_DELAY);
        bool stop_requested = s_generation != generation || !s_desired_playing;
        if (!stop_requested) {
            s_desired_playing = false;
            s_playing = false;
        }
        xSemaphoreGive(s_lock);

        if (natural_end && !stop_requested) {
            audio_speaker_stream_finish();
        } else {
            audio_speaker_stream_clear();
        }
        audio_speaker_set_music_mode(false);
        if (!stop_requested && s_finished_callback != NULL) {
            s_finished_callback();
        }
        xSemaphoreTake(s_lock, portMAX_DELAY);
        s_task_busy = false;
        xSemaphoreGive(s_lock);
    }
}

esp_err_t music_player_init(music_player_finished_callback_t finished_callback)
{
    if (provisioning_get_string("device_token", s_token, sizeof(s_token)) != ESP_OK) {
        return ESP_ERR_NOT_FOUND;
    }
    s_finished_callback = finished_callback;
    s_lock = xSemaphoreCreateMutex();
    if (s_lock == NULL) {
        return ESP_ERR_NO_MEM;
    }
    BaseType_t created = xTaskCreate(
        music_task,
        "music",
        MUSIC_TASK_STACK,
        NULL,
        5,
        &s_task
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

esp_err_t music_player_play(const char *stream_url, const char *title)
{
    if (stream_url == NULL || stream_url[0] == '\0' || s_task == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    music_player_stop();
    music_player_wait_stopped(2500);

    xSemaphoreTake(s_lock, portMAX_DELAY);
    snprintf(s_stream_url, sizeof(s_stream_url), "%s", stream_url);
    snprintf(s_title, sizeof(s_title), "%s", title != NULL ? title : "Music");
    ++s_generation;
    s_desired_playing = true;
    s_playing = true;
    xSemaphoreGive(s_lock);
    xTaskNotifyGive(s_task);
    return ESP_OK;
}

void music_player_stop(void)
{
    if (s_task == NULL || s_lock == NULL) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_desired_playing = false;
    ++s_generation;
    s_playing = false;
    xSemaphoreGive(s_lock);
    audio_speaker_stream_clear();
}

void music_player_wait_stopped(uint32_t timeout_ms)
{
    if (s_task == NULL || s_lock == NULL) {
        return;
    }
    int64_t deadline_us = esp_timer_get_time() + (int64_t)timeout_ms * 1000;
    bool busy = true;
    while (busy && esp_timer_get_time() < deadline_us) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        busy = s_task_busy;
        xSemaphoreGive(s_lock);
        if (busy) {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    }
    audio_speaker_stream_clear();
    if (busy) {
        ESP_LOGW(TAG, "music task stop timeout");
        audio_speaker_set_music_mode(false);
    }
}

bool music_player_is_playing(void)
{
    return s_playing;
}
