/* Archived mothership implementation. */
#include "mothership.h"

#include <stdio.h>
#include <string.h>

#include "cJSON.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "espnow_link.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "ws_client.h"

#define MOTHERSHIP_TASK_STACK 6144
#define LANDED_CLOSE_DELAY_US (5LL * 1000 * 1000)
#define ESPNOW_TIMEOUT_US (3LL * 1000 * 1000)
#define BEACON_PERIOD_US (100LL * 1000)

static const char *TAG = "mothership";

typedef enum {
    MOTHERSHIP_IDLE,
    MOTHERSHIP_OPENING,
    MOTHERSHIP_READY,
    MOTHERSHIP_ARMED,
    MOTHERSHIP_LANDING,
    MOTHERSHIP_CLOSING,
    MOTHERSHIP_FAULT,
} mission_state_t;

typedef enum {
    EVENT_FRAME,
    EVENT_DOOR,
    EVENT_WS_CONNECTED,
    EVENT_WS_DISCONNECTED,
    EVENT_WS_COMMAND,
    EVENT_CLOSE_AFTER_LANDING,
} event_kind_t;

typedef struct {
    event_kind_t kind;
    uint8_t source_mac[6];
    mothership_frame_t frame;
    door_event_t door;
    char action[12];
    char command_id[48];
} event_t;

static QueueHandle_t s_events;
static esp_timer_handle_t s_beacon_timer;
static esp_timer_handle_t s_close_timer;
static mission_state_t s_mission = MOTHERSHIP_IDLE;
static uint32_t s_mission_id;
static uint32_t s_sequence;
static int64_t s_last_frame_us;
static bool s_espnow_online;
static bool s_ws_connected;
static char s_drone_id[MOTHERSHIP_DRONE_ID_LEN + 1];
static char s_drone_state[24] = "unknown";
static char s_fault[80];
static char s_manual_command_id[48];
static bool s_manual_request_active;

static const char *mission_name(void)
{
    switch (s_mission) {
    case MOTHERSHIP_OPENING:
        return "takeoff_request";
    case MOTHERSHIP_READY:
        return "ready";
    case MOTHERSHIP_ARMED:
        return "armed";
    case MOTHERSHIP_LANDING:
        return "landing";
    case MOTHERSHIP_CLOSING:
        return "closing";
    case MOTHERSHIP_FAULT:
        return "fault";
    default:
        return "idle";
    }
}

static bool mission_active(void)
{
    return s_mission != MOTHERSHIP_IDLE && s_mission != MOTHERSHIP_FAULT;
}

static bool enqueue(const event_t *event)
{
    return s_events != NULL && xQueueSend(s_events, event, 0) == pdTRUE;
}

void mothership_publish_status(void)
{
    if (!s_ws_connected || !ws_client_is_connected()) {
        return;
    }
    door_snapshot_t doors = door_control_snapshot();
    cJSON *root = cJSON_CreateObject();
    if (root == NULL) {
        return;
    }
    cJSON_AddStringToObject(root, "type", "mothership_state");
    cJSON_AddStringToObject(root, "left", door_state_name(doors.left));
    cJSON_AddStringToObject(root, "right", door_state_name(doors.right));
    cJSON_AddBoolToObject(root, "emergency", doors.emergency);
    if (s_fault[0] != '\0') {
        cJSON_AddStringToObject(root, "fault", s_fault);
    } else {
        cJSON_AddNullToObject(root, "fault");
    }
    cJSON_AddBoolToObject(root, "espnow_online", s_espnow_online);
    cJSON_AddStringToObject(root, "mission", mission_name());
    cJSON_AddStringToObject(root, "drone_state", s_drone_state);
    if (s_drone_id[0] != '\0') {
        cJSON_AddStringToObject(root, "drone_id", s_drone_id);
    }
    char *json = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    if (json == NULL) {
        return;
    }
    ws_client_send_text(json);
    cJSON_free(json);
}

static void send_ack(const char *command_id, bool accepted, const char *reason)
{
    if (!s_ws_connected || command_id == NULL || command_id[0] == '\0') {
        return;
    }
    cJSON *root = cJSON_CreateObject();
    if (root == NULL) {
        return;
    }
    cJSON_AddStringToObject(root, "type", "mothership_ack");
    cJSON_AddStringToObject(root, "command_id", command_id);
    cJSON_AddBoolToObject(root, "accepted", accepted);
    if (reason != NULL && reason[0] != '\0') {
        cJSON_AddStringToObject(root, "reason", reason);
    } else {
        cJSON_AddNullToObject(root, "reason");
    }
    char *json = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    if (json != NULL) {
        ws_client_send_text(json);
        cJSON_free(json);
    }
}

