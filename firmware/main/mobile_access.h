#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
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

#define MOBILE_SESSION_LIMIT 8
typedef struct {char id[17],client[24];uint32_t ip;bool via_ap,mac_known;uint8_t mac[6];int64_t created_us,last_us,expires_us;} mobile_session_info_t;
size_t mobile_session_snapshot(mobile_session_info_t *out,size_t capacity);
bool mobile_session_revoke(const char *id);
size_t mobile_session_revoke_mac(const uint8_t mac[6]);
