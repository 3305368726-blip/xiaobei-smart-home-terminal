#include "audio.h"

#include <math.h>
#include <stdbool.h>
#include <string.h>

#include "board_config.h"
#include "driver/i2s_std.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"

#define AUDIO_PCM_STREAM_BYTES (1024 * 1024)
#define AUDIO_PLAYBACK_BLOCK_BYTES 2048

static const char *TAG = "audio";
static i2s_chan_handle_t s_rx_handle;
static i2s_chan_handle_t s_tx_handle;
static StreamBufferHandle_t s_pcm_stream;
static StaticStreamBuffer_t s_pcm_stream_struct;
static uint8_t *s_pcm_stream_storage;
static TaskHandle_t s_playback_task;
static volatile bool s_mic_running;
static volatile bool s_mic_diagnostic_running;
static volatile bool s_playback_writing;
static audio_rx_callback_t s_rx_callback;
static void *s_rx_user_ctx;
static int32_t s_mic_raw[320 * 2];
static int16_t s_mic_mono[320];
static int16_t s_tx_stereo[2048];
static int16_t s_test_tone[8400];
static int16_t s_tx_silence[480];
static uint8_t s_tx_partial;
static bool s_tx_has_partial;
static bool s_tx_enabled;
static volatile uint32_t s_output_gain_num = AUDIO_OUTPUT_GAIN_NUM;
static volatile uint32_t s_output_gain_den = AUDIO_OUTPUT_GAIN_DEN;

int16_t audio_scale_output_sample(int16_t sample)
{
    uint32_t gain_num = s_output_gain_num;
    uint32_t gain_den = s_output_gain_den;
    int32_t scaled =
        (int32_t)sample * (int32_t)gain_num / (int32_t)gain_den;
    if (scaled > INT16_MAX) {
        return INT16_MAX;
    }
    if (scaled < INT16_MIN) {
        return INT16_MIN;
    }
    return (int16_t)scaled;
}

void audio_speaker_set_music_mode(bool enabled)
{
    if (enabled) {
        s_output_gain_num = AUDIO_MUSIC_GAIN_NUM;
        s_output_gain_den = AUDIO_MUSIC_GAIN_DEN;
    } else {
        s_output_gain_num = AUDIO_OUTPUT_GAIN_NUM;
        s_output_gain_den = AUDIO_OUTPUT_GAIN_DEN;
    }
}

static esp_err_t enable_speaker(void)
{
    if (s_tx_enabled) {
        return ESP_OK;
    }
    ESP_RETURN_ON_ERROR(i2s_channel_enable(s_tx_handle), TAG, "TX enable");
    s_tx_enabled = true;
    return ESP_OK;
}

static esp_err_t init_microphone(void)
{
    i2s_chan_config_t channel_config = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    ESP_RETURN_ON_ERROR(i2s_new_channel(&channel_config, NULL, &s_rx_handle), TAG, "RX channel");

    i2s_std_config_t std_config = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_INPUT_SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
            I2S_DATA_BIT_WIDTH_32BIT,
            I2S_SLOT_MODE_STEREO
        ),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = PIN_MIC_BCLK,
            .ws = PIN_MIC_WS,
            .dout = I2S_GPIO_UNUSED,
            .din = PIN_MIC_DATA,
            .invert_flags = {
                .mclk_inv = false,
                .bclk_inv = false,
                .ws_inv = false,
            },
        },
    };
    ESP_RETURN_ON_ERROR(i2s_channel_init_std_mode(s_rx_handle, &std_config), TAG, "RX mode");
    ESP_RETURN_ON_ERROR(i2s_channel_enable(s_rx_handle), TAG, "RX enable");
    return ESP_OK;
}

