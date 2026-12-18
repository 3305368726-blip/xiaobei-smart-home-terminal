#pragma once

#include <stdbool.h>

#include "esp_err.h"

esp_err_t vacuum_servo_init(void);
esp_err_t vacuum_servo_set(bool enabled);
bool vacuum_servo_get(void);
