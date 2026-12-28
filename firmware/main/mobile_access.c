#include "mobile_access.h"
#include "device_access.h"
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <ctype.h>
#include "esp_wifi.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "mdns.h"
#include "lwip/sockets.h"
#include "lwip/inet.h"
#include "cJSON.h"
static esp_netif_t *sta,*ap;
static nvs_handle_t store;
static char password[64],hostname[40],ap_ssid[33];
#define MOBILE_AP_PASSWORD "FluxScope-Setup"
typedef struct {char token[65];int64_t expires;mobile_session_info_t info;} mobile_session_t;
static mobile_session_t sessions[MOBILE_SESSION_LIMIT];
static int64_t attempt_after;
static bool equal(const char *a,const char *b){size_t n=strlen(a);if(n!=strlen(b))return false;volatile unsigned char diff=0;for(size_t i=0;i<n;i++)diff|=a[i]^b[i];return diff==0;}
static bool endpoint(httpd_req_t *r,bool *via_ap){
 struct sockaddr_storage sa={0};socklen_t n=sizeof(sa);uint32_t local=0;
 if(getsockname(httpd_req_to_sockfd(r),(struct sockaddr*)&sa,&n))return false;
 if(sa.ss_family==AF_INET&&n>=sizeof(struct sockaddr_in))local=((struct sockaddr_in*)&sa)->sin_addr.s_addr;
#if LWIP_IPV6
 else if(sa.ss_family==AF_INET6&&n>=sizeof(struct sockaddr_in6)){
  const unsigned char *v=(const unsigned char*)&((struct sockaddr_in6*)&sa)->sin6_addr;
  const unsigned char prefix[12]={0,0,0,0,0,0,0,0,0,0,255,255};
  if(memcmp(v,prefix,sizeof(prefix)))return false;
  memcpy(&local,v+12,sizeof(local));
 }
#endif
 else return false;
 esp_netif_ip_info_t si={0},ai={0};
 if(esp_netif_get_ip_info(sta,&si)!=ESP_OK||esp_netif_get_ip_info(ap,&ai)!=ESP_OK)return false;
 *via_ap=ai.ip.addr&&local==ai.ip.addr;
 if(!local||(!*via_ap&&(!si.ip.addr||local!=si.ip.addr)))return false;
 esp_ip4_addr_t address={.addr=local};
 char ip[24],host[100],expected[64],origin[128],allowed[128];snprintf(ip,sizeof(ip),IPSTR,IP2STR(&address));
 if(httpd_req_get_hdr_value_str(r,"Host",host,sizeof(host))!=ESP_OK)return false;
 snprintf(expected,sizeof(expected),"%s.local",hostname);
 char bare[100];snprintf(bare,sizeof(bare),"%s",host);size_t len=strlen(bare);if(len>3&&!strcmp(bare+len-3,":80"))bare[len-3]=0;
 for(char *p=bare;*p;p++)*p=tolower((unsigned char)*p);
 if(strcmp(bare,ip)&&strcmp(bare,expected))return false;
 esp_err_t e=httpd_req_get_hdr_value_str(r,"Origin",origin,sizeof(origin));
 if(e==ESP_ERR_NOT_FOUND)return true;
 if(e!=ESP_OK||strncmp(origin,"http://",7))return false;
 snprintf(allowed,sizeof(allowed),"%s",origin+7);len=strlen(allowed);
 if(len>3&&!strcmp(allowed+len-3,":80"))allowed[len-3]=0;
 for(char *p=allowed;*p;p++)*p=tolower((unsigned char)*p);
 return !strcmp(allowed,bare);
}
/* A new phone must not invalidate another phone's authenticated session. */
static int session_index(httpd_req_t *r){
 char cookies[512];if(httpd_req_get_hdr_value_str(r,"Cookie",cookies,sizeof(cookies))!=ESP_OK)return -1;
 char *p=cookies;while(*p){while(*p==' '||*p==';')p++;char *end=strchr(p,';');if(end)*end=0;
  if(!strncmp(p,"hub_session=",12))for(int i=0;i<MOBILE_SESSION_LIMIT;i++)
   if(sessions[i].token[0]&&esp_timer_get_time()<sessions[i].expires&&equal(p+12,sessions[i].token))return i;
  if(!end)break;
  p=end+1;
 }return -1;
}
static uint32_t peer_ip(httpd_req_t *r){
 struct sockaddr_storage sa={0};socklen_t n=sizeof(sa);
 if(getpeername(httpd_req_to_sockfd(r),(struct sockaddr*)&sa,&n))return 0;
 if(sa.ss_family==AF_INET&&n>=sizeof(struct sockaddr_in))return ((struct sockaddr_in*)&sa)->sin_addr.s_addr;
#if LWIP_IPV6
 if(sa.ss_family==AF_INET6&&n>=sizeof(struct sockaddr_in6)){
  const unsigned char *v=(const unsigned char*)&((struct sockaddr_in6*)&sa)->sin6_addr;
  const unsigned char prefix[12]={0,0,0,0,0,0,0,0,0,0,255,255};uint32_t ip=0;
  if(!memcmp(v,prefix,12)){memcpy(&ip,v+12,4);return ip;}
 }
#endif
 return 0;
}
static void update_context(httpd_req_t *r,mobile_session_info_t *info,bool via_ap){
 info->ip=peer_ip(r);info->via_ap=via_ap;info->mac_known=via_ap&&device_access_peer_mac(info->ip,info->mac);if(!info->mac_known)memset(info->mac,0,6);info->last_us=esp_timer_get_time();
}
bool mobile_authorized(httpd_req_t *r){
 bool via_ap;if(!endpoint(r,&via_ap))return false;int slot=session_index(r);if(slot<0)return false;
 if(via_ap&&!device_access_allowed(peer_ip(r)))return false;
 update_context(r,&sessions[slot].info,via_ap);return true;
}
size_t mobile_session_snapshot(mobile_session_info_t *out,size_t capacity){
 size_t count=0;for(int i=0;i<MOBILE_SESSION_LIMIT&&count<capacity;i++)if(sessions[i].token[0]&&esp_timer_get_time()<sessions[i].expires){out[count]=sessions[i].info;out[count++].expires_us=sessions[i].expires;}return count;
}
bool mobile_session_revoke(const char *id){
 if(!id||strlen(id)!=16)return false;
 for(int i=0;i<MOBILE_SESSION_LIMIT;i++)if(sessions[i].token[0]&&!strcmp(id,sessions[i].info.id)){memset(&sessions[i],0,sizeof(sessions[i]));return true;}
 return false;
}
size_t mobile_session_revoke_mac(const uint8_t mac[6]){
 size_t count=0;for(int i=0;i<MOBILE_SESSION_LIMIT;i++)if(sessions[i].token[0]&&sessions[i].info.via_ap&&(!sessions[i].info.mac_known||!memcmp(mac,sessions[i].info.mac,6))){memset(&sessions[i],0,sizeof(sessions[i]));count++;}return count;
}
/* Caller checks USB or the existing authenticated device session. No upstream credentials. */
esp_err_t mobile_share_info(httpd_req_t *r,bool online){
 esp_netif_ip_info_t si={0},ai={0};
 if(!sta||!ap||esp_netif_get_ip_info(sta,&si)!=ESP_OK||esp_netif_get_ip_info(ap,&ai)!=ESP_OK)
  return httpd_resp_send_err(r,HTTPD_500_INTERNAL_SERVER_ERROR,"DEVICE_ADDRESS_UNAVAILABLE");
 if(!online)si.ip.addr=0;
 char json[448];int n=snprintf(json,sizeof(json),
  "{\"ap_ssid\":\"%s\",\"ap_password\":\"%s\",\"ap_ip\":\"" IPSTR "\",\"sta_ip\":\"" IPSTR "\",\"sta_connected\":%s,\"hostname\":\"%s.local\"}",
  ap_ssid,MOBILE_AP_PASSWORD,IP2STR(&ai.ip),IP2STR(&si.ip),online&&si.ip.addr?"true":"false",hostname);
 if(n<0||n>=(int)sizeof(json))return httpd_resp_send_err(r,HTTPD_500_INTERNAL_SERVER_ERROR,"DEVICE_ADDRESS_UNAVAILABLE");
 httpd_resp_set_hdr(r,"Cache-Control","no-store");httpd_resp_set_type(r,"application/json");return httpd_resp_sendstr(r,json);
}
bool mobile_public(const char *uri){size_t n=strcspn(uri,"?");const char *paths[]={"/mobile.html","/mobile.js","/mobile.css","/device-design.css","/device-adapter.css","/device-shell.js","/favicon.svg"};for(size_t i=0;i<sizeof(paths)/sizeof(paths[0]);i++)if(n==strlen(paths[i])&&!strncmp(uri,paths[i],n))return true;return false;}
static esp_err_t state_handler(httpd_req_t *r){
 bool via_ap;if(!endpoint(r,&via_ap))return httpd_resp_send_err(r,HTTPD_403_FORBIDDEN,"DEVICE_ORIGIN");
 char json[180];snprintf(json,sizeof(json),"{\"password_set\":%s,\"via_ap\":%s,\"hostname\":\"%s\",\"authenticated\":%s}",password[0]?"true":"false",via_ap?"true":"false",hostname,mobile_authorized(r)?"true":"false");
 httpd_resp_set_hdr(r,"Cache-Control","no-store");httpd_resp_set_type(r,"application/json");return httpd_resp_sendstr(r,json);
}
static esp_err_t login(httpd_req_t *r){
 bool via_ap;char type[64];
 if(!endpoint(r,&via_ap))return httpd_resp_send_err(r,HTTPD_403_FORBIDDEN,"DEVICE_ORIGIN");
 if(via_ap&&!device_access_allowed(peer_ip(r)))return httpd_resp_send_err(r,HTTPD_403_FORBIDDEN,"DEVICE_ACCESS_BLOCKED: 设备热点访问受限，请通过 USB 管理。");
 if(httpd_req_get_hdr_value_str(r,"Content-Type",type,sizeof(type))!=ESP_OK||strncmp(type,"application/json",16)||r->content_len<1||r->content_len>256)return httpd_resp_send_err(r,HTTPD_400_BAD_REQUEST,"DEVICE_BODY");
 if(esp_timer_get_time()<attempt_after){httpd_resp_set_status(r,"429 Too Many Requests");return httpd_resp_sendstr(r,"稍后重试");}
 attempt_after=esp_timer_get_time()+2000000;
 char raw[257];size_t pos=0;while(pos<r->content_len){int n=httpd_req_recv(r,raw+pos,r->content_len-pos);if(n<=0)return ESP_FAIL;pos+=n;}raw[pos]=0;
 cJSON *j=cJSON_Parse(raw),*value=j?cJSON_GetObjectItemCaseSensitive(j,"password"):NULL;
 const char *p=cJSON_IsString(value)?value->valuestring:"";size_t length=strlen(p);
 bool valid=length>=6&&length<=63;for(size_t i=0;i<length;i++)if((unsigned char)p[i]<33||(unsigned char)p[i]>126)valid=false;
 if(!password[0]){
  if(!via_ap){cJSON_Delete(j);return httpd_resp_send_err(r,HTTPD_403_FORBIDDEN,"DEVICE_SETUP_AP: 首次设置请连接 ESP32 自身热点，再打开 http://192.168.4.1/mobile.html");}
  if(!valid){cJSON_Delete(j);return httpd_resp_send_err(r,HTTPD_400_BAD_REQUEST,"DEVICE_PASSWORD: 使用 6–63 位英文、数字或符号密码，不含空格");}
  if(nvs_set_str(store,"mobile_pwd_v2",p)!=ESP_OK||nvs_commit(store)!=ESP_OK){cJSON_Delete(j);return httpd_resp_send_err(r,HTTPD_500_INTERNAL_SERVER_ERROR,"保存失败");}
  snprintf(password,sizeof(password),"%s",p);
 }else if(!valid||!equal(password,p)){cJSON_Delete(j);return httpd_resp_send_err(r,HTTPD_403_FORBIDDEN,"密码不正确");}
 cJSON_Delete(j);int slot=session_index(r);
 if(slot<0)for(int i=0;i<MOBILE_SESSION_LIMIT;i++)if(!sessions[i].token[0]||esp_timer_get_time()>=sessions[i].expires){slot=i;break;}
 if(slot<0){httpd_resp_set_status(r,"503 Service Unavailable");return httpd_resp_sendstr(r,"DEVICE_SESSIONS_FULL: 登录设备数量已达上限，请等待已有会话到期后重试。");}
 mobile_session_t *entry=&sessions[slot];if(!entry->token[0]||esp_timer_get_time()>=entry->expires){
  memset(entry,0,sizeof(*entry));unsigned char id[8];esp_fill_random(id,sizeof(id));for(int i=0;i<8;i++)snprintf(entry->info.id+i*2,3,"%02x",id[i]);entry->info.created_us=esp_timer_get_time();
 }
 char agent[192]={0};httpd_req_get_hdr_value_str(r,"User-Agent",agent,sizeof(agent));
 snprintf(entry->info.client,sizeof(entry->info.client),"%s",strstr(agent,"Android")?"Android 浏览器":strstr(agent,"Windows")?"Windows 浏览器":"浏览器");update_context(r,&entry->info,via_ap);
 unsigned char bytes[32];esp_fill_random(bytes,sizeof(bytes));for(int i=0;i<32;i++)snprintf(entry->token+i*2,3,"%02x",bytes[i]);
 entry->expires=esp_timer_get_time()+3600000000LL;char cookie[160];snprintf(cookie,sizeof(cookie),"hub_session=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=3600",entry->token);
 httpd_resp_set_hdr(r,"Set-Cookie",cookie);httpd_resp_set_hdr(r,"Cache-Control","no-store");httpd_resp_set_type(r,"application/json");return httpd_resp_sendstr(r,"{\"ok\":true}");
}
void mobile_routes(httpd_handle_t h){httpd_uri_t route={.uri="/api/mobile/login",.method=HTTP_POST,.handler=login};ESP_ERROR_CHECK(httpd_register_uri_handler(h,&route));route.uri="/api/mobile/state";route.method=HTTP_GET;route.handler=state_handler;ESP_ERROR_CHECK(httpd_register_uri_handler(h,&route));}
/* Caller must check the physical USB interface, never the general mobile session. */
esp_err_t mobile_reset_password(httpd_req_t *r){
 const char *keys[]={"mobile_pwd_v2","mobile_password"};
 for(unsigned i=0;i<2;i++){esp_err_t e=nvs_erase_key(store,keys[i]);if(e!=ESP_OK&&e!=ESP_ERR_NVS_NOT_FOUND)return httpd_resp_send_err(r,HTTPD_500_INTERNAL_SERVER_ERROR,"保存失败");}
 if(nvs_commit(store)!=ESP_OK)return httpd_resp_send_err(r,HTTPD_500_INTERNAL_SERVER_ERROR,"保存失败");
 password[0]=0;memset(sessions,0,sizeof(sessions));httpd_resp_set_type(r,"application/json");return httpd_resp_sendstr(r,"{\"ok\":true}");
}
void mobile_init(nvs_handle_t s,esp_netif_t *station,const char *id){
 store=s;sta=station;memset(sessions,0,sizeof(sessions));size_t size=sizeof(password);if(nvs_get_str(s,"mobile_pwd_v2",password,&size)!=ESP_OK){size=sizeof(password);if(nvs_get_str(s,"mobile_password",password,&size)!=ESP_OK)password[0]=0;}
 snprintf(hostname,sizeof(hostname),"fluxscope-%.6s",id+6);for(char *p=hostname;*p;p++)*p=tolower((unsigned char)*p);esp_netif_set_hostname(sta,hostname);
 ap=esp_netif_create_default_wifi_ap();if(!ap)abort();
 wifi_config_t cfg={0};snprintf((char*)cfg.ap.ssid,sizeof(cfg.ap.ssid),"FluxScope-%.6s",id+6);cfg.ap.ssid_len=strlen((char*)cfg.ap.ssid);snprintf(ap_ssid,sizeof(ap_ssid),"%s",(char*)cfg.ap.ssid);cfg.ap.channel=1;cfg.ap.max_connection=2;cfg.ap.authmode=WIFI_AUTH_WPA2_PSK;
 /* WPA2 requires at least 8 characters; keep hotspot and device credentials independent. */
 snprintf((char*)cfg.ap.password,sizeof(cfg.ap.password),"%s",MOBILE_AP_PASSWORD);
 ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_APSTA));ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP,&cfg));
 ESP_ERROR_CHECK(mdns_init());ESP_ERROR_CHECK(mdns_hostname_set(hostname));ESP_ERROR_CHECK(mdns_service_add(NULL,"_http","_tcp",80,NULL,0));
}

esp_netif_t *mobile_ap_netif(void){return ap;}
