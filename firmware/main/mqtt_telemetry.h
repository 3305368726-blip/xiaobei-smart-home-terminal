#pragma once

#include <stdbool.h>

#include "esp_err.h"

typedef struct {
    bool valid;
    bool living_light;
    bool living_ac;
    bool master_light;
    bool master_ac;
    bool second_light;
    bool robot_vacuum;
    bool air_purifier;
} mqtt_appliance_states_t;

esp_err_t mqtt_telemetry_start(void);
bool mqtt_telemetry_is_connected(void);
bool mqtt_telemetry_get_appliance_states(mqtt_appliance_states_t *states);
