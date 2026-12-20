#include "mqtt_telemetry.h"

#include <stdio.h>
#include <string.h>

#include "cJSON.h"
#include "cjs701.h"
#include "dht22.h"
#include "esp_crt_bundle.h"
#include "esp_check.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "light_sensor.h"
#include "living_light.h"
#include "mqtt_client.h"
#include "pir_sensor.h"
#include "provisioning.h"
#include "vacuum_servo.h"

#define REPORT_INTERVAL_MS 5000
#define PIR_POLL_MS 100

static const char *TAG = "mqtt_telemetry";
static esp_mqtt_client_handle_t s_client;
static volatile bool s_connected;
static char s_home_id[64];
static char s_device_id[80];
static char s_mqtt_uri[256];
static char s_mqtt_username[128];
static char s_mqtt_password[256];
static char s_client_id[112];
static char s_telemetry_topic[192];
static char s_availability_topic[192];
static char s_command_topic[192];
static char s_command_payload[512];
static size_t s_command_expected;
static uint32_t s_sequence;
static portMUX_TYPE s_appliance_lock = portMUX_INITIALIZER_UNLOCKED;
static mqtt_appliance_states_t s_appliance_states;

static bool parse_bool_field(
    const cJSON *object,
    const char *key,
    bool *value
)
{
    const cJSON *item = cJSON_GetObjectItemCaseSensitive(object, key);
    if (!cJSON_IsBool(item) || value == NULL) {
        return false;
    }
    *value = cJSON_IsTrue(item);
    return true;
}

static void update_appliance_states(const cJSON *appliances)
{
    mqtt_appliance_states_t parsed = {0};
    bool complete =
        parse_bool_field(appliances, "living_light", &parsed.living_light) &&
        parse_bool_field(appliances, "living_ac", &parsed.living_ac) &&
        parse_bool_field(appliances, "master_light", &parsed.master_light) &&
        parse_bool_field(appliances, "master_ac", &parsed.master_ac) &&
        parse_bool_field(appliances, "second_light", &parsed.second_light) &&
        parse_bool_field(appliances, "robot_vacuum", &parsed.robot_vacuum) &&
        parse_bool_field(appliances, "air_purifier", &parsed.air_purifier);
    if (!complete) {
        ESP_LOGW(TAG, "ignored incomplete appliance snapshot");
        return;
    }
    parsed.valid = true;
    taskENTER_CRITICAL(&s_appliance_lock);
    s_appliance_states = parsed;
    taskEXIT_CRITICAL(&s_appliance_lock);
    ESP_LOGI(TAG, "appliance snapshot updated");
}

static void update_presence_settings(const cJSON *presence)
{
    if (!cJSON_IsObject(presence)) {
        return;
    }
    const cJSON *delay = cJSON_GetObjectItemCaseSensitive(presence, "off_delay_seconds");
    if (!cJSON_IsNumber(delay)) {
        return;
    }
    const int seconds = delay->valueint;
    if (
        seconds < 5 ||
        seconds > 3600 ||
        delay->valuedouble != (double)seconds
    ) {
        ESP_LOGW(TAG, "ignored invalid presence off delay");
        return;
    }
    pir_sensor_set_off_delay_ms((uint32_t)seconds * 1000U);
    ESP_LOGI(TAG, "presence off delay=%d", seconds);
}

