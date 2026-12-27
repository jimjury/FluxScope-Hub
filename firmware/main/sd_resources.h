#pragma once
#include <stdbool.h>
#include "esp_http_server.h"
void flux_sd_init(void);
bool flux_sd_busy(void);
esp_err_t flux_sd_status(httpd_req_t *r);
esp_err_t flux_sd_catalog(httpd_req_t *r);
esp_err_t flux_sd_blob(httpd_req_t *r);
esp_err_t flux_sd_remount(httpd_req_t *r);
esp_err_t flux_sd_eject(httpd_req_t *r);
esp_err_t flux_sd_save(httpd_req_t *r);

esp_err_t flux_sd_receipt(httpd_req_t *r);
