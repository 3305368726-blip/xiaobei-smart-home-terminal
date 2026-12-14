/* Archived mothership protocol. */
#pragma once

#include <stdint.h>

#define MOTHERSHIP_MAGIC 0x5053484DU
#define MOTHERSHIP_PROTOCOL_VERSION 1
#define MOTHERSHIP_DRONE_ID_LEN 16

typedef enum {
    MSG_BEACON = 1,
    MSG_TAKEOFF_REQUEST = 2,
    MSG_TAKEOFF_READY = 3,
    MSG_TAKEOFF_REJECTED = 4,
    MSG_TAKEOFF_STARTED = 5,
    MSG_DISARMED = 6,
    MSG_LANDED = 7,
    MSG_DOOR_STATE = 8,
    MSG_FAULT = 9,
    MSG_PING = 10,
    MSG_PONG = 11,
    MSG_TAKEOFF_CANCEL = 12,
} mothership_message_type_t;

typedef struct __attribute__((packed)) {
    uint32_t magic;
    uint8_t version;
    uint8_t type;
    uint16_t flags;
    uint32_t mission_id;
    uint32_t sequence;
    char drone_id[MOTHERSHIP_DRONE_ID_LEN];
    uint8_t left_door;
    uint8_t right_door;
    uint8_t drone_state;
    uint8_t reserved;
    uint32_t uptime_ms;
} mothership_frame_t;
