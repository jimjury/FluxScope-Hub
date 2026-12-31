#pragma once
#include "esp_err.h"
#include "esp_http_server.h"
#include "cJSON.h"
void flux_ota_init(void);
void flux_ota_set_mirror(const char *origin);
void flux_ota_set_mirror_ca(const char *ca);
bool flux_ota_busy(void);
esp_err_t flux_ota_confirm_pending(void);
void flux_ota_add_diagnostics(cJSON *json);
esp_err_t flux_ota_check_handler(httpd_req_t *req);
esp_err_t flux_ota_start_handler(httpd_req_t *req);
esp_err_t flux_ota_status_handler(httpd_req_t *req);

esp_err_t flux_ota_cancel_handler(httpd_req_t *req);
