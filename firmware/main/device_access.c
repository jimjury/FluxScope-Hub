/* Own-SoftAP administration only. No router control, scanning or forwarding changes. */
#include "device_access.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <ctype.h>
static nvs_handle_t policy_store;
static esp_netif_t *policy_ap;
static device_block_t blocks[DEVICE_BLOCK_LIMIT];
static size_t block_count;
static bool policy_healthy;
static portMUX_TYPE policy_lock=portMUX_INITIALIZER_UNLOCKED;
typedef struct {uint8_t mac[6];uint32_t id;int64_t observed_us;bool active;} observation_t;
static observation_t observations[DEVICE_CLIENT_LIMIT];
static uint32_t next_id;
static bool same(const uint8_t a[6],const uint8_t b[6]){return !memcmp(a,b,6);}
static bool valid_mac(const uint8_t mac[6]){uint8_t sum=0;for(int i=0;i<6;i++)sum|=mac[i];return sum&&!(mac[0]&1);}
bool device_access_parse_mac(const char *s,uint8_t mac[6]){
 if(!s||strlen(s)!=17)return false;
 for(int i=0;i<6;i++){int offset=i*3;if(!isxdigit((unsigned char)s[offset])||!isxdigit((unsigned char)s[offset+1])||(i<5&&s[offset+2]!=':'))return false;char part[3]={s[offset],s[offset+1],0};mac[i]=(uint8_t)strtoul(part,NULL,16);}
 return valid_mac(mac);
}
static bool blocked_mac(const uint8_t mac[6]){
 bool blocked=false;portENTER_CRITICAL(&policy_lock);for(size_t i=0;i<block_count;i++)if(same(mac,blocks[i].mac)){blocked=true;break;}portEXIT_CRITICAL(&policy_lock);return blocked;
}
static observation_t observe(const uint8_t mac[6],bool fresh){
 observation_t result={0};portENTER_CRITICAL(&policy_lock);int slot=-1;
 for(int i=0;i<DEVICE_CLIENT_LIMIT;i++)if(same(mac,observations[i].mac)){slot=i;break;}
 if(slot<0)for(int i=0;i<DEVICE_CLIENT_LIMIT;i++)if(!observations[i].active){slot=i;break;}
 if(slot>=0){observation_t *entry=&observations[slot];if(fresh||!entry->active){memcpy(entry->mac,mac,6);entry->id=++next_id;if(!entry->id)entry->id=++next_id;entry->observed_us=esp_timer_get_time();}entry->active=true;result=*entry;}
 portEXIT_CRITICAL(&policy_lock);return result;
}
static esp_err_t deauth_current(const uint8_t mac[6],uint32_t expected_id,bool policy_guard){
 uint16_t aid=0,confirmed=0;esp_err_t result=esp_wifi_ap_get_sta_aid(mac,&aid);
 if(result!=ESP_OK||!aid)return result==ESP_OK?ESP_ERR_NOT_FOUND:result;
 if(esp_wifi_ap_get_sta_aid(mac,&confirmed)!=ESP_OK||confirmed!=aid)return ESP_ERR_NOT_FOUND;
 if(expected_id){bool matches=false;portENTER_CRITICAL(&policy_lock);for(int i=0;i<DEVICE_CLIENT_LIMIT;i++)if(observations[i].active&&same(mac,observations[i].mac)&&observations[i].id==expected_id)matches=true;portEXIT_CRITICAL(&policy_lock);if(!matches)return ESP_ERR_NOT_FOUND;}
 if(policy_guard){bool healthy;portENTER_CRITICAL(&policy_lock);healthy=policy_healthy;portEXIT_CRITICAL(&policy_lock);if(healthy&&!blocked_mac(mac))return ESP_ERR_NOT_FOUND;}
 return esp_wifi_deauth_sta(aid);
}
static void wifi_event(void *arg,esp_event_base_t base,int32_t id,void *data){
 (void)arg;(void)base;
 if(id==WIFI_EVENT_AP_STACONNECTED){wifi_event_ap_staconnected_t *event=data;observe(event->mac,true);bool healthy;portENTER_CRITICAL(&policy_lock);healthy=policy_healthy;portEXIT_CRITICAL(&policy_lock);if(!healthy||blocked_mac(event->mac))deauth_current(event->mac,0,true);}
 else if(id==WIFI_EVENT_AP_STADISCONNECTED){wifi_event_ap_stadisconnected_t *event=data;portENTER_CRITICAL(&policy_lock);for(int i=0;i<DEVICE_CLIENT_LIMIT;i++)if(same(event->mac,observations[i].mac))observations[i].active=false;portEXIT_CRITICAL(&policy_lock);}
}
#define POLICY_BYTES (8+DEVICE_BLOCK_LIMIT*55)
static void encode(uint8_t raw[POLICY_BYTES],const device_block_t *items,size_t count){
 memset(raw,0,POLICY_BYTES);memcpy(raw,"FSD1",4);raw[4]=(uint8_t)count;
 for(size_t i=0;i<count;i++){memcpy(raw+8+i*55,items[i].mac,6);memcpy(raw+14+i*55,items[i].label,strnlen(items[i].label,48));}
}
static bool decode(const uint8_t *raw,size_t size,device_block_t *out,size_t *count){
 if(size!=POLICY_BYTES||memcmp(raw,"FSD1",4)||raw[4]>DEVICE_BLOCK_LIMIT||raw[5]||raw[6]||raw[7])return false;
 *count=raw[4];memset(out,0,sizeof(device_block_t)*DEVICE_BLOCK_LIMIT);
 for(size_t i=0;i<*count;i++){memcpy(out[i].mac,raw+8+i*55,6);memcpy(out[i].label,raw+14+i*55,49);if(!valid_mac(out[i].mac)||!memchr(out[i].label,0,49))return false;for(size_t j=0;j<i;j++)if(same(out[i].mac,out[j].mac))return false;}
 return true;
}
/* Explicit admin writes only; commit before publishing the new in-memory policy. */
static esp_err_t save_policy(const device_block_t *items,size_t count){
 uint8_t raw[POLICY_BYTES],previous[POLICY_BYTES];device_block_t old[DEVICE_BLOCK_LIMIT];bool healthy;size_t old_count=device_access_blocks(old,DEVICE_BLOCK_LIMIT,&healthy);encode(raw,items,count);encode(previous,old,old_count);
 esp_err_t result=nvs_set_blob(policy_store,"dev_blocks_v1",raw,sizeof(raw));if(result==ESP_OK)result=nvs_commit(policy_store);
 if(result!=ESP_OK){esp_err_t rollback=nvs_set_blob(policy_store,"dev_blocks_v1",previous,sizeof(previous));if(rollback==ESP_OK)rollback=nvs_commit(policy_store);if(rollback!=ESP_OK||!healthy){portENTER_CRITICAL(&policy_lock);policy_healthy=false;portEXIT_CRITICAL(&policy_lock);}return result;}
 portENTER_CRITICAL(&policy_lock);memset(blocks,0,sizeof(blocks));if(count)memcpy(blocks,items,count*sizeof(*items));block_count=count;policy_healthy=true;portEXIT_CRITICAL(&policy_lock);return ESP_OK;
}
esp_err_t device_access_init(nvs_handle_t store,esp_netif_t *ap){
 policy_store=store;policy_ap=ap;memset(observations,0,sizeof(observations));esp_fill_random(&next_id,sizeof(next_id));memset(blocks,0,sizeof(blocks));block_count=0;policy_healthy=false;
 uint8_t raw[POLICY_BYTES];size_t size=sizeof(raw);esp_err_t result=nvs_get_blob(store,"dev_blocks_v1",raw,&size);
 if(result==ESP_ERR_NVS_NOT_FOUND)policy_healthy=true;
 else if(result==ESP_OK)policy_healthy=decode(raw,size,blocks,&block_count);
 if(!policy_healthy){memset(blocks,0,sizeof(blocks));block_count=0;}
 return esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,wifi_event,NULL);
}
size_t device_access_blocks(device_block_t *out,size_t capacity,bool *healthy){
 portENTER_CRITICAL(&policy_lock);size_t count=block_count<capacity?block_count:capacity;if(count&&out)memcpy(out,blocks,count*sizeof(*out));if(healthy)*healthy=policy_healthy;portEXIT_CRITICAL(&policy_lock);return count;
}
esp_err_t device_access_clients(device_client_t *out,size_t capacity,size_t *count){
 *count=0;wifi_sta_list_t list={0};esp_err_t result=esp_wifi_ap_get_sta_list(&list);if(result!=ESP_OK)return result;
 size_t n=list.num;if(n>DEVICE_CLIENT_LIMIT||n>capacity)return ESP_ERR_INVALID_SIZE;
 esp_netif_pair_mac_ip_t pairs[DEVICE_CLIENT_LIMIT]={0};for(size_t i=0;i<n;i++)memcpy(pairs[i].mac,list.sta[i].mac,6);
 bool addresses=n&&esp_netif_dhcps_get_clients_by_mac(policy_ap,(int)n,pairs)==ESP_OK;
 for(size_t i=0;i<n;i++){observation_t entry=observe(list.sta[i].mac,false);memset(&out[i],0,sizeof(out[i]));memcpy(out[i].mac,list.sta[i].mac,6);out[i].ip=addresses?pairs[i].ip.addr:0;out[i].connection_id=entry.id;out[i].observed_us=entry.observed_us;out[i].blocked=blocked_mac(out[i].mac);}
 bool ambiguous[DEVICE_CLIENT_LIMIT]={0};
 for(size_t i=0;i<n;i++)for(size_t j=i+1;j<n;j++)if(out[i].ip&&out[i].ip==out[j].ip){ambiguous[i]=true;ambiguous[j]=true;}
 for(size_t i=0;i<n;i++)if(ambiguous[i])out[i].ip=0;
 *count=n;return ESP_OK;
}
bool device_access_peer_mac(uint32_t ip,uint8_t mac[6]){
 device_client_t clients[DEVICE_CLIENT_LIMIT];size_t count=0;if(!ip||device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)!=ESP_OK)return false;
 for(size_t i=0;i<count;i++)if(clients[i].ip==ip){memcpy(mac,clients[i].mac,6);return true;}
 return false;
}
bool device_access_allowed(uint32_t ip){
 bool healthy;device_access_blocks(NULL,0,&healthy);if(!healthy)return false;
 device_client_t clients[DEVICE_CLIENT_LIMIT];size_t count=0;if(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)!=ESP_OK)return false;
 bool blocked_present=false;for(size_t i=0;i<count;i++){if(clients[i].ip==ip&&ip)return !clients[i].blocked;blocked_present|=clients[i].blocked;}
 /* Static/unknown IPs are never guessed into an identity. Deny while a blocked
  * association is still present; otherwise keep the existing password gate. */
 return !blocked_present;
}
esp_err_t device_access_disconnect(const uint8_t mac[6],uint32_t connection_id){
 if(!valid_mac(mac)||!connection_id)return ESP_ERR_INVALID_ARG;
 device_client_t clients[DEVICE_CLIENT_LIMIT];size_t count=0;esp_err_t result=device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count);if(result!=ESP_OK)return result;bool matched=false;
 for(size_t i=0;i<count;i++)if(same(mac,clients[i].mac)&&clients[i].connection_id==connection_id)matched=true;
 if(!matched)return ESP_ERR_NOT_FOUND;
 return deauth_current(mac,connection_id,false);
}
esp_err_t device_access_block(const uint8_t mac[6],uint32_t connection_id,const char *label){
 if(!valid_mac(mac)||!label||strlen(label)>48)return ESP_ERR_INVALID_ARG;
 for(const unsigned char *p=(const unsigned char*)label;*p;p++)if(*p<32||*p==127)return ESP_ERR_INVALID_ARG;
 device_client_t clients[DEVICE_CLIENT_LIMIT];size_t client_count=0;if(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&client_count)!=ESP_OK)return ESP_FAIL;bool matched=false;
 for(size_t i=0;i<client_count;i++)if(same(mac,clients[i].mac)&&clients[i].connection_id==connection_id)matched=true;
 if(!matched)return ESP_ERR_NOT_FOUND;
 device_block_t next[DEVICE_BLOCK_LIMIT];bool healthy;size_t count=device_access_blocks(next,DEVICE_BLOCK_LIMIT,&healthy);if(!healthy)return ESP_ERR_INVALID_STATE;
 for(size_t i=0;i<count;i++)if(same(mac,next[i].mac))return ESP_OK;
 if(count>=DEVICE_BLOCK_LIMIT)return ESP_ERR_NO_MEM;
 memset(&next[count],0,sizeof(next[count]));memcpy(next[count].mac,mac,6);snprintf(next[count].label,sizeof(next[count].label),"%s",label);return save_policy(next,count+1);
}
esp_err_t device_access_unblock(const uint8_t mac[6]){
 device_block_t next[DEVICE_BLOCK_LIMIT];bool healthy;size_t count=device_access_blocks(next,DEVICE_BLOCK_LIMIT,&healthy);if(!healthy)return ESP_ERR_INVALID_STATE;
 for(size_t i=0;i<count;i++)if(same(mac,next[i].mac)){memmove(next+i,next+i+1,(count-i-1)*sizeof(*next));return save_policy(next,count-1);}
 return ESP_ERR_NOT_FOUND;
}
esp_err_t device_access_reset(void){return save_policy(NULL,0);}

/* Existing network task periodically reconciles denied associations if a driver
 * event/deauth failed. It does not write policy or reconnect any station. */
void device_access_enforce(void){
 bool healthy;size_t count=device_access_blocks(NULL,0,&healthy);(void)count;
 portENTER_CRITICAL(&policy_lock);bool needed=!policy_healthy||block_count>0;portEXIT_CRITICAL(&policy_lock);if(!needed)return;
 wifi_sta_list_t list={0};if(esp_wifi_ap_get_sta_list(&list)!=ESP_OK)return;
 for(int i=0;i<list.num&&i<DEVICE_CLIENT_LIMIT;i++){
  device_access_blocks(NULL,0,&healthy);
  if(!healthy||blocked_mac(list.sta[i].mac))deauth_current(list.sta[i].mac,0,true);
 }
}
