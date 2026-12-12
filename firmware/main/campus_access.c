/* User-initiated, ten-minute IPv4 authentication channel on the AP only.
 * No login form scraping, certificate bypass, account storage, or USB DHCP changes. */
#include "campus_access.h"
#include "wifi_view.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_wifi.h"
#include "esp_timer.h"
#include "esp_http_client.h"
#include "esp_crt_bundle.h"
#include "cJSON.h"
#include <stdatomic.h>
#include "esp_netif_net_stack.h"
#include "lwip/ip4.h"
#include "lwip/ip.h"
#include "lwip/netif.h"
static esp_netif_t *station,*access_point;
static SemaphoreHandle_t lock;
static _Atomic unsigned epoch=1;
static _Atomic bool forwarding;
static _Atomic uint32_t forwarding_until;
static struct netif *ap_impl,*sta_impl,*usb_impl;
static _Atomic unsigned applied_epoch;
static unsigned probe_epoch;
static struct { bool active,starting,probe,checking;int64_t until;int code,error;char state[24],url[512]; } view;
/* Called by lwIP only for packets it intends to forward; local HTTP/DHCP are untouched.
 * Fail closed on every interface by default. USB can never become an upstream router. */
int hub_ip4_input(struct pbuf *packet,struct netif *input){
 /* lwIP accepts other local interface addresses too; keep USB trust physical. */
 if(!usb_impl||input==usb_impl||!packet||packet->len<20)return 0;
 uint32_t destination;memcpy(&destination,(const unsigned char*)packet->payload+16,4);
 if(destination==ip4_addr_get_u32(netif_ip4_addr(usb_impl))){pbuf_free(packet);return 1;}
 return 0;
}
int hub_ip4_canforward(struct pbuf *packet,uint32_t destination){
 (void)packet;(void)destination;
 uint32_t now=(uint32_t)(esp_timer_get_time()/1000);
 if(!atomic_load(&forwarding)||epoch!=applied_epoch||(int32_t)(atomic_load(&forwarding_until)-now)<=0)return 0;
 struct netif *input=ip_current_input_netif();
 const ip4_addr_t *src=ip4_current_src_addr(),*dst=ip4_current_dest_addr();
 if(!ap_impl||!sta_impl||!input||!src||!dst)return 0;
 /* No forwarding into USB or any interface other than the authentication pair. */
 for(struct netif *n=netif_list;n;n=n->next)if(n!=ap_impl&&n!=sta_impl&&ip4_addr_get_u32(netif_ip4_addr(n))&&ip4_addr_netcmp(dst,netif_ip4_addr(n),netif_ip4_netmask(n)))return 0;
 if(input==ap_impl&&ip4_addr_netcmp(src,netif_ip4_addr(ap_impl),netif_ip4_netmask(ap_impl)))return -1;
 if(input==sta_impl&&ip4_addr_netcmp(dst,netif_ip4_addr(ap_impl),netif_ip4_netmask(ap_impl)))return -1;
 return 0;
}

