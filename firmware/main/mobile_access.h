#pragma once
#include <stdbool.h>
#include "esp_http_server.h"
#include "esp_netif.h"
#include "nvs.h"
void mobile_init(nvs_handle_t settings, esp_netif_t *station, const char *id);
bool mobile_authorized(httpd_req_t *r);
void mobile_routes(httpd_handle_t server);
bool mobile_public(const char *uri);
esp_err_t mobile_reset_password(httpd_req_t *r);

esp_netif_t *mobile_ap_netif(void);

/* Only after USB/session authorization by the calling route. */
esp_err_t mobile_share_info(httpd_req_t *request, bool wifi_online);
