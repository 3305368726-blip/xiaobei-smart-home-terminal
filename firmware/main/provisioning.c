#include "provisioning.h"

#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "audio.h"
#include "board_config.h"
#include "cjs701.h"
#include "dht22.h"
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs.h"
#include "light_sensor.h"
#include "living_light.h"
#include "pir_sensor.h"
#include "screen_mode.h"
#include "vacuum_servo.h"
#include "ws_client.h"

#define CONFIG_NAMESPACE "xiaobei"
#define CONFIG_LINE_SIZE 384

static const char *TAG = "provisioning";
static volatile uint32_t s_stream_bytes;
static volatile uint32_t s_stream_peak;

static bool valid_identifier(const char *value)
{
    if (value == NULL || value[0] == '\0' || value[0] == '-') {
        return false;
    }
    size_t length = strlen(value);
    if (length > 63) {
        return false;
    }
    for (size_t index = 0; index < length; ++index) {
        char ch = value[index];
        if (!((ch >= 'a' && ch <= 'z') ||
              (ch >= '0' && ch <= '9') ||
              ch == '-')) {
            return false;
        }
    }
    return true;
}

static void microphone_stream_test_callback(
    const uint8_t *pcm,
    size_t len,
    void *user_ctx
)
{
    (void)user_ctx;
    s_stream_bytes += len;
    const int16_t *samples = (const int16_t *)pcm;
    size_t count = len / sizeof(int16_t);
    for (size_t index = 0; index < count; ++index) {
        int32_t sample = samples[index];
        uint32_t magnitude = (uint32_t)(sample < 0 ? -sample : sample);
        if (magnitude > s_stream_peak) {
            s_stream_peak = magnitude;
        }
    }
}

static void send_help(void)
{
    printf("\nXiaobei provisioning commands:\n");
    printf("  wifi <ssid> <password>\n");
    printf("  server <wss-url>\n");
    printf("  device <device-id> <token>\n");
    printf("  home <home-id>\n");
    printf("  mqtt <mqtts-uri> <username> <password>\n");
    printf("  speaker                 play a three-tone speaker test\n");
    printf("  gaincheck               verify output gain and clipping\n");
    printf("  tonecheck [seconds]     play a gap-free 1 kHz diagnostic tone\n");
    printf("  queuecheck [seconds]    play bursty PCM through the jitter buffer\n");
    printf("  pir                     read the HC-SR501 digital output\n");
    printf("  light                   read the photoresistor ADC value\n");
    printf("  air                     show the latest CJS-701 measurement\n");
    printf("  airdiag                 show CJS-701 UART diagnostics\n");
    printf("  airparse                parse the documented CJS-701 sample frame\n");
    printf("  dht                     show the latest DHT22 measurement\n");
    printf("  sensors                 print all environmental sensor readings\n");
    printf("  bulb [on|off]           read or set the living-room status bulb\n");
    printf("  servo [on|off]          read or set the vacuum simulation servo\n");
    printf("  button                  show the current active-high button level\n");
    printf("  buttonwatch [seconds]   log button level changes for 5 seconds by default\n");
    printf("  mic [seconds]           measure microphone peak/RMS for 2 seconds by default\n");
    printf("  streamtest [seconds]    exercise the normal microphone task for 3 seconds\n");
    printf("  wstest [frames] [ms]    send 640-byte WebSocket frames for transport diagnostics\n");
    printf("  screen [data|face|answer] show or switch TFT data / face / answer page\n");
    printf("  show\n");
    printf("  reboot\n\n");
}

static void print_cjs701_reading(void)
{
    cjs701_reading_t reading;
    esp_err_t result = cjs701_get_latest(&reading);
    if (result != ESP_OK) {
        printf("air valid=0 error=%s\n", esp_err_to_name(result));
        return;
    }
    printf(
        "air valid=1 hcho_mg_m3=%.3f tvoc_mg_m3=%.3f eco2_ppm=%u "
        "temp_c=%.2f humidity_pct=%.2f aqi=%u eco_ppm=%.1f age_ms=%lu\n",
        reading.hcho_mg_m3,
        reading.tvoc_mg_m3,
        (unsigned)reading.eco2_ppm,
        reading.temp_c,
        reading.humidity_pct,
        (unsigned)reading.aqi,
        reading.eco_ppm,
        (unsigned long)reading.age_ms
    );
}

