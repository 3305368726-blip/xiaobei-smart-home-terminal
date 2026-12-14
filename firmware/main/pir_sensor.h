#pragma once

#include <stdbool.h>

#include "esp_err.h"

esp_err_t pir_sensor_init(void);
bool pir_sensor_motion_detected(void);
