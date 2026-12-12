#pragma once
#include <stdint.h>
struct pbuf;
int hub_ip4_canforward(struct pbuf *packet,uint32_t destination);
#define LWIP_HOOK_IP4_CANFORWARD(packet,destination) hub_ip4_canforward(packet,destination)

struct netif;
int hub_ip4_input(struct pbuf *packet,struct netif *input);
#define LWIP_HOOK_IP4_INPUT(packet,input) hub_ip4_input(packet,input)