static void handle_command_payload(const char *payload, size_t length)
{
    cJSON *root = cJSON_ParseWithLength(payload, length);
    if (root == NULL) {
        ESP_LOGW(TAG, "command payload is not valid JSON");
        return;
    }
    const cJSON *schema = cJSON_GetObjectItemCaseSensitive(root, "schema");
    if (!cJSON_IsNumber(schema)) {
        cJSON_Delete(root);
        ESP_LOGW(TAG, "ignored command without schema");
        return;
    }
    if (schema->valueint == 1) {
        const cJSON *appliance = cJSON_GetObjectItemCaseSensitive(root, "appliance_id");
        const cJSON *on = cJSON_GetObjectItemCaseSensitive(root, "on");
        if (!cJSON_IsString(appliance) || appliance->valuestring == NULL ||
            strcmp(appliance->valuestring, "living_light") != 0 ||
            !cJSON_IsBool(on)) {
            cJSON_Delete(root);
            ESP_LOGW(TAG, "ignored legacy command");
            return;
        }
        bool enabled = cJSON_IsTrue(on);
        esp_err_t result = living_light_set(enabled);
        cJSON_Delete(root);
        if (result == ESP_OK) {
            ESP_LOGI(TAG, "living_light on=%d", enabled ? 1 : 0);
        } else {
            ESP_LOGW(TAG, "living_light update failed: %s", esp_err_to_name(result));
        }
        return;
    }
    if (schema->valueint != 2) {
        cJSON_Delete(root);
        ESP_LOGW(TAG, "ignored unsupported command schema");
        return;
    }
    const cJSON *outputs = cJSON_GetObjectItemCaseSensitive(root, "outputs");
    if (!cJSON_IsObject(outputs)) {
        cJSON_Delete(root);
        ESP_LOGW(TAG, "ignored command without outputs");
        return;
    }
    const cJSON *appliances = cJSON_GetObjectItemCaseSensitive(root, "appliances");
    if (cJSON_IsObject(appliances)) {
        update_appliance_states(appliances);
    }
    const cJSON *presence = cJSON_GetObjectItemCaseSensitive(root, "presence");
    update_presence_settings(presence);
    const cJSON *light = cJSON_GetObjectItemCaseSensitive(outputs, "living_light");
    const cJSON *servo = cJSON_GetObjectItemCaseSensitive(outputs, "vacuum_servo");
    if (!cJSON_IsBool(servo)) {
        servo = cJSON_GetObjectItemCaseSensitive(outputs, "vacuum_motor");
    }
    if (!cJSON_IsBool(light) && !cJSON_IsBool(servo)) {
        cJSON_Delete(root);
        ESP_LOGW(TAG, "ignored command without output states");
        return;
    }
    esp_err_t light_result = ESP_OK;
    esp_err_t servo_result = ESP_OK;
    if (cJSON_IsBool(light)) {
        light_result = living_light_set(cJSON_IsTrue(light));
    }
    if (cJSON_IsBool(servo)) {
        servo_result = vacuum_servo_set(cJSON_IsTrue(servo));
    }
    cJSON_Delete(root);
    if (light_result == ESP_OK && servo_result == ESP_OK) {
        ESP_LOGI(
            TAG,
            "outputs living_light=%d vacuum_servo=%d",
            living_light_get() ? 1 : 0,
            vacuum_servo_get() ? 1 : 0
        );
    } else {
        ESP_LOGW(
            TAG,
            "output update failed light=%s servo=%s",
            esp_err_to_name(light_result),
            esp_err_to_name(servo_result)
        );
    }
}

static void handle_command_event(esp_mqtt_event_handle_t event)
{
    if (event->topic == NULL || event->topic_len <= 0 ||
        event->data == NULL || event->data_len <= 0) {
        return;
    }
    if ((size_t)event->topic_len != strlen(s_command_topic) ||
        strncmp(event->topic, s_command_topic, event->topic_len) != 0) {
        return;
    }
    size_t total = event->total_data_len > 0
        ? (size_t)event->total_data_len
        : (size_t)event->data_len;
    size_t offset = event->current_data_offset > 0
        ? (size_t)event->current_data_offset
        : 0;
    if (total == 0 || total >= sizeof(s_command_payload) ||
        offset + (size_t)event->data_len > total) {
        ESP_LOGW(TAG, "command payload too large or invalid");
        s_command_expected = 0;
        return;
    }
    if (offset == 0) {
        s_command_expected = total;
    }
    if (s_command_expected != total) {
        s_command_expected = 0;
        return;
    }
    memcpy(s_command_payload + offset, event->data, event->data_len);
    if (offset + (size_t)event->data_len < total) {
        return;
    }
    s_command_payload[total] = '\0';
    s_command_expected = 0;
    handle_command_payload(s_command_payload, total);
}

static void mqtt_event_handler(
    void *handler_args,
    esp_event_base_t base,
    int32_t event_id,
    void *event_data
)
{
    (void)handler_args;
    (void)base;
    (void)event_data;
    if (event_id == MQTT_EVENT_CONNECTED) {
        s_connected = true;
        ESP_LOGI(TAG, "connected");
        int message_id = esp_mqtt_client_subscribe(s_client, s_command_topic, 1);
        if (message_id < 0) {
            ESP_LOGW(TAG, "command subscription failed");
        }
    } else if (event_id == MQTT_EVENT_DISCONNECTED) {
        s_connected = false;
        ESP_LOGW(TAG, "disconnected");
    } else if (event_id == MQTT_EVENT_ERROR) {
        ESP_LOGW(TAG, "transport error");
    } else if (event_id == MQTT_EVENT_DATA) {
        handle_command_event((esp_mqtt_event_handle_t)event_data);
    }
}

static void add_error(cJSON *sensor, esp_err_t result)
{
    cJSON_AddBoolToObject(sensor, "valid", result == ESP_OK);
    if (result != ESP_OK) {
        cJSON_AddStringToObject(sensor, "error", esp_err_to_name(result));
    } else {
        cJSON_AddNullToObject(sensor, "error");
    }
}