static void print_cjs701_diagnostics(void)
{
    cjs701_diagnostics_t diagnostics;
    cjs701_get_diagnostics(&diagnostics);
    printf(
        "airdiag rx_bytes=%lu valid_frames=%lu checksum_errors=%lu "
        "parse_errors=%lu has_rx=%d last_rx_age_ms=%lu tail=",
        (unsigned long)diagnostics.rx_bytes,
        (unsigned long)diagnostics.valid_frames,
        (unsigned long)diagnostics.checksum_errors,
        (unsigned long)diagnostics.parse_errors,
        diagnostics.has_rx ? 1 : 0,
        (unsigned long)diagnostics.last_rx_age_ms
    );
    for (size_t index = 0; index < diagnostics.tail_len; ++index) {
        printf("%02X", diagnostics.tail[index]);
    }
    printf("\n");
}

static void print_dht22_reading(void)
{
    dht22_reading_t reading;
    esp_err_t result = dht22_get_latest(&reading);
    if (result != ESP_OK) {
        printf(
            "dht valid=0 error=%s errors=%lu\n",
            esp_err_to_name(result),
            (unsigned long)reading.error_count
        );
        return;
    }
    printf(
        "dht valid=1 temperature_c=%.1f humidity_pct=%.1f "
        "age_ms=%lu errors=%lu\n",
        reading.temperature_c,
        reading.humidity_pct,
        (unsigned long)reading.age_ms,
        (unsigned long)reading.error_count
    );
}

static void run_websocket_upload_test(int frames, int interval_ms)
{
    if (frames < 1 || frames > 200 || interval_ms < 0 || interval_ms > 2000) {
        printf("usage: wstest [1-200 frames] [0-2000 ms]\n");
        return;
    }
    if (!ws_client_is_connected()) {
        printf("wstest result=disconnected\n");
        return;
    }

    static const char start[] =
        "{\"type\":\"utterance_start\",\"turn_id\":\"turn-wstest\"}";
    static const char cancel[] =
        "{\"type\":\"utterance_cancel\",\"turn_id\":\"turn-wstest\"}";
    static uint8_t pcm[640];
    memset(pcm, 0, sizeof(pcm));

    esp_err_t result = ws_client_send_text(start);
    int sent = 0;
    int64_t started_us = esp_timer_get_time();
    while (result == ESP_OK && sent < frames) {
        result = ws_client_send_binary(pcm, sizeof(pcm));
        if (result != ESP_OK) {
            break;
        }
        ++sent;
        if (interval_ms > 0) {
            vTaskDelay(pdMS_TO_TICKS(interval_ms));
        }
    }
    int64_t elapsed_ms = (esp_timer_get_time() - started_us) / 1000;
    esp_err_t cancel_result = ws_client_send_text(cancel);
    printf(
        "wstest sent=%d/%d frame_bytes=640 interval_ms=%d elapsed_ms=%lld "
        "send_result=%s cancel_result=%s\n",
        sent,
        frames,
        interval_ms,
        (long long)elapsed_ms,
        esp_err_to_name(result),
        esp_err_to_name(cancel_result)
    );
}

static esp_err_t save_string(const char *key, const char *value)
{
    nvs_handle_t handle;
    esp_err_t result = nvs_open(CONFIG_NAMESPACE, NVS_READWRITE, &handle);
    if (result != ESP_OK) {
        return result;
    }
    result = nvs_set_str(handle, key, value);
    if (result == ESP_OK) {
        result = nvs_commit(handle);
    }
    nvs_close(handle);
    return result;
}

esp_err_t provisioning_get_string(const char *key, char *output, size_t output_size)
{
    nvs_handle_t handle;
    esp_err_t result = nvs_open(CONFIG_NAMESPACE, NVS_READONLY, &handle);
    if (result != ESP_OK) {
        return result;
    }
    size_t required = output_size;
    result = nvs_get_str(handle, key, output, &required);
    nvs_close(handle);
    return result;
}

