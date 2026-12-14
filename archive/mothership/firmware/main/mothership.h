/* Archived mothership interface. */
#pragma once

#include <stdbool.h>

#include "door_control.h"
#include "esp_err.h"
#include "mothership_protocol.h"

esp_err_t mothership_init(void);
esp_err_t mothership_start_radio(void);
void mothership_on_ws_connected(void);
void mothership_on_ws_disconnected(void);
bool mothership_handle_server_text(const char *text);
void mothership_simulate_doors(bool open);
void mothership_publish_status(void);