static char *build_payload(const char *reason)
{
    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "schema", 1);
    cJSON_AddStringToObject(root, "home_id", s_home_id);
    cJSON_AddStringToObject(root, "device_id", s_device_id);
    cJSON_AddNumberToObject(root, "seq", ++s_sequence);
    cJSON_AddNumberToObject(
        root,
        "uptime_ms",
        (double)(esp_timer_get_time() / 1000)
    );
    cJSON_AddStringToObject(root, "reason", reason);
    cJSON *sensors = cJSON_AddObjectToObject(root, "sensors");

    dht22_reading_t dht;
    esp_err_t dht_result = dht22_get_latest(&dht);
    cJSON *dht_json = cJSON_AddObjectToObject(sensors, "dht22");
    add_error(dht_json, dht_result);
    if (dht_result == ESP_OK) {
        cJSON_AddNumberToObject(dht_json, "temperature_c", dht.temperature_c);
        cJSON_AddNumberToObject(dht_json, "humidity_pct", dht.humidity_pct);
        cJSON_AddNumberToObject(dht_json, "age_ms", dht.age_ms);
    } else {
        cJSON_AddNullToObject(dht_json, "temperature_c");
        cJSON_AddNullToObject(dht_json, "humidity_pct");
        cJSON_AddNumberToObject(dht_json, "age_ms", 0);
    }

    cjs701_reading_t air;
    esp_err_t air_result = cjs701_get_latest(&air);
    cJSON *air_json = cJSON_AddObjectToObject(sensors, "cjs701");
    add_error(air_json, air_result);
    if (air_result == ESP_OK) {
        cJSON_AddNumberToObject(air_json, "hcho_mg_m3", air.hcho_mg_m3);
        cJSON_AddNumberToObject(air_json, "tvoc_mg_m3", air.tvoc_mg_m3);
        cJSON_AddNumberToObject(air_json, "eco2_ppm", air.eco2_ppm);
        cJSON_AddNumberToObject(air_json, "temperature_c", air.temp_c);
        cJSON_AddNumberToObject(air_json, "humidity_pct", air.humidity_pct);
        cJSON_AddNumberToObject(air_json, "aqi", air.aqi);
        cJSON_AddNumberToObject(air_json, "eco_ppm", air.eco_ppm);
        cJSON_AddNumberToObject(air_json, "age_ms", air.age_ms);
    } else {
        static const char *air_keys[] = {
            "hcho_mg_m3", "tvoc_mg_m3", "eco2_ppm", "temperature_c",
            "humidity_pct", "aqi", "eco_ppm"
        };
        for (size_t index = 0; index < sizeof(air_keys) / sizeof(air_keys[0]); ++index) {
            cJSON_AddNullToObject(air_json, air_keys[index]);
        }
        cJSON_AddNumberToObject(air_json, "age_ms", 0);
    }

    light_sensor_reading_t light;
    esp_err_t light_result = light_sensor_read(&light);
    cJSON *light_json = cJSON_AddObjectToObject(sensors, "light");
    add_error(light_json, light_result);
    if (light_result == ESP_OK) {
        cJSON_AddNumberToObject(light_json, "raw", light.raw);
        cJSON_AddNumberToObject(light_json, "millivolts", light.millivolts);
    } else {
        cJSON_AddNullToObject(light_json, "raw");
        cJSON_AddNullToObject(light_json, "millivolts");
    }

    pir_sensor_snapshot_t motion = {0};
    pir_sensor_get_snapshot(&motion);
    cJSON *motion_json = cJSON_AddObjectToObject(sensors, "motion");
    cJSON_AddBoolToObject(motion_json, "valid", true);
    cJSON_AddBoolToObject(motion_json, "raw_detected", motion.raw_detected);
    cJSON_AddBoolToObject(motion_json, "detected", motion.trigger_detected);
    cJSON_AddBoolToObject(motion_json, "occupied", motion.occupied);
    if (motion.last_motion_age_ms == UINT64_MAX) {
        cJSON_AddNullToObject(motion_json, "last_motion_age_ms");
    } else {
        cJSON_AddNumberToObject(
            motion_json,
            "last_motion_age_ms",
            (double)motion.last_motion_age_ms
        );
    }
    cJSON_AddNumberToObject(
        motion_json,
        "off_delay_ms",
        (double)motion.off_delay_ms
    );
    cJSON_AddNullToObject(motion_json, "error");

    char *serialized = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    return serialized;
}

static void publish_telemetry(const char *reason)
{
    if (!s_connected || s_client == NULL) {
        return;
    }
    char *payload = build_payload(reason);
    if (payload == NULL) {
        ESP_LOGE(TAG, "payload allocation failed");
        return;
    }
    int message_id = esp_mqtt_client_publish(
        s_client,
        s_telemetry_topic,
        payload,
        0,
        1,
        1
    );
    if (message_id < 0) {
        ESP_LOGW(TAG, "publish failed reason=%s", reason);
    }
    cJSON_free(payload);
}

