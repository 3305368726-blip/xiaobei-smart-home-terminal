/* Archived door-control interface. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "esp_err.h"

typedef enum {
    DOOR_STATE_UNKNOWN,
    DOOR_STATE_CLOSED,
    DOOR_STATE_OPENING,
    DOOR_STATE_OPEN,
    DOOR_STATE_CLOSING,
    DOOR_STATE_FAULT,
} door_state_t;

typedef enum {
    DOOR_ACTION_OPEN,
    DOOR_ACTION_CLOSE,
} door_action_t;

typedef enum {
    DOOR_EVENT_STARTED,
    DOOR_EVENT_COMPLETED,
    DOOR_EVENT_FAILED,
} door_event_type_t;

typedef struct {
    door_state_t left;
    door_state_t right;
    bool emergency;
} door_snapshot_t;

typedef struct {
    door_event_type_t type;
    door_action_t action;
    char operation_id[48];
    char reason[80];
} door_event_t;

typedef void (*door_event_callback_t)(const door_event_t *event, void *user_ctx);

esp_err_t door_control_init(door_event_callback_t callback, void *user_ctx);
bool door_control_request(door_action_t action, const char *operation_id, char *reason, size_t reason_size);
door_snapshot_t door_control_snapshot(void);
const char *door_state_name(door_state_t state);
void door_control_simulate(bool open);
void door_control_reload_calibration(void);