static mothership_frame_t make_frame(mothership_message_type_t type)
{
    door_snapshot_t doors = door_control_snapshot();
    mothership_frame_t frame = {
        .magic = MOTHERSHIP_MAGIC,
        .version = MOTHERSHIP_PROTOCOL_VERSION,
        .type = (uint8_t)type,
        .mission_id = s_mission_id,
        .sequence = __atomic_add_fetch(&s_sequence, 1, __ATOMIC_RELAXED),
        .left_door = (uint8_t)doors.left,
        .right_door = (uint8_t)doors.right,
        .drone_state = s_espnow_online ? 1 : 0,
        .uptime_ms = (uint32_t)(esp_timer_get_time() / 1000),
    };
    memcpy(frame.drone_id, s_drone_id, sizeof(frame.drone_id));
    return frame;
}

static void send_to_drone(mothership_message_type_t type)
{
    mothership_frame_t frame = make_frame(type);
    esp_err_t result = espnow_link_send(&frame);
    if (result != ESP_OK) {
        ESP_LOGW(TAG, "send type=%u failed: %s", type, esp_err_to_name(result));
    }
}

static void reject_takeoff(const char *reason)
{
    if (s_mission == MOTHERSHIP_OPENING) {
        s_mission = MOTHERSHIP_FAULT;
    }
    snprintf(s_fault, sizeof(s_fault), "%s", reason);
    send_to_drone(MSG_TAKEOFF_REJECTED);
    mothership_publish_status();
}

static bool request_doors(door_action_t action, const char *operation_id)
{
    char reason[80];
    bool accepted = door_control_request(action, operation_id, reason, sizeof(reason));
    if (!accepted) {
        snprintf(s_fault, sizeof(s_fault), "%s", reason);
    }
    return accepted;
}

static void start_manual_command(const char *command_id, const char *action)
{
    if (mission_active()) {
        send_ack(command_id, false, "takeoff/landing mission is active");
        return;
    }
    door_action_t door_action;
    if (strcmp(action, "open") == 0) {
        door_action = DOOR_ACTION_OPEN;
    } else if (strcmp(action, "close") == 0) {
        door_action = DOOR_ACTION_CLOSE;
    } else {
        send_ack(command_id, false, "action must be open or close");
        return;
    }
    snprintf(s_manual_command_id, sizeof(s_manual_command_id), "%s", command_id);
    s_manual_request_active = true;
    if (!request_doors(door_action, command_id)) {
        s_manual_request_active = false;
        send_ack(command_id, false, s_fault);
        mothership_publish_status();
        return;
    }
    send_ack(command_id, true, NULL);
    mothership_publish_status();
}

