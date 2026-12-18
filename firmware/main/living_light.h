#pragma once

#include <stdbool.h>

#include "esp_err.h"

esp_err_t living_light_init(void);
esp_err_t living_light_set(bool on);
bool living_light_get(void);