static esp_err_t init_speaker(void)
{
    i2s_chan_config_t channel_config = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
    channel_config.dma_desc_num = 8;
    channel_config.dma_frame_num = 256;
    channel_config.auto_clear_after_cb = true;
    ESP_RETURN_ON_ERROR(i2s_new_channel(&channel_config, &s_tx_handle, NULL), TAG, "TX channel");

    i2s_std_config_t std_config = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_OUTPUT_SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(
            I2S_DATA_BIT_WIDTH_16BIT,
            I2S_SLOT_MODE_STEREO
        ),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,
            .bclk = PIN_AMP_BCLK,
            .ws = PIN_AMP_LRC,
            .dout = PIN_AMP_DATA,
            .din = I2S_GPIO_UNUSED,
            .invert_flags = {
                .mclk_inv = false,
                .bclk_inv = false,
                .ws_inv = false,
            },
        },
    };
    ESP_RETURN_ON_ERROR(i2s_channel_init_std_mode(s_tx_handle, &std_config), TAG, "TX mode");
    return ESP_OK;
}

static void microphone_task(void *argument)
{
    (void)argument;
    size_t bytes_read = 0;

    for (;;) {
        if (!s_mic_running) {
            vTaskDelay(pdMS_TO_TICKS(10));
            continue;
        }
        esp_err_t result = i2s_channel_read(
            s_rx_handle,
            s_mic_raw,
            sizeof(s_mic_raw),
            &bytes_read,
            pdMS_TO_TICKS(100)
        );
        if (result != ESP_OK || bytes_read == 0) {
            continue;
        }

        size_t frames = bytes_read / (sizeof(int32_t) * 2);
        for (size_t index = 0; index < frames; ++index) {
            int16_t sample = (int16_t)(s_mic_raw[index * 2] >> 16);
            s_mic_mono[index] = sample;
        }
        if (s_rx_callback != NULL && frames > 0) {
            s_rx_callback(
                (const uint8_t *)s_mic_mono,
                frames * sizeof(int16_t),
                s_rx_user_ctx
            );
        }
    }
}

static void speaker_playback_task(void *argument)
{
    (void)argument;
    uint8_t pcm[AUDIO_PLAYBACK_BLOCK_BYTES];

    for (;;) {
        size_t received = xStreamBufferReceive(
            s_pcm_stream,
            pcm,
            sizeof(pcm),
            pdMS_TO_TICKS(20)
        );
        if (received == 0) {
            continue;
        }
        s_playback_writing = true;
        esp_err_t result = audio_speaker_write(pcm, received);
        s_playback_writing = false;
        if (result != ESP_OK) {
            ESP_LOGW(TAG, "queued speaker write failed: %s", esp_err_to_name(result));
        }
    }
}

