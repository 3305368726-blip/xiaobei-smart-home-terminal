#pragma once

#define PIN_MIC_BCLK 4
#define PIN_MIC_WS 5
#define PIN_MIC_DATA 6

#define PIN_AMP_BCLK 16
#define PIN_AMP_LRC 15
#define PIN_AMP_DATA 17

#define PIN_BUTTON 7

#define PIN_TFT_SCLK 12
#define PIN_TFT_MOSI 11
#define PIN_TFT_RST 13
#define PIN_TFT_DC 14
#define PIN_TFT_CS 18

#define PIN_PIR 21
#define PIN_LIGHT_AO 1
#define PIN_CJS_RX 40
#define PIN_CJS_TX 41
#define PIN_DHT_DATA 2
#define PIN_LIVING_LIGHT 42
#define PIN_VACUUM_SERVO 47

#define AUDIO_INPUT_SAMPLE_RATE 16000
#define AUDIO_OUTPUT_SAMPLE_RATE 24000

// +6 dB digital gain. Samples are clipped to int16_t to prevent wrap-around.
#define AUDIO_OUTPUT_GAIN_NUM 2
#define AUDIO_OUTPUT_GAIN_DEN 1

// Demo music is mastered quietly; use +12 dB only while music is playing.
#define AUDIO_MUSIC_GAIN_NUM 4
#define AUDIO_MUSIC_GAIN_DEN 1

