#pragma once
#include <stdbool.h>
#include "esp_http_server.h"
bool flux_recording_busy(void);
esp_err_t flux_recording_status(httpd_req_t *r);
esp_err_t flux_recording_control(httpd_req_t *r);
