#pragma once
#include "esp_http_server.h"
#include "esp_netif.h"
void campus_init(esp_netif_t *station,esp_netif_t *access_point,esp_netif_t *usb);
void campus_network_changed(void);
bool campus_busy(void);
esp_err_t campus_status(httpd_req_t *r);
esp_err_t campus_action(httpd_req_t *r,const char *action);
