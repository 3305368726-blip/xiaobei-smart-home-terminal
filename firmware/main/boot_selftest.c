#include "boot_selftest.h"

#include <stdint.h>

#include "audio.h"
#include "esp_err.h"
#include "esp_log.h"

#define MICROPHONE_TEST_MS 250

static const char *TAG = "selftest";

void boot_selftest_run(bool display_ready, bool audio_ready, bool provisioning_ready)
{
    uint32_t peak = 0;
    uint32_t rms = 0;
    uint32_t frames = 0;
    esp_err_t microphone_result = audio_microphone_test(
        MICROPHONE_TEST_MS,
        &peak,
        &rms,
        &frames
    );
    bool microphone_ready = microphone_result == ESP_OK && frames > 0;

    ESP_LOGI(
        TAG,
        "boot selftest nvs=ok display=%s audio=%s microphone=%s provisioning=%s",
        display_ready ? "ok" : "fail",
        audio_ready ? "ok" : "fail",
        microphone_ready ? "ok" : esp_err_to_name(microphone_result),
        provisioning_ready ? "ok" : "fail"
    );
    ESP_LOGI(
        TAG,
        "microphone frames=%u peak=%u rms=%u",
        (unsigned)frames,
        (unsigned)peak,
        (unsigned)rms
    );
}