static void handle_frame(const uint8_t source_mac[6], const mothership_frame_t *frame)
{
    uint8_t peer_mac[6];
    if (!espnow_link_has_peer() || espnow_link_get_peer_mac(peer_mac) != ESP_OK ||
        memcmp(peer_mac, source_mac, 6) != 0 ||
        frame->magic != MOTHERSHIP_MAGIC ||
        frame->version != MOTHERSHIP_PROTOCOL_VERSION) {
        return;
    }
    s_last_frame_us = esp_timer_get_time();
    s_espnow_online = true;
    snprintf(s_drone_id, sizeof(s_drone_id), "%.*s", MOTHERSHIP_DRONE_ID_LEN, frame->drone_id);

    switch ((mothership_message_type_t)frame->type) {
    case MSG_TAKEOFF_REQUEST:
        if (frame->mission_id == 0 || mission_active()) {
            snprintf(s_fault, sizeof(s_fault), "mothership is busy");
            send_to_drone(MSG_TAKEOFF_REJECTED);
            break;
        }
        s_mission_id = frame->mission_id;
        s_fault[0] = '\0';
        door_snapshot_t doors = door_control_snapshot();
        if (doors.left == DOOR_STATE_OPEN && doors.right == DOOR_STATE_OPEN) {
            s_mission = MOTHERSHIP_READY;
            send_to_drone(MSG_TAKEOFF_READY);
        } else {
            s_mission = MOTHERSHIP_OPENING;
            if (!request_doors(DOOR_ACTION_OPEN, "takeoff-open")) {
                reject_takeoff(s_fault);
            }
        }
        break;
    case MSG_TAKEOFF_STARTED:
        if (s_mission == MOTHERSHIP_READY && frame->mission_id == s_mission_id) {
            s_mission = MOTHERSHIP_ARMED;
            snprintf(s_drone_state, sizeof(s_drone_state), "armed");
        }
        break;
    case MSG_DISARMED:
        if (frame->mission_id == s_mission_id) {
            s_mission = MOTHERSHIP_LANDING;
            snprintf(s_drone_state, sizeof(s_drone_state), "disarmed");
        }
        break;
    case MSG_LANDED:
        if (frame->mission_id == s_mission_id &&
            (s_mission == MOTHERSHIP_ARMED || s_mission == MOTHERSHIP_LANDING)) {
            s_mission = MOTHERSHIP_LANDING;
            snprintf(s_drone_state, sizeof(s_drone_state), "landed_confirmed");
            event_t event = {.kind = EVENT_CLOSE_AFTER_LANDING};
            enqueue(&event);
        }
        break;
    case MSG_TAKEOFF_CANCEL:
        if (frame->mission_id == s_mission_id &&
            (s_mission == MOTHERSHIP_OPENING || s_mission == MOTHERSHIP_READY)) {
            s_mission = MOTHERSHIP_IDLE;
            s_mission_id = 0;
            snprintf(s_drone_state, sizeof(s_drone_state), "takeoff_cancelled");
        }
        break;
    case MSG_PING:
        send_to_drone(MSG_PONG);
        break;
    default:
        break;
    }
    mothership_publish_status();
}

static void close_after_landing(void)
{
    if (s_mission != MOTHERSHIP_LANDING) {
        return;
    }
    s_mission = MOTHERSHIP_CLOSING;
    if (!request_doors(DOOR_ACTION_CLOSE, "landed-close")) {
        s_mission = MOTHERSHIP_FAULT;
        snprintf(s_fault, sizeof(s_fault), "automatic close failed");
    }
    mothership_publish_status();
}

static void door_event_callback(const door_event_t *event, void *user_ctx)
{
    (void)user_ctx;
    event_t queued = {
        .kind = EVENT_DOOR,
        .door = *event,
    };
    if (!enqueue(&queued)) {
        ESP_LOGW(TAG, "mothership event queue full");
    }
}

static void espnow_frame_callback(
    const uint8_t source_mac[6],
    const mothership_frame_t *frame,
    void *user_ctx
)
{
    (void)user_ctx;
    event_t event = {
        .kind = EVENT_FRAME,
        .frame = *frame,
    };
    memcpy(event.source_mac, source_mac, sizeof(event.source_mac));
    memcpy(event.frame.drone_id, frame->drone_id, sizeof(event.frame.drone_id));
    if (xQueueSend(s_events, &event, 0) != pdTRUE) {
        return;
    }
}

static void handle_door_event(const door_event_t *event)
{
    bool mission_open_complete = event->action == DOOR_ACTION_OPEN &&
                                 strcmp(event->operation_id, "takeoff-open") == 0;
    bool mission_close_complete = event->action == DOOR_ACTION_CLOSE &&
                                  strcmp(event->operation_id, "landed-close") == 0;

    if (event->type == DOOR_EVENT_FAILED) {
        snprintf(s_fault, sizeof(s_fault), "%s", event->reason);
        if (mission_open_complete) {
            reject_takeoff(event->reason);
        } else if (s_manual_request_active &&
                   strcmp(event->operation_id, s_manual_command_id) == 0) {
            send_ack(event->operation_id, false, event->reason);
            s_manual_request_active = false;
        } else if (mission_close_complete) {
            s_mission = MOTHERSHIP_FAULT;
        }
    } else if (event->type == DOOR_EVENT_COMPLETED) {
        if (mission_open_complete && s_mission == MOTHERSHIP_OPENING) {
            s_mission = MOTHERSHIP_READY;
            s_fault[0] = '\0';
            send_to_drone(MSG_TAKEOFF_READY);
        } else if (mission_close_complete && s_mission == MOTHERSHIP_CLOSING) {
            s_mission = MOTHERSHIP_IDLE;
            s_mission_id = 0;
            s_drone_state[0] = '\0';
            snprintf(s_drone_state, sizeof(s_drone_state), "unknown");
        } else if (s_manual_request_active &&
                   strcmp(event->operation_id, s_manual_command_id) == 0) {
            s_manual_request_active = false;
        }
    }
    mothership_publish_status();
}