static void telemetry_task(void *argument)
{
    (void)argument;
    bool previous_trigger = false;
    bool previous_occupied = false;
    bool announced_connection = false;
    int64_t last_report_us = 0;

    for (;;) {
        if (s_connected && !announced_connection) {
            esp_mqtt_client_publish(
                s_client,
                s_availability_topic,
                "online",
                0,
                1,
                1
            );
            publish_telemetry("boot");
            last_report_us = esp_timer_get_time();
            announced_connection = true;
        } else if (!s_connected) {
            announced_connection = false;
        }

        pir_sensor_update();
        pir_sensor_snapshot_t motion = {0};
        pir_sensor_get_snapshot(&motion);
        if (
            motion.trigger_detected != previous_trigger ||
            motion.occupied != previous_occupied
        ) {
            previous_trigger = motion.trigger_detected;
            previous_occupied = motion.occupied;
            publish_telemetry("motion_change");
            last_report_us = esp_timer_get_time();
        }

        int64_t now_us = esp_timer_get_time();
        if (now_us - last_report_us >= REPORT_INTERVAL_MS * 1000) {
            publish_telemetry("periodic");
            last_report_us = now_us;
        }
        vTaskDelay(pdMS_TO_TICKS(PIR_POLL_MS));
    }
}

esp_err_t mqtt_telemetry_start(void)
{
    ESP_RETURN_ON_ERROR(
        provisioning_get_string("home_id", s_home_id, sizeof(s_home_id)),
        TAG,
        "home_id"
    );
    ESP_RETURN_ON_ERROR(
        provisioning_get_string("device_id", s_device_id, sizeof(s_device_id)),
        TAG,
        "device_id"
    );
    ESP_RETURN_ON_ERROR(
        provisioning_get_string("mqtt_uri", s_mqtt_uri, sizeof(s_mqtt_uri)),
        TAG,
        "mqtt_uri"
    );
    ESP_RETURN_ON_ERROR(
        provisioning_get_string(
            "mqtt_username",
            s_mqtt_username,
            sizeof(s_mqtt_username)
        ),
        TAG,
        "mqtt_username"
    );
    ESP_RETURN_ON_ERROR(
        provisioning_get_string(
            "mqtt_password",
            s_mqtt_password,
            sizeof(s_mqtt_password)
        ),
        TAG,
        "mqtt_password"
    );

    snprintf(
        s_telemetry_topic,
        sizeof(s_telemetry_topic),
        "xiaobei/v1/homes/%s/devices/%s/telemetry",
        s_home_id,
        s_device_id
    );
    snprintf(
        s_availability_topic,
        sizeof(s_availability_topic),
        "xiaobei/v1/homes/%s/devices/%s/availability",
        s_home_id,
        s_device_id
    );
    snprintf(
        s_command_topic,
        sizeof(s_command_topic),
        "xiaobei/v1/homes/%s/devices/%s/commands",
        s_home_id,
        s_device_id
    );
    snprintf(s_client_id, sizeof(s_client_id), "%s-telemetry", s_device_id);

    esp_mqtt_client_config_t config = {
        .broker.address.uri = s_mqtt_uri,
        .credentials.client_id = s_client_id,
        .credentials.username = s_mqtt_username,
        .credentials.authentication.password = s_mqtt_password,
        .session.keepalive = 30,
        .session.last_will = {
            .topic = s_availability_topic,
            .msg = "offline",
            .msg_len = 7,
            .qos = 1,
            .retain = true,
        },
        .network.reconnect_timeout_ms = 5000,
        .network.timeout_ms = 10000,
        .broker.verification.crt_bundle_attach = esp_crt_bundle_attach,
    };
    s_client = esp_mqtt_client_init(&config);
    if (s_client == NULL) {
        return ESP_ERR_NO_MEM;
    }
    ESP_RETURN_ON_ERROR(
        esp_mqtt_client_register_event(
            s_client,
            ESP_EVENT_ANY_ID,
            mqtt_event_handler,
            NULL
        ),
        TAG,
        "register event"
    );
    ESP_RETURN_ON_ERROR(esp_mqtt_client_start(s_client), TAG, "client start");
    BaseType_t created = xTaskCreate(
        telemetry_task,
        "mqtt_telemetry",
        6144,
        NULL,
        4,
        NULL
    );
    return created == pdPASS ? ESP_OK : ESP_ERR_NO_MEM;
}

bool mqtt_telemetry_is_connected(void)
{
    return s_connected;
}

bool mqtt_telemetry_get_appliance_states(mqtt_appliance_states_t *states)
{
    if (states == NULL) {
        return false;
    }
    taskENTER_CRITICAL(&s_appliance_lock);
    *states = s_appliance_states;
    taskEXIT_CRITICAL(&s_appliance_lock);
    return states->valid;
}
