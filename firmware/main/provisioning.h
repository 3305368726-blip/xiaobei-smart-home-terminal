#pragma once

#include <stdbool.h>
#include <stddef.h>

#include "esp_err.h"

esp_err_t provisioning_init(void);
bool provisioning_is_ready(void);
esp_err_t provisioning_get_string(const char *key, char *output, size_t output_size);

