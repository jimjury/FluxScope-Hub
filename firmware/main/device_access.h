#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include "esp_err.h"
#include "esp_netif.h"
#include "nvs.h"
#define DEVICE_CLIENT_LIMIT 10
#define DEVICE_BLOCK_LIMIT 16
typedef struct {uint8_t mac[6];uint32_t ip,connection_id;int64_t observed_us;bool blocked;} device_client_t;
typedef struct {uint8_t mac[6];char label[49];} device_block_t;
esp_err_t device_access_init(nvs_handle_t store,esp_netif_t *ap);
esp_err_t device_access_clients(device_client_t *out,size_t capacity,size_t *count);
size_t device_access_blocks(device_block_t *out,size_t capacity,bool *healthy);
bool device_access_peer_mac(uint32_t ip,uint8_t mac[6]);
bool device_access_allowed(uint32_t ip);
esp_err_t device_access_disconnect(const uint8_t mac[6],uint32_t connection_id);
esp_err_t device_access_block(const uint8_t mac[6],uint32_t connection_id,const char *label);
esp_err_t device_access_unblock(const uint8_t mac[6]);
esp_err_t device_access_reset(void);
bool device_access_parse_mac(const char *text,uint8_t mac[6]);

void device_access_enforce(void);
