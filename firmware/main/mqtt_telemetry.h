#pragma once

#include <stdbool.h>

#include "esp_err.h"

esp_err_t mqtt_telemetry_start(void);
bool mqtt_telemetry_is_connected(void);
