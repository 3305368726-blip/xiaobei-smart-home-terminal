#include "audio.h"
#include "board.h"
#include "boot_selftest.h"
#include "cjs701.h"
#include "dht22.h"
#include "display.h"
#include "esp_log.h"
#include "light_sensor.h"
#include "living_light.h"
#include "mqtt_telemetry.h"
#include "nvs_flash.h"
#include "pir_sensor.h"
#include "provisioning.h"
#include "screen_mode.h"
#include "vacuum_servo.h"
#include "voice_session.h"
#include "wifi_manager.h"

static const char *TAG = "xiaobei";

void app_main(void)
{
    esp_err_t result = nvs_flash_init();
    if (result == ESP_ERR_NVS_NO_FREE_PAGES || result == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        result = nvs_flash_init();
    }
    ESP_ERROR_CHECK(result);
    ESP_ERROR_CHECK(board_init());
    ESP_ERROR_CHECK(living_light_init());
    ESP_ERROR_CHECK(vacuum_servo_init());
    if (pir_sensor_init() != ESP_OK) {
        ESP_LOGW(TAG, "PIR sensor unavailable");
    }
    if (light_sensor_init() != ESP_OK) {
        ESP_LOGW(TAG, "light sensor unavailable");
    }
    if (cjs701_init() != ESP_OK) {
        ESP_LOGW(TAG, "CJS-701 unavailable");
    }
    if (dht22_init() != ESP_OK) {
        ESP_LOGW(TAG, "DHT22 unavailable");
    }
    esp_err_t display_result = display_init();
    if (display_result != ESP_OK) {
        ESP_LOGW(TAG, "TFT unavailable: %s", esp_err_to_name(display_result));
    }
    screen_mode_init();
    ESP_ERROR_CHECK(audio_init());
    ESP_ERROR_CHECK(provisioning_init());
    boot_selftest_run(display_result == ESP_OK, true, provisioning_is_ready());
    ESP_ERROR_CHECK(wifi_manager_init());
    board_set_state(BOARD_STATE_IDLE);
    ESP_LOGI(TAG, "Xiaobei hardware foundation ready");

    if (!provisioning_is_ready()) {
        ESP_LOGW(TAG, "Connect USB serial at 115200 and type help to provision");
        board_set_state(BOARD_STATE_OFFLINE);
        return;
    }

    esp_err_t wifi_result = wifi_manager_start();
    if (wifi_result == ESP_OK) {
        wifi_manager_wait_connected(15000);
        esp_err_t telemetry_result = mqtt_telemetry_start();
        if (telemetry_result != ESP_OK) {
            ESP_LOGW(
                TAG,
                "MQTT telemetry unavailable: %s",
                esp_err_to_name(telemetry_result)
            );
        }
    } else {
        board_set_state(BOARD_STATE_OFFLINE);
    }

    esp_err_t session_result = voice_session_init();
    if (session_result != ESP_OK) {
        ESP_LOGE(TAG, "voice session init failed: %s", esp_err_to_name(session_result));
        board_set_state(BOARD_STATE_ERROR);
    }
}