bool provisioning_is_ready(void)
{
    char value[CONFIG_LINE_SIZE];
    return provisioning_get_string("wifi_ssid", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("server_url", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("device_id", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("device_token", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("home_id", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("mqtt_uri", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("mqtt_username", value, sizeof(value)) == ESP_OK &&
           provisioning_get_string("mqtt_password", value, sizeof(value)) == ESP_OK;
}

static void handle_command(char *line)
{
    line[strcspn(line, "\r\n")] = '\0';
    char *command = strtok(line, " ");
    if (command == NULL) {
        return;
    }

    if (strcmp(command, "help") == 0) {
        send_help();
    } else if (strcmp(command, "wifi") == 0) {
        const char *ssid = strtok(NULL, " ");
        const char *password = strtok(NULL, " ");
        if (ssid == NULL || password == NULL) {
            printf("usage: wifi <ssid> <password>\n");
            return;
        }
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("wifi_ssid", ssid));
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("wifi_password", password));
        printf("Wi-Fi saved. Run reboot.\n");
    } else if (strcmp(command, "server") == 0) {
        const char *url = strtok(NULL, " ");
        if (url == NULL) {
            printf("usage: server <wss-url>\n");
            return;
        }
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("server_url", url));
        printf("Server URL saved. Run reboot.\n");
    } else if (strcmp(command, "device") == 0) {
        const char *device_id = strtok(NULL, " ");
        const char *token = strtok(NULL, " ");
        if (device_id == NULL || token == NULL) {
            printf("usage: device <device-id> <token>\n");
            return;
        }
        if (!valid_identifier(device_id)) {
            printf("device-id must use lowercase letters, digits and hyphens\n");
            return;
        }
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("device_id", device_id));
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("device_token", token));
        printf("Device identity saved. Run reboot.\n");
    } else if (strcmp(command, "home") == 0) {
        const char *home_id = strtok(NULL, " ");
        if (home_id == NULL) {
            printf("usage: home <home-id>\n");
            return;
        }
        if (!valid_identifier(home_id)) {
            printf("home-id must use lowercase letters, digits and hyphens\n");
            return;
        }
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("home_id", home_id));
        printf("Home ID saved. Run reboot.\n");
    } else if (strcmp(command, "mqtt") == 0) {
        const char *uri = strtok(NULL, " ");
        const char *username = strtok(NULL, " ");
        const char *password = strtok(NULL, " ");
        if (uri == NULL || username == NULL || password == NULL) {
            printf("usage: mqtt <mqtts-uri> <username> <password>\n");
            return;
        }
        if (strncmp(uri, "mqtts://", 8) != 0) {
            printf("MQTT URI must use mqtts://\n");
            return;
        }
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("mqtt_uri", uri));
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("mqtt_username", username));
        ESP_ERROR_CHECK_WITHOUT_ABORT(save_string("mqtt_password", password));
        printf("MQTT telemetry settings saved. Run reboot.\n");
    } else if (strcmp(command, "speaker") == 0) {
        printf("Playing speaker self-test...\n");
        esp_err_t result = audio_speaker_self_test();
        printf("Speaker self-test: %s\n", esp_err_to_name(result));
    } else if (strcmp(command, "gaincheck") == 0) {
        static const int16_t inputs[] = {
            0, 1000, -1000, 16384, -16384, INT16_MAX, INT16_MIN
        };
        printf("gaincheck=");
        for (size_t index = 0; index < sizeof(inputs) / sizeof(inputs[0]); ++index) {
            printf(
                "%s%d",
                index == 0 ? "" : ",",
                audio_scale_output_sample(inputs[index])
            );
        }
        printf("\n");
    } else if (strcmp(command, "tonecheck") == 0) {
        const char *seconds = strtok(NULL, " ");
        int duration = seconds == NULL ? 4 : atoi(seconds);
        if (duration < 1 || duration > 10) {
            printf("usage: tonecheck [1-10 seconds]\n");
            return;
        }
        uint32_t blocks = 0;
        uint32_t max_block_us = 0;
        esp_err_t result = audio_speaker_continuous_test(
            (uint32_t)duration * 1000,
            &blocks,
            &max_block_us
        );
        printf(
            "tonecheck done result=%s blocks=%lu max_block_us=%lu\n",
            esp_err_to_name(result),
            (unsigned long)blocks,
            (unsigned long)max_block_us
        );
    } else if (strcmp(command, "queuecheck") == 0) {
        const char *seconds = strtok(NULL, " ");
        int duration = seconds == NULL ? 4 : atoi(seconds);
        if (duration < 1 || duration > 10) {
            printf("usage: queuecheck [1-10 seconds]\n");
            return;
        }
        uint32_t queued_bytes = 0;
        uint32_t capacity = 0;
        esp_err_t result = audio_speaker_jitter_test(
            (uint32_t)duration * 1000,
            &queued_bytes,
            &capacity
        );
        printf(
            "queuecheck done result=%s queued_bytes=%lu capacity=%lu\n",
            esp_err_to_name(result),
            (unsigned long)queued_bytes,
            (unsigned long)capacity
        );
    } else if (strcmp(command, "pir") == 0) {
        pir_sensor_snapshot_t snapshot = {0};
        pir_sensor_get_snapshot(&snapshot);
        printf(
            "pir_raw=%d trigger=%d occupied=%d state=%s "
            "last_motion_age_ms=%llu off_delay_ms=%lu display=%d\n",
            snapshot.raw_detected ? 1 : 0,
            snapshot.trigger_detected ? 1 : 0,
            snapshot.occupied ? 1 : 0,
            snapshot.occupied ? "OCCUPIED" : "EMPTY",
            (unsigned long long)snapshot.last_motion_age_ms,
            (unsigned long)snapshot.off_delay_ms,
            pir_sensor_display_occupied() ? 1 : 0
        );
    } else if (strcmp(command, "light") == 0) {
        light_sensor_reading_t reading;
        esp_err_t result = light_sensor_read(&reading);
        if (result == ESP_OK) {
            printf(
                "light_raw=%d light_mv=%d\n",
                reading.raw,
                reading.millivolts
            );
        } else {
            printf("light_raw=0 error=%s\n", esp_err_to_name(result));
        }
    } else if (strcmp(command, "air") == 0) {
        print_cjs701_reading();
    } else if (strcmp(command, "airdiag") == 0) {
        print_cjs701_diagnostics();
    } else if (strcmp(command, "airparse") == 0) {
        static const uint8_t sample[] = {
            0xFF, 0x07, 0x00, 0x05, 0x00, 0x28,
            0x01, 0xA2, 0x31, 0x91, 0x1A, 0x09,
            0x00, 0x0E, 0x00, 0x00, 0x39, 0x02
        };
        cjs701_reading_t reading;
        esp_err_t result = cjs701_parse_frame_preview(sample, &reading);
        if (result == ESP_OK) {
            printf(
                "airparse valid=1 hcho_mg_m3=%.3f tvoc_mg_m3=%.3f "
                "eco2_ppm=%u temp_c=%.2f humidity_pct=%.2f aqi=%u "
                "eco_ppm=%.1f\n",
                reading.hcho_mg_m3,
                reading.tvoc_mg_m3,
                (unsigned)reading.eco2_ppm,
                reading.temp_c,
                reading.humidity_pct,
                (unsigned)reading.aqi,
                reading.eco_ppm
            );
        } else {
            printf("airparse valid=0 error=%s\n", esp_err_to_name(result));
        }
    } else if (strcmp(command, "dht") == 0) {
        print_dht22_reading();
    } else if (strcmp(command, "sensors") == 0) {
        light_sensor_reading_t light;
        cjs701_reading_t air;
        dht22_reading_t dht;
        esp_err_t light_result = light_sensor_read(&light);
        bool air_valid = cjs701_get_latest(&air) == ESP_OK;
        bool dht_valid = dht22_get_latest(&dht) == ESP_OK;
        pir_sensor_snapshot_t motion = {0};
        pir_sensor_get_snapshot(&motion);
        printf(
            "sensors pir_raw=%d pir_occupied=%d light_raw=%d "
            "air_valid=%d dht_valid=%d\n",
            motion.raw_detected ? 1 : 0,
            motion.occupied ? 1 : 0,
            light_result == ESP_OK ? light.raw : 0,
            air_valid ? 1 : 0,
            dht_valid ? 1 : 0
        );
        printf(
            "sensors_details light_mv=%d\n",
            light_result == ESP_OK ? light.millivolts : 0
        );
        if (air_valid) {
            printf(
                "sensors_air hcho_mg_m3=%.3f tvoc_mg_m3=%.3f "
                "eco2_ppm=%u temp_c=%.2f humidity_pct=%.2f aqi=%u "
                "eco_ppm=%.1f age_ms=%lu\n",
                air.hcho_mg_m3,
                air.tvoc_mg_m3,
                (unsigned)air.eco2_ppm,
                air.temp_c,
                air.humidity_pct,
                (unsigned)air.aqi,
                air.eco_ppm,
                (unsigned long)air.age_ms
            );
        }
        if (dht_valid) {
            printf(
                "sensors_dht temperature_c=%.1f humidity_pct=%.1f "
                "age_ms=%lu errors=%lu\n",
                dht.temperature_c,
                dht.humidity_pct,
                (unsigned long)dht.age_ms,
                (unsigned long)dht.error_count
            );
        }
    } else if (strcmp(command, "bulb") == 0) {
        const char *mode = strtok(NULL, " ");
        if (mode == NULL) {
            printf(
                "bulb pin=GPIO%d state=%s\n",
                PIN_LIVING_LIGHT,
                living_light_get() ? "ON" : "OFF"
            );
        } else if (strcmp(mode, "on") == 0 || strcmp(mode, "off") == 0) {
            bool enabled = strcmp(mode, "on") == 0;
            esp_err_t result = living_light_set(enabled);
            printf(
                "bulb pin=GPIO%d state=%s result=%s\n",
                PIN_LIVING_LIGHT,
                enabled ? "ON" : "OFF",
                esp_err_to_name(result)
            );
        } else {
            printf("usage: bulb [on|off]\n");
        }
    } else if (strcmp(command, "servo") == 0) {
        const char *mode = strtok(NULL, " ");
        if (mode == NULL) {
            printf(
                "servo pin=GPIO%d state=%s\n",
                PIN_VACUUM_SERVO,
                vacuum_servo_get() ? "SWEEP" : "CENTER"
            );
        } else if (strcmp(mode, "on") == 0 || strcmp(mode, "off") == 0) {
            bool enabled = strcmp(mode, "on") == 0;
            esp_err_t result = vacuum_servo_set(enabled);
            printf(
                "servo pin=GPIO%d state=%s result=%s\n",
                PIN_VACUUM_SERVO,
                enabled ? "SWEEP" : "CENTER",
                esp_err_to_name(result)
            );
        } else {
            printf("usage: servo [on|off]\n");
        }
    } else if (strcmp(command, "button") == 0) {
        int level = gpio_get_level(PIN_BUTTON);
        printf(
            "button_level=%d state=%s\n",
            level,
            level == 1 ? "PRESSED" : "RELEASED"
        );
    } else if (strcmp(command, "buttonwatch") == 0) {
        const char *seconds = strtok(NULL, " ");
        int duration = seconds == NULL ? 5 : atoi(seconds);
        if (duration < 1 || duration > 10) {
            printf("usage: buttonwatch [1-10 seconds]\n");
            return;
        }
        int previous = gpio_get_level(PIN_BUTTON);
        printf(
            "buttonwatch start: level=%d state=%s\n",
            previous,
            previous == 1 ? "PRESSED" : "RELEASED"
        );
        int64_t deadline_us = esp_timer_get_time() + (int64_t)duration * 1000000;
        while (esp_timer_get_time() < deadline_us) {
            vTaskDelay(pdMS_TO_TICKS(10));
            int level = gpio_get_level(PIN_BUTTON);
            if (level != previous) {
                previous = level;
                printf(
                    "button_level=%d state=%s\n",
                    level,
                    level == 1 ? "PRESSED" : "RELEASED"
                );
            }
        }
        printf("buttonwatch end: level=%d\n", previous);
    } else if (strcmp(command, "mic") == 0) {
        const char *seconds = strtok(NULL, " ");
        int duration = seconds == NULL ? 2 : atoi(seconds);
        if (duration < 1 || duration > 5) {
            printf("usage: mic [1-5 seconds]\n");
            return;
        }
        uint32_t peak = 0;
        uint32_t rms = 0;
        uint32_t frames = 0;
        printf("microphone test: capturing %d seconds...\n", duration);
        esp_err_t result = audio_microphone_test(
            (uint32_t)duration * 1000,
            &peak,
            &rms,
            &frames
        );
        printf(
            "Microphone test: %s peak=%lu rms=%lu frames=%lu\n",
            esp_err_to_name(result),
            (unsigned long)peak,
            (unsigned long)rms,
            (unsigned long)frames
        );
    } else if (strcmp(command, "streamtest") == 0) {
        const char *seconds = strtok(NULL, " ");
        int duration = seconds == NULL ? 3 : atoi(seconds);
        if (duration < 1 || duration > 5) {
            printf("usage: streamtest [1-5 seconds]\n");
            return;
        }
        s_stream_bytes = 0;
        s_stream_peak = 0;
        esp_err_t result = audio_mic_start(microphone_stream_test_callback, NULL);
        if (result == ESP_OK) {
            vTaskDelay(pdMS_TO_TICKS((uint32_t)duration * 1000));
            audio_mic_stop();
        }
        printf(
            "Microphone stream test: %s bytes=%lu peak=%lu\n",
            esp_err_to_name(result),
            (unsigned long)s_stream_bytes,
            (unsigned long)s_stream_peak
        );
    } else if (strcmp(command, "wstest") == 0) {
        const char *frames_text = strtok(NULL, " ");
        const char *interval_text = strtok(NULL, " ");
        int frames = frames_text == NULL ? 20 : atoi(frames_text);
        int interval_ms = interval_text == NULL ? 20 : atoi(interval_text);
        run_websocket_upload_test(frames, interval_ms);
    } else if (strcmp(command, "screen") == 0) {
        const char *mode = strtok(NULL, " ");
        if (mode == NULL) {
            printf("screen=%s\n", screen_mode_name(screen_mode_current()));
        } else if (strcmp(mode, "data") == 0) {
            screen_mode_set_manual(SCREEN_MODE_DATA);
            printf("screen=data\n");
        } else if (strcmp(mode, "face") == 0) {
            screen_mode_set_manual(SCREEN_MODE_FACE);
            printf("screen=face\n");
        } else if (strcmp(mode, "answer") == 0) {
            screen_mode_set_manual(SCREEN_MODE_ANSWER);
            printf("screen=answer\n");
        } else {
            printf("usage: screen [data|face|answer]\n");
        }
    } else if (strcmp(command, "show") == 0) {
        char value[CONFIG_LINE_SIZE];
        printf("wifi_ssid=%s\n", provisioning_get_string(
            "wifi_ssid", value, sizeof(value)) == ESP_OK ? value : "(unset)");
        printf("server_url=%s\n", provisioning_get_string(
            "server_url", value, sizeof(value)) == ESP_OK ? value : "(unset)");
        printf("device_id=%s\n", provisioning_get_string(
            "device_id", value, sizeof(value)) == ESP_OK ? value : "(unset)");
        printf("device_token=%s\n", provisioning_get_string(
            "device_token", value, sizeof(value)) == ESP_OK ? "(set)" : "(unset)");
        printf("home_id=%s\n", provisioning_get_string(
            "home_id", value, sizeof(value)) == ESP_OK ? value : "(unset)");
        printf("mqtt_uri=%s\n", provisioning_get_string(
            "mqtt_uri", value, sizeof(value)) == ESP_OK ? value : "(unset)");
        printf("mqtt_username=%s\n", provisioning_get_string(
            "mqtt_username", value, sizeof(value)) == ESP_OK ? value : "(unset)");
        if (provisioning_get_string(
                "mqtt_password", value, sizeof(value)) == ESP_OK) {
            printf("mqtt_password=(set)\n");
        } else {
            printf("mqtt_password=(unset)\n");
        }
    } else if (strcmp(command, "reboot") == 0) {
        printf("Rebooting...\n");
        vTaskDelay(pdMS_TO_TICKS(100));
        esp_restart();
    } else {
        printf("unknown command: %s\n", command);
        send_help();
    }
}

static void serial_task(void *argument)
{
    (void)argument;
    char line[CONFIG_LINE_SIZE];
    size_t length = 0;
    uint8_t byte;

    printf("\nXiaobei serial provisioning. Type help.\n");
    for (;;) {
        int read = uart_read_bytes(UART_NUM_0, &byte, 1, portMAX_DELAY);
        if (read != 1) {
            continue;
        }
        if (byte == '\r' || byte == '\n') {
            if (length > 0) {
                line[length] = '\0';
                handle_command(line);
                length = 0;
            }
        } else if (length + 1 < sizeof(line)) {
            line[length++] = (char)byte;
        } else {
            length = 0;
            printf("line too long\n");
        }
    }
}

esp_err_t provisioning_init(void)
{
    uart_config_t config = {
        .baud_rate = 115200,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    ESP_RETURN_ON_ERROR(
        uart_driver_install(UART_NUM_0, 2048, 0, 0, NULL, 0),
        TAG,
        "UART install"
    );
    ESP_RETURN_ON_ERROR(
        uart_param_config(UART_NUM_0, &config),
        TAG,
        "UART config"
    );
    BaseType_t created = xTaskCreate(serial_task, "provisioning", 4096, NULL, 4, NULL);
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