bool campus_busy(void){if(!lock)return false;xSemaphoreTake(lock,portMAX_DELAY);bool b=view.active||view.checking||view.probe||view.starting;xSemaphoreGive(lock);return b;}
void campus_network_changed(void){epoch++;}
static esp_err_t header(esp_http_client_event_t *e){
 if(e->event_id==HTTP_EVENT_ON_HEADER&&e->header_key&&!strcasecmp(e->header_key,"Location")&&e->header_value){
  char *out=e->user_data;
  if(hub_portal_url(e->header_value))snprintf(out,512,"%s",e->header_value);
 }
 return ESP_OK;
}
static int request(const char *url,bool tls,char *location,int *error){
 esp_http_client_config_t cfg={.url=url,.timeout_ms=5000,.disable_auto_redirect=true,.event_handler=header,.user_data=location,.buffer_size=1024,.buffer_size_tx=512};
 if(tls)cfg.crt_bundle_attach=esp_crt_bundle_attach;
 esp_http_client_handle_t client=esp_http_client_init(&cfg);if(!client){*error=ESP_ERR_NO_MEM;return 0;}
 *error=esp_http_client_open(client,0);int code=0;
 if(*error==ESP_OK){if(esp_http_client_fetch_headers(client)>=0)code=esp_http_client_get_status_code(client);else *error=ESP_FAIL;}
 esp_http_client_close(client);esp_http_client_cleanup(client);return code;
}
/* Caller holds lock, so stop cannot race a pending enable. */
static void close_locked(void){
 atomic_store(&forwarding,false);esp_netif_napt_disable(access_point);
 view.active=false;view.starting=false;view.until=0;
}
static void close_channel(void){xSemaphoreTake(lock,portMAX_DELAY);close_locked();xSemaphoreGive(lock);}
static esp_err_t open_channel(void){
 for(struct netif *n=netif_list;n;n=n->next)if(n!=sta_impl&&ip4_addr_get_u32(netif_ip4_addr(n))&&(ip4_addr_netcmp(netif_ip4_addr(sta_impl),netif_ip4_addr(n),netif_ip4_netmask(n))||ip4_addr_netcmp(netif_ip4_addr(sta_impl),netif_ip4_addr(n),netif_ip4_netmask(sta_impl))))return ESP_ERR_INVALID_STATE;
 esp_netif_dns_info_t dns={0};esp_err_t e=esp_netif_get_dns_info(station,ESP_NETIF_DNS_MAIN,&dns);
 if(e!=ESP_OK||dns.ip.type!=ESP_IPADDR_TYPE_V4||!dns.ip.u_addr.ip4.addr)return ESP_FAIL;
 /* Existing clients must renew their DHCP lease to receive the upstream DNS. */
 e=esp_netif_dhcps_stop(access_point);if(e!=ESP_OK&&e!=ESP_ERR_ESP_NETIF_DHCP_ALREADY_STOPPED)return e;
 uint8_t offer=2;e=esp_netif_dhcps_option(access_point,ESP_NETIF_OP_SET,ESP_NETIF_DOMAIN_NAME_SERVER,&offer,sizeof(offer));
 if(e==ESP_OK)e=esp_netif_set_dns_info(access_point,ESP_NETIF_DNS_MAIN,&dns);
 esp_err_t restart=esp_netif_dhcps_start(access_point);if(e!=ESP_OK)return e;if(restart!=ESP_OK)return restart;
 e=esp_netif_napt_enable(access_point);return e;
}
static void probe_worker(void *arg){
 (void)arg;int error=0;char url[512]={0};int code=request("http://connectivitycheck.gstatic.com/generate_204",false,url,&error);
 const char *state=url[0]||code==511||code==200?"portal":"unknown";
 if(code==204){char unused[512]={0};int tls_error=0;int secure=request("https://www.gstatic.com/generate_204",true,unused,&tls_error);if(secure==204)state="online";else error=tls_error;}
 xSemaphoreTake(lock,portMAX_DELAY);
 if(probe_epoch==epoch){view.code=code;view.error=error;snprintf(view.state,sizeof(view.state),"%s",state);snprintf(view.url,sizeof(view.url),"%s",url);}
 view.checking=false;xSemaphoreGive(lock);vTaskDelete(NULL);
}
static void worker(void *arg){
 (void)arg;for(;;){
  wifi_ap_record_t ap={0};esp_netif_ip_info_t ip={0};
  bool connected=esp_wifi_sta_get_ap_info(&ap)==ESP_OK&&esp_netif_get_ip_info(station,&ip)==ESP_OK&&ip.ip.addr;
  xSemaphoreTake(lock,portMAX_DELAY);
  bool network_changed=applied_epoch!=epoch;applied_epoch=epoch;
  if(network_changed||!connected||(view.until&&esp_timer_get_time()>=view.until)){
   close_locked();snprintf(view.state,sizeof(view.state),"%s",connected?"unchecked":"disconnected");view.url[0]=0;view.probe=false;view.code=0;view.error=0;
  }
  if(view.probe&&connected&&!view.checking){
   view.probe=false;view.checking=true;probe_epoch=epoch;
   if(xTaskCreate(probe_worker,"campus_probe",8192,NULL,3,NULL)!=pdPASS){view.checking=false;view.error=ESP_ERR_NO_MEM;}
  }
  xSemaphoreGive(lock);vTaskDelay(pdMS_TO_TICKS(1000));
 }
}
void campus_init(esp_netif_t *sta,esp_netif_t *ap,esp_netif_t *usb){
 station=sta;access_point=ap;usb_impl=esp_netif_get_netif_impl(usb);sta_impl=esp_netif_get_netif_impl(sta);ap_impl=esp_netif_get_netif_impl(ap);lock=xSemaphoreCreateMutex();if(!lock)abort();snprintf(view.state,sizeof(view.state),"unchecked");applied_epoch=epoch;
 if(xTaskCreate(worker,"campus",6144,NULL,3,NULL)!=pdPASS)abort();
}
esp_err_t campus_status(httpd_req_t *r){
 cJSON *j=cJSON_CreateObject();xSemaphoreTake(lock,portMAX_DELAY);
 cJSON_AddBoolToObject(j,"active",view.active);cJSON_AddBoolToObject(j,"starting",view.starting);cJSON_AddBoolToObject(j,"checking",view.checking||view.probe);
 cJSON_AddStringToObject(j,"state",view.state);cJSON_AddStringToObject(j,"portal_url",view.url);cJSON_AddNumberToObject(j,"http_status",view.code);cJSON_AddNumberToObject(j,"error",view.error);cJSON_AddStringToObject(j,"error_hint",view.error==ESP_ERR_INVALID_STATE?"上游 Wi-Fi 与设备网段冲突。可在设备健康中心更改冲突的 USB 网段，或改用其他 Wi-Fi；设备热点地址不自动变化。":"");
 int64_t left=view.until-esp_timer_get_time();cJSON_AddNumberToObject(j,"seconds_left",left>0?(left+999999)/1000000:0);xSemaphoreGive(lock);
 wifi_config_t cfg={0};if(esp_wifi_get_config(WIFI_IF_AP,&cfg)==ESP_OK){char name[33]={0};memcpy(name,cfg.ap.ssid,32);cJSON_AddStringToObject(j,"hotspot",name);}
 uint8_t mac[6]={0};esp_wifi_get_mac(WIFI_IF_STA,mac);char text[32];snprintf(text,sizeof(text),"%02X:%02X:%02X:%02X:%02X:%02X",mac[0],mac[1],mac[2],mac[3],mac[4],mac[5]);cJSON_AddStringToObject(j,"station_mac",text);
 esp_netif_ip_info_t ip={0};esp_netif_get_ip_info(station,&ip);snprintf(text,sizeof(text),IPSTR,IP2STR(&ip.ip));cJSON_AddStringToObject(j,"station_ip",text);
 char *body=cJSON_PrintUnformatted(j);cJSON_Delete(j);if(!body)return ESP_ERR_NO_MEM;
 httpd_resp_set_type(r,"application/json");httpd_resp_set_hdr(r,"Cache-Control","no-store");esp_err_t ret=httpd_resp_sendstr(r,body);free(body);return ret;
}
esp_err_t campus_action(httpd_req_t *r,const char *action){
 if(!strcmp(action,"stop")){close_channel();return campus_status(r);}
 wifi_ap_record_t ap={0};if(esp_wifi_sta_get_ap_info(&ap)!=ESP_OK)return httpd_resp_send_err(r,HTTPD_400_BAD_REQUEST,"请先连接校园 Wi-Fi");
 xSemaphoreTake(lock,portMAX_DELAY);
 if(view.checking||view.probe||view.starting){xSemaphoreGive(lock);httpd_resp_set_status(r,"409 Conflict");return httpd_resp_sendstr(r,"正在处理，请稍后重试");}
 view.error=0;
 if(!strcmp(action,"start")){
  /* Flush a pending interface change before opening, never enable against an old lease. */
  applied_epoch=epoch;close_locked();esp_err_t e=open_channel();view.error=e;view.active=e==ESP_OK;view.until=e==ESP_OK?esp_timer_get_time()+600000000LL:0;
  atomic_store(&forwarding_until,(uint32_t)(view.until/1000));atomic_store(&forwarding,e==ESP_OK);
 }else view.probe=true;
 xSemaphoreGive(lock);return campus_status(r);
}
