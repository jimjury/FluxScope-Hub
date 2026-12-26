#pragma once
#include <stdbool.h>
#include "esp_http_server.h"
bool flux_live_busy(void);
esp_err_t flux_live_control(httpd_req_t *r);
esp_err_t flux_live_samples(httpd_req_t *r);
