#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

typedef void (*audio_rx_callback_t)(const uint8_t *pcm, size_t len, void *user_ctx);

esp_err_t audio_init(void);
esp_err_t audio_mic_start(audio_rx_callback_t callback, void *user_ctx);
void audio_mic_stop(void);
esp_err_t audio_microphone_test(
    uint32_t duration_ms,
    uint32_t *peak,
    uint32_t *rms,
    uint32_t *frames
);
void audio_speaker_stream_start(void);
void audio_speaker_stream_clear(void);
void audio_speaker_stream_finish(void);
void audio_speaker_set_music_mode(bool enabled);
esp_err_t audio_speaker_write(const uint8_t *pcm, size_t len);
esp_err_t audio_speaker_enqueue(const uint8_t *pcm, size_t len);
esp_err_t audio_speaker_self_test(void);
esp_err_t audio_speaker_continuous_test(
    uint32_t duration_ms,
    uint32_t *blocks,
    uint32_t *max_block_us
);
esp_err_t audio_speaker_jitter_test(
    uint32_t duration_ms,
    uint32_t *queued_bytes,
    uint32_t *capacity
);
int16_t audio_scale_output_sample(int16_t sample);