esp_err_t audio_init(void)
{
    ESP_RETURN_ON_ERROR(init_microphone(), TAG, "microphone init");
    ESP_RETURN_ON_ERROR(init_speaker(), TAG, "speaker init");
    s_pcm_stream_storage = heap_caps_malloc(
        AUDIO_PCM_STREAM_BYTES,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT
    );
    if (s_pcm_stream_storage == NULL) {
        ESP_LOGE(TAG, "unable to allocate %u-byte speaker buffer in PSRAM",
                 (unsigned)AUDIO_PCM_STREAM_BYTES);
        return ESP_ERR_NO_MEM;
    }
    s_pcm_stream = xStreamBufferCreateStatic(
        AUDIO_PCM_STREAM_BYTES,
        1,
        s_pcm_stream_storage,
        &s_pcm_stream_struct
    );
    if (s_pcm_stream == NULL) {
        return ESP_ERR_NO_MEM;
    }
    BaseType_t playback_created = xTaskCreatePinnedToCore(
        speaker_playback_task,
        "speaker",
        4096,
        NULL,
        12,
        &s_playback_task,
        1
    );
    if (playback_created != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    BaseType_t created = xTaskCreate(
        microphone_task,
        "microphone",
        4096,
        NULL,
        7,
        NULL
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

esp_err_t audio_mic_start(audio_rx_callback_t callback, void *user_ctx)
{
    if (callback == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    if (s_mic_diagnostic_running) {
        return ESP_ERR_INVALID_STATE;
    }
    s_rx_callback = callback;
    s_rx_user_ctx = user_ctx;
    s_mic_running = true;
    return ESP_OK;
}

void audio_mic_stop(void)
{
    s_mic_running = false;
}

esp_err_t audio_microphone_test(
    uint32_t duration_ms,
    uint32_t *peak,
    uint32_t *rms,
    uint32_t *frames
)
{
    if (duration_ms == 0 || peak == NULL || rms == NULL || frames == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    if (s_mic_running || s_mic_diagnostic_running) {
        return ESP_ERR_INVALID_STATE;
    }

    int32_t raw[256 * 2];
    uint32_t collected_frames = 0;
    uint32_t peak_value = 0;
    int64_t sum_squares = 0;
    int64_t started_us = esp_timer_get_time();
    s_mic_diagnostic_running = true;

    while ((esp_timer_get_time() - started_us) / 1000 < duration_ms) {
        size_t bytes_read = 0;
        esp_err_t result = i2s_channel_read(
            s_rx_handle,
            raw,
            sizeof(raw),
            &bytes_read,
            pdMS_TO_TICKS(100)
        );
        if (result != ESP_OK) {
            s_mic_diagnostic_running = false;
            return result;
        }
        size_t block_frames = bytes_read / (sizeof(int32_t) * 2);
        for (size_t index = 0; index < block_frames; ++index) {
            int32_t sample = (int16_t)(raw[index * 2] >> 16);
            uint32_t magnitude = (uint32_t)(sample < 0 ? -sample : sample);
            if (magnitude > peak_value) {
                peak_value = magnitude;
            }
            sum_squares += (int64_t)sample * sample;
        }
        collected_frames += block_frames;
    }
    s_mic_diagnostic_running = false;

    if (collected_frames == 0) {
        return ESP_ERR_TIMEOUT;
    }
    *peak = peak_value;
    *rms = (uint32_t)sqrtf((float)sum_squares / (float)collected_frames);
    *frames = collected_frames;
    return ESP_OK;
}

void audio_speaker_stream_start(void)
{
    s_tx_has_partial = false;
    if (s_pcm_stream != NULL) {
        xStreamBufferReset(s_pcm_stream);
    }
    esp_err_t result = enable_speaker();
    if (result != ESP_OK) {
        ESP_LOGE(TAG, "speaker enable failed: %s", esp_err_to_name(result));
    }
}

void audio_speaker_stream_clear(void)
{
    s_tx_has_partial = false;
    if (s_pcm_stream != NULL) {
        xStreamBufferReset(s_pcm_stream);
    }
}

void audio_speaker_stream_finish(void)
{
    int64_t deadline_us = esp_timer_get_time() + 8000000;
    while (s_pcm_stream != NULL &&
           (xStreamBufferBytesAvailable(s_pcm_stream) > 0 || s_playback_writing) &&
           esp_timer_get_time() < deadline_us) {
        vTaskDelay(pdMS_TO_TICKS(5));
    }
    if (s_pcm_stream != NULL &&
        (xStreamBufferBytesAvailable(s_pcm_stream) > 0 || s_playback_writing)) {
        ESP_LOGW(TAG, "speaker queue drain timeout");
    }
    s_tx_has_partial = false;
    if (!s_tx_enabled) {
        return;
    }
    size_t written = 0;
    esp_err_t result = i2s_channel_write(
        s_tx_handle,
        s_tx_silence,
        sizeof(s_tx_silence),
        &written,
        pdMS_TO_TICKS(200)
    );
    if (result != ESP_OK) {
        ESP_LOGW(TAG, "speaker silence flush failed: %s", esp_err_to_name(result));
    }
    vTaskDelay(pdMS_TO_TICKS(15));
    result = i2s_channel_disable(s_tx_handle);
    if (result == ESP_OK) {
        s_tx_enabled = false;
    } else {
        ESP_LOGW(TAG, "speaker disable failed: %s", esp_err_to_name(result));
    }
}

esp_err_t audio_speaker_enqueue(const uint8_t *pcm, size_t len)
{
    if (pcm == NULL || len == 0 || s_pcm_stream == NULL) {
        return ESP_ERR_INVALID_ARG;
    }
    size_t offset = 0;
    int64_t deadline_us = esp_timer_get_time() + 1000000;
    while (offset < len) {
        size_t sent = xStreamBufferSend(
            s_pcm_stream,
            pcm + offset,
            len - offset,
            pdMS_TO_TICKS(100)
        );
        offset += sent;
        if (offset == len) {
            return ESP_OK;
        }
        if (esp_timer_get_time() >= deadline_us) {
            return ESP_ERR_TIMEOUT;
        }
    }
    return ESP_OK;
}

esp_err_t audio_speaker_write(const uint8_t *pcm, size_t len)
{
    if (pcm == NULL || len == 0) {
        return ESP_ERR_INVALID_ARG;
    }
    ESP_RETURN_ON_ERROR(enable_speaker(), TAG, "speaker enable");
    size_t offset = 0;
    size_t written = 0;

    if (s_tx_has_partial) {
        int16_t sample = audio_scale_output_sample(
            (int16_t)((uint16_t)s_tx_partial | ((uint16_t)pcm[0] << 8))
        );
        s_tx_stereo[0] = sample;
        s_tx_stereo[1] = sample;
        ESP_RETURN_ON_ERROR(
            i2s_channel_write(
                s_tx_handle,
                s_tx_stereo,
                2 * sizeof(int16_t),
                &written,
                pdMS_TO_TICKS(1000)
            ),
            TAG,
            "speaker partial write"
        );
        s_tx_has_partial = false;
        offset = 1;
    }

    while (offset + 1 < len) {
        size_t batch = (len - offset) / sizeof(int16_t);
        if (batch > (sizeof(s_tx_stereo) / sizeof(s_tx_stereo[0])) / 2) {
            batch = (sizeof(s_tx_stereo) / sizeof(s_tx_stereo[0])) / 2;
        }
        for (size_t index = 0; index < batch; ++index) {
            size_t byte_offset = offset + index * sizeof(int16_t);
            int16_t sample = audio_scale_output_sample(
                (int16_t)(
                    (uint16_t)pcm[byte_offset] |
                    ((uint16_t)pcm[byte_offset + 1] << 8)
                )
            );
            s_tx_stereo[index * 2] = sample;
            s_tx_stereo[index * 2 + 1] = sample;
        }
        ESP_RETURN_ON_ERROR(
            i2s_channel_write(
                s_tx_handle,
                s_tx_stereo,
                batch * 2 * sizeof(int16_t),
                &written,
                pdMS_TO_TICKS(1000)
            ),
            TAG,
            "speaker write"
        );
        offset += batch * sizeof(int16_t);
    }
    if (offset < len) {
        s_tx_partial = pcm[offset];
        s_tx_has_partial = true;
    }
    return ESP_OK;
}

esp_err_t audio_speaker_self_test(void)
{
    static const float frequencies[] = {523.25f, 659.25f, 783.99f};
    const size_t sample_count = sizeof(s_test_tone) / sizeof(s_test_tone[0]);

    audio_mic_stop();
    audio_speaker_stream_start();
    for (size_t tone = 0; tone < sizeof(frequencies) / sizeof(frequencies[0]); ++tone) {
        for (size_t index = 0; index < sample_count; ++index) {
            float seconds = (float)index / (float)AUDIO_OUTPUT_SAMPLE_RATE;
            float position = (float)index / (float)(sample_count - 1);
            float envelope = position < 0.08f ? position / 0.08f : (1.0f - position) / 0.08f;
            if (envelope > 1.0f) {
                envelope = 1.0f;
            }
            float wave = sinf(2.0f * 3.14159265f * frequencies[tone] * seconds);
            s_test_tone[index] = (int16_t)(wave * envelope * 2200.0f);
        }
        ESP_RETURN_ON_ERROR(
            audio_speaker_write(
                (const uint8_t *)s_test_tone,
                sizeof(s_test_tone)
            ),
            TAG,
            "speaker self-test"
        );
        vTaskDelay(pdMS_TO_TICKS(90));
    }
    audio_speaker_stream_finish();
    return ESP_OK;
}

esp_err_t audio_speaker_continuous_test(
    uint32_t duration_ms,
    uint32_t *blocks,
    uint32_t *max_block_us
)
{
    static int16_t tone[1024];
    static const int16_t sine_1khz[24] = {
        0, 564, 1103, 1596, 2000, 2320, 2529, 2610, 2610, 2529, 2320, 2000,
        0, -564, -1103, -1596, -2000, -2320, -2529, -2610, -2610, -2529,
        -2320, -2000
    };
    if (duration_ms == 0 || blocks == NULL || max_block_us == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    *blocks = 0;
    *max_block_us = 0;
    audio_speaker_stream_start();
    int64_t deadline_us = esp_timer_get_time() + (int64_t)duration_ms * 1000;
    esp_err_t result = ESP_OK;

    while (esp_timer_get_time() < deadline_us) {
        uint32_t block_index = *blocks;
        for (size_t index = 0; index < sizeof(tone) / sizeof(tone[0]); ++index) {
            size_t phase = (block_index * (sizeof(tone) / sizeof(tone[0])) + index) %
                           (sizeof(sine_1khz) / sizeof(sine_1khz[0]));
            tone[index] = sine_1khz[phase];
        }

        int64_t started_us = esp_timer_get_time();
        result = audio_speaker_write((const uint8_t *)tone, sizeof(tone));
        uint32_t elapsed_us =
            (uint32_t)(esp_timer_get_time() - started_us);
        if (elapsed_us > *max_block_us) {
            *max_block_us = elapsed_us;
        }
        if (result != ESP_OK) {
            break;
        }
        ++*blocks;
    }

    audio_speaker_stream_finish();
    return result;
}

esp_err_t audio_speaker_jitter_test(
    uint32_t duration_ms,
    uint32_t *queued_bytes,
    uint32_t *capacity
)
{
    static int16_t tone[3000];
    static const int16_t sine_1khz[24] = {
        0, 564, 1103, 1596, 2000, 2320, 2529, 2610, 2610, 2529, 2320, 2000,
        0, -564, -1103, -1596, -2000, -2320, -2529, -2610, -2610, -2529,
        -2320, -2000
    };
    if (duration_ms == 0 || queued_bytes == NULL || capacity == NULL) {
        return ESP_ERR_INVALID_ARG;
    }

    size_t total_bytes =
        (size_t)duration_ms * AUDIO_OUTPUT_SAMPLE_RATE / 1000 * sizeof(int16_t);
    size_t offset = 0;
    uint32_t phase_offset = 0;
    esp_err_t result = ESP_OK;

    *queued_bytes = 0;
    *capacity = AUDIO_PCM_STREAM_BYTES;
    audio_speaker_stream_start();
    while (offset < total_bytes) {
        size_t chunk_bytes = sizeof(tone);
        if (chunk_bytes > total_bytes - offset) {
            chunk_bytes = total_bytes - offset;
        }
        size_t frames = chunk_bytes / sizeof(int16_t);
        for (size_t index = 0; index < frames; ++index) {
            tone[index] = sine_1khz[
                (phase_offset + index) %
                (sizeof(sine_1khz) / sizeof(sine_1khz[0]))
            ];
        }
        result = audio_speaker_enqueue((const uint8_t *)tone, chunk_bytes);
        if (result != ESP_OK) {
            break;
        }
        offset += chunk_bytes;
        phase_offset += (uint32_t)frames;
        *queued_bytes = (uint32_t)offset;
        vTaskDelay(pdMS_TO_TICKS(70));
    }

    audio_speaker_stream_finish();
    return result;
}