static void handle_ws_command(const char *action, const char *command_id)
{
    start_manual_command(command_id, action);
}

static void mothership_task(void *argument)
{
    (void)argument;
    event_t event;
    for (;;) {
        if (xQueueReceive(s_events, &event, pdMS_TO_TICKS(250)) != pdTRUE) {
            if (s_espnow_online && esp_timer_get_time() - s_last_frame_us > ESPNOW_TIMEOUT_US) {
                s_espnow_online = false;
                mothership_publish_status();
            }
            continue;
        }
        switch (event.kind) {
        case EVENT_FRAME:
            handle_frame(event.source_mac, &event.frame);
            break;
        case EVENT_DOOR:
            handle_door_event(&event.door);
            break;
        case EVENT_WS_CONNECTED:
            s_ws_connected = true;
            mothership_publish_status();
            break;
        case EVENT_WS_DISCONNECTED:
            s_ws_connected = false;
            break;
        case EVENT_WS_COMMAND:
            handle_ws_command(event.action, event.command_id);
            break;
        case EVENT_CLOSE_AFTER_LANDING:
            close_after_landing();
            break;
        }
    }
}

static void beacon_timer_callback(void *argument)
{
    (void)argument;
    mothership_frame_t frame = make_frame(MSG_BEACON);
    espnow_link_send_broadcast(&frame);
}

static void close_timer_callback(void *argument)
{
    (void)argument;
    event_t event = {.kind = EVENT_CLOSE_AFTER_LANDING};
    enqueue(&event);
}

esp_err_t mothership_init(void)
{
    ESP_RETURN_ON_ERROR(door_control_init(door_event_callback, NULL), TAG, "door control");
    s_events = xQueueCreate(12, sizeof(event_t));
    if (s_events == NULL) {
        return ESP_ERR_NO_MEM;
    }
    BaseType_t task_created = xTaskCreate(
        mothership_task,
        "mothership",
        MOTHERSHIP_TASK_STACK,
        NULL,
        6,
        NULL
    );
    if (task_created != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    const esp_timer_create_args_t close_args = {
        .callback = close_timer_callback,
        .name = "landed_close",
    };
    ESP_RETURN_ON_ERROR(esp_timer_create(&close_args, &s_close_timer), TAG, "close timer");
    return ESP_OK;
}

esp_err_t mothership_start_radio(void)
{
    ESP_RETURN_ON_ERROR(espnow_link_init(espnow_frame_callback, NULL), TAG, "ESP-NOW");
    const esp_timer_create_args_t beacon_args = {
        .callback = beacon_timer_callback,
        .name = "mship_beacon",
    };
    ESP_RETURN_ON_ERROR(esp_timer_create(&beacon_args, &s_beacon_timer), TAG, "beacon timer");
    return esp_timer_start_periodic(s_beacon_timer, BEACON_PERIOD_US);
}

void mothership_on_ws_connected(void)
{
    event_t event = {.kind = EVENT_WS_CONNECTED};
    enqueue(&event);
}

void mothership_on_ws_disconnected(void)
{
    event_t event = {.kind = EVENT_WS_DISCONNECTED};
    enqueue(&event);
}

bool mothership_handle_server_text(const char *text)
{
    if (text == NULL) {
        return false;
    }
    cJSON *root = cJSON_Parse(text);
    if (root == NULL) {
        return false;
    }
    const cJSON *type = cJSON_GetObjectItemCaseSensitive(root, "type");
    if (!cJSON_IsString(type) || strcmp(type->valuestring, "mothership_command") != 0) {
        cJSON_Delete(root);
        return false;
    }
    const cJSON *action = cJSON_GetObjectItemCaseSensitive(root, "action");
    const cJSON *command_id = cJSON_GetObjectItemCaseSensitive(root, "command_id");
    if (!cJSON_IsString(action) || !cJSON_IsString(command_id)) {
        cJSON_Delete(root);
        return false;
    }
    event_t event = {.kind = EVENT_WS_COMMAND};
    snprintf(event.action, sizeof(event.action), "%s", action->valuestring);
    snprintf(event.command_id, sizeof(event.command_id), "%s", command_id->valuestring);
    enqueue(&event);
    cJSON_Delete(root);
    return true;
}

void mothership_simulate_doors(bool open)
{
    door_control_simulate(open);
    mothership_publish_status();
}
