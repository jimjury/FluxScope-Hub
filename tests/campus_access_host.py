"""Execute actual campus C with radio/network stubs; never a campus/hardware claim."""
from pathlib import Path
import subprocess,tempfile,shutil,re
ROOT=Path(__file__).resolve().parents[1]
stub=r'''
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <assert.h>
#include <setjmp.h>
#include <arpa/inet.h>
typedef int esp_err_t;
typedef int esp_netif_t;
typedef int SemaphoreHandle_t;
typedef struct {int status;char response[512];} httpd_req_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_NO_MEM 12
#define ESP_ERR_INVALID_STATE 13
#define ESP_ERR_ESP_NETIF_DHCP_ALREADY_STOPPED 5
#define HTTPD_400_BAD_REQUEST 400
#define portMAX_DELAY 100
#define pdPASS 1
#define pdMS_TO_TICKS(x) (x)
#define WIFI_IF_STA 0
#define WIFI_IF_AP 1
#define ESP_IPADDR_TYPE_V4 0
#define ESP_NETIF_DNS_MAIN 0
#define ESP_NETIF_OP_SET 0
#define ESP_NETIF_DOMAIN_NAME_SERVER 6
#define HTTP_EVENT_ON_HEADER 1
#define IPSTR "%u.%u.%u.%u"
#define IP2STR(p) 192,0,2,45
typedef struct {uint32_t addr;} addr_t;
typedef addr_t ip4_addr_t;
struct netif {addr_t ip,mask;struct netif *next;};
struct pbuf {int n;unsigned char *payload;unsigned short len;};
static int freed_packets;
static void pbuf_free(struct pbuf *p){freed_packets++;}
static struct netif net_sta,net_ap,net_usb,*netif_list=&net_sta,*packet_input;
static addr_t packet_src,packet_dst;
#define ip_current_input_netif() packet_input
#define ip4_current_src_addr() (&packet_src)
#define ip4_current_dest_addr() (&packet_dst)
#define netif_ip4_addr(n) (&(n)->ip)
#define netif_ip4_netmask(n) (&(n)->mask)
#define ip4_addr_get_u32(p) ((p)->addr)
#define ip4_addr_netcmp(a,b,m) (((a)->addr&(m)->addr)==((b)->addr&(m)->addr))
static void *esp_netif_get_netif_impl(void *n){return n==(void*)1?&net_sta:n==(void*)2?&net_ap:&net_usb;}

typedef struct {addr_t ip;} esp_netif_ip_info_t;
typedef struct {struct {unsigned char ssid[33];}ap;} wifi_config_t;
typedef struct {unsigned char ssid[33];} wifi_ap_record_t;
typedef struct {struct {int type;union {addr_t ip4;}u_addr;}ip;} esp_netif_dns_info_t;
typedef struct {int event_id;char *header_key,*header_value;void *user_data;} esp_http_client_event_t;
typedef struct {const char *url;int timeout_ms;bool disable_auto_redirect;esp_err_t(*event_handler)(esp_http_client_event_t*);void *user_data;int buffer_size,buffer_size_tx;void *crt_bundle_attach;} esp_http_client_config_t;
typedef esp_http_client_config_t *esp_http_client_handle_t;
static int held,connected=1,dns_fail,nat_fail,nat_on,alloc_fail,open_fail,fetch_fail,tls_count,code_http=204,code_tls=204;
static int64_t clock_us=100;
static char *redirect;
static jmp_buf jump;
static void (*pending_probe)(void*);
static SemaphoreHandle_t xSemaphoreCreateMutex(void){return 1;}
static int xSemaphoreTake(int s,int timeout){assert(!held);held=1;return 1;}
static int xSemaphoreGive(int s){assert(held);held=0;return 1;}
static void vTaskDelay(int ms){longjmp(jump,1);}
static void vTaskDelete(void *p){}
static int xTaskCreate(void (*fn)(void*),const char *name,int stack,void *arg,int priority,void *out){if(alloc_fail)return 0;if(!strcmp(name,"campus_probe"))pending_probe=fn;return 1;}
static int64_t esp_timer_get_time(void){return clock_us;}
static int esp_wifi_sta_get_ap_info(wifi_ap_record_t *p){return connected?0:-1;}
static int esp_wifi_get_config(int i,wifi_config_t *p){strcpy((char*)p->ap.ssid,"FluxScope-abcdef");return 0;}
static int esp_wifi_get_mac(int i,uint8_t *p){memset(p,1,6);return 0;}
static int esp_netif_get_ip_info(void *n,esp_netif_ip_info_t *ip){ip->ip.addr=connected?1:0;return 0;}
static int esp_netif_get_dns_info(void *n,int i,esp_netif_dns_info_t *dns){dns->ip.type=0;dns->ip.u_addr.ip4.addr=1;return dns_fail?-1:0;}
static int esp_netif_set_dns_info(void *n,int i,esp_netif_dns_info_t *dns){return dns_fail?-1:0;}
static int esp_netif_dhcps_stop(void *n){return 0;}
static int esp_netif_dhcps_start(void *n){return 0;}
static int esp_netif_dhcps_option(void *n,int op,int option,void *v,size_t size){assert(n==(void*)2);return 0;}
static int esp_netif_napt_enable(void *n){assert(n==(void*)2);if(nat_fail)return -1;nat_on=1;return 0;}
static int esp_netif_napt_disable(void *n){assert(n==(void*)2);nat_on=0;return 0;}
static void *esp_crt_bundle_attach=(void*)1;
static esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *cfg){assert(cfg->disable_auto_redirect&&cfg->timeout_ms==5000);esp_http_client_handle_t p=malloc(sizeof(*p));*p=*cfg;if(strstr(cfg->url,"https:")){assert(cfg->crt_bundle_attach);tls_count++;}return p;}
static int esp_http_client_open(esp_http_client_handle_t p,int len){return open_fail?-1:0;}
static int esp_http_client_fetch_headers(esp_http_client_handle_t p){if(redirect){esp_http_client_event_t e={.event_id=1,.header_key="location",.header_value=redirect,.user_data=p->user_data};p->event_handler(&e);}return fetch_fail?-1:0;}
static int esp_http_client_get_status_code(esp_http_client_handle_t p){return strstr(p->url,"https:")?code_tls:code_http;}
static int esp_http_client_close(esp_http_client_handle_t p){return 0;}
static int esp_http_client_cleanup(esp_http_client_handle_t p){free(p);return 0;}
typedef struct {int n;}cJSON;
static cJSON *cJSON_CreateObject(void){return calloc(1,sizeof(cJSON));}
static void cJSON_AddBoolToObject(cJSON*j,const char*k,bool v){}
static void cJSON_AddStringToObject(cJSON*j,const char*k,const char*v){}
static void cJSON_AddNumberToObject(cJSON*j,const char*k,double v){}
static char *cJSON_PrintUnformatted(cJSON*j){return strdup("{}");}
static void cJSON_Delete(cJSON*j){free(j);}
static int httpd_resp_send_err(httpd_req_t*r,int status,const char*s){r->status=status;return -1;}
static int httpd_resp_set_status(httpd_req_t*r,const char*s){r->status=atoi(s);return 0;}
static int httpd_resp_set_type(httpd_req_t*r,const char*s){return 0;}
static int httpd_resp_set_hdr(httpd_req_t*r,const char*k,const char*v){return 0;}
static int httpd_resp_sendstr(httpd_req_t*r,const char*s){strcpy(r->response,s);return 0;}
'''
test=r'''
static void tick(void){if(!setjmp(jump))worker(NULL);assert(!held);}
static void probe(void){httpd_req_t r={0};assert(campus_action(&r,"check")==0);assert(campus_busy());httpd_req_t duplicate={0};assert(campus_action(&duplicate,"check")==0&&duplicate.status==409);tick();assert(view.checking&&pending_probe);pending_probe(NULL);pending_probe=NULL;assert(!view.checking&&!held);}
int main(void){
 hub_wifi_row_t rows[4]={0};uint8_t ssid[33]={0};strcpy((char*)ssid,"Campus");size_t n=hub_wifi_add(rows,0,4,ssid,-80,0);n=hub_wifi_add(rows,n,4,ssid,-40,0);assert(n==1&&rows[0].count==2&&rows[0].rssi==-40);n=hub_wifi_add(rows,n,4,ssid,-50,3);assert(n==2);memset(ssid,'X',32);n=hub_wifi_add(rows,n,4,ssid,-60,0);assert(n==3&&strlen(rows[2].ssid)==32);memset(ssid,0,33);assert(hub_wifi_add(rows,n,4,ssid,-60,0)==n);
 assert(hub_portal_url("http://10.0.0.1/login?a=1"));assert(hub_portal_url("https://login.school.edu.cn/"));
 const char *bad[]={"javascript:alert(1)","//evil.test/","http:///bad","http://user:pw@evil.test","http://a/\r\nX:1","http://a\\@evil.test","http://a/\"<x>","file:///a"};
 for(size_t i=0;i<sizeof(bad)/sizeof(*bad);i++)assert(!hub_portal_url(bad[i]));
 net_sta.ip.addr=inet_addr("192.0.2.45");net_ap.ip.addr=inet_addr("192.168.4.1");net_usb.ip.addr=inet_addr("192.168.10.1");
 net_sta.mask.addr=net_ap.mask.addr=net_usb.mask.addr=inet_addr("255.255.255.0");net_sta.next=&net_ap;net_ap.next=&net_usb;
 packet_input=&net_ap;packet_src.addr=inet_addr("192.168.4.2");packet_dst.addr=inet_addr("203.0.113.1");
 campus_init((void*)1,(void*)2,(void*)3);
 unsigned char packet_bytes[20]={0x45};uint32_t usb_target=inet_addr("192.168.10.1");memcpy(packet_bytes+16,&usb_target,4);
 struct pbuf local_packet={.payload=packet_bytes,.len=20};
 assert(hub_ip4_input(&local_packet,&net_ap)==1&&freed_packets==1);
 assert(hub_ip4_input(&local_packet,&net_sta)==1&&freed_packets==2);
 assert(hub_ip4_input(&local_packet,&net_usb)==0&&freed_packets==2);
 uint32_t ap_target=inet_addr("192.168.4.1");memcpy(packet_bytes+16,&ap_target,4);
 assert(hub_ip4_input(&local_packet,&net_ap)==0);
 local_packet.len=10;assert(hub_ip4_input(&local_packet,&net_ap)==0);
assert(hub_ip4_canforward(NULL,0)==0);assert(!nat_on&&!view.active);tick();
 httpd_req_t r={0};connected=0;assert(campus_action(&r,"start")==-1&&r.status==400&&!nat_on);connected=1;
 assert(campus_action(&r,"start")==0&&nat_on&&view.active&&view.until==clock_us+600000000LL);
 assert(hub_ip4_canforward(NULL,0)==-1);packet_input=&net_usb;assert(hub_ip4_canforward(NULL,0)==0);
 packet_input=&net_ap;packet_dst.addr=inet_addr("192.168.10.2");assert(hub_ip4_canforward(NULL,0)==0);
 packet_dst.addr=inet_addr("203.0.113.1");packet_src.addr=inet_addr("10.0.0.2");assert(hub_ip4_canforward(NULL,0)==0);
 packet_src.addr=inet_addr("192.168.4.2");packet_input=&net_sta;packet_dst.addr=inet_addr("192.168.4.2");assert(hub_ip4_canforward(NULL,0)==-1);
 packet_input=&net_ap;packet_dst.addr=inet_addr("203.0.113.1");
 campus_action(&r,"stop");assert(hub_ip4_canforward(NULL,0)==0);assert(!nat_on&&!view.active&&view.until==0);
 net_sta.ip.addr=inet_addr("192.168.4.45");campus_action(&r,"start");assert(!view.active&&!nat_on&&view.error==ESP_ERR_INVALID_STATE);net_sta.ip.addr=inet_addr("192.0.2.45");
 nat_fail=1;campus_action(&r,"start");assert(!view.active&&!nat_on&&view.error);nat_fail=0;
 dns_fail=1;campus_action(&r,"start");assert(!view.active&&!nat_on);dns_fail=0;
 campus_action(&r,"start");clock_us+=600000000LL;assert(hub_ip4_canforward(NULL,0)==0);tick();assert(!nat_on&&!view.active);
 campus_action(&r,"start");campus_network_changed();assert(hub_ip4_canforward(NULL,0)==0);tick();assert(!nat_on&&!view.active);
 probe();assert(!strcmp(view.state,"online")&&tls_count==1);
 code_http=302;redirect="https://login.school.edu.cn/?wlanuserip=192.0.2.45";probe();assert(!strcmp(view.state,"portal")&&!strcmp(view.url,redirect));
 redirect="javascript:alert(1)";probe();assert(!view.url[0]&&strcmp(view.state,"online"));
 redirect=NULL;code_http=200;probe();assert(!strcmp(view.state,"portal"));
 code_http=204;code_tls=500;probe();assert(!strcmp(view.state,"unknown"));
 open_fail=1;probe();assert(!strcmp(view.state,"unknown")&&view.error);open_fail=0;
 fetch_fail=1;probe();assert(!strcmp(view.state,"unknown")&&view.error);fetch_fail=0;
 campus_action(&r,"check");tick();campus_network_changed();tick();pending_probe(NULL);pending_probe=NULL;assert(!strcmp(view.state,"unchecked"));
 alloc_fail=1;campus_action(&r,"check");tick();assert(!view.checking&&view.error==ESP_ERR_NO_MEM);alloc_fail=0;
 connected=0;tick();assert(!strcmp(view.state,"disconnected")&&!nat_on);
 puts("PASS actual campus C: bounded AP-only channel, DNS/NAPT failures, stop/expiry/disconnect, HTTP/TLS classification, stale probe, allocation failure, scan identity and URL validation");
}
'''
with tempfile.TemporaryDirectory() as d:
 p=Path(d)
 for name in ['esp_http_server.h','esp_netif.h','esp_wifi.h','esp_timer.h','esp_http_client.h','esp_crt_bundle.h','cJSON.h','freertos/FreeRTOS.h','freertos/task.h','freertos/semphr.h','esp_netif_net_stack.h','lwip/ip4.h','lwip/ip.h','lwip/netif.h']:
  q=p/name;q.parent.mkdir(parents=True,exist_ok=True);q.write_text('#include "stubs.h"\n')
 (p/'stubs.h').write_text(stub)
 source=ROOT/'firmware/main/campus_access.c'
 (p/'test.c').write_text('#include "'+str(source)+'"\n'+test)
 subprocess.run([shutil.which('gcc') or 'cc','-std=gnu11','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer','-I',str(p),'-I',str(source.parent),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True,timeout=30)

# Exercise the actual OTA entry guard, including distinct recovery messages.
route=re.search(r'static esp_err_t ota_start_route\(httpd_req_t \*r\)\{[^\n]+\}',(ROOT/'firmware/main/main.c').read_text()).group()
ota_stub=r'''
#include <stdbool.h>
#include <assert.h>
#include <string.h>
#include <stdio.h>
typedef int esp_err_t;
typedef struct {int status;char message[256];}httpd_req_t;
static bool authorized=true,transferring,sd_busy,restarting,campus,live_busy;
static int started;
static bool flux_sd_busy(void){return sd_busy;}
static bool flux_live_busy(void){return live_busy;}
static bool campus_busy(void){return campus;}
static int error(httpd_req_t*r,const char*s,const char*m){r->status=atoi(s);strcpy(r->message,m);return -1;}
#define REQUIRE_USB(r) do{if(!authorized)return error(r,"403 Forbidden","DEVICE_AUTH_REQUIRED");}while(0)
static int flux_ota_start_handler(httpd_req_t*r){started++;return 0;}
'''
ota_test=r'''
int main(void){httpd_req_t r={0};assert(ota_start_route(&r)==0&&started==1);
authorized=false;assert(ota_start_route(&r)==-1&&r.status==403&&started==1);authorized=true;
transferring=true;assert(ota_start_route(&r)==-1&&!strcmp(r.message,"HUB_BUSY")&&started==1);transferring=false;
sd_busy=true;assert(ota_start_route(&r)==-1&&!strcmp(r.message,"HUB_BUSY"));sd_busy=false;
live_busy=true;assert(ota_start_route(&r)==-1&&!strcmp(r.message,"HUB_BUSY")&&started==1);live_busy=false;
restarting=true;assert(ota_start_route(&r)==-1&&!strcmp(r.message,"HUB_BUSY"));restarting=false;
campus=true;assert(ota_start_route(&r)==-1&&strstr(r.message,"临时认证通道")&&started==1);campus=false;
assert(ota_start_route(&r)==0&&started==2);puts("PASS actual OTA route: authentication, original transfer/SD/restart guard, campus/probe guard and recovery");}
'''
with tempfile.TemporaryDirectory() as d:
 p=Path(d);(p/'ota.c').write_text('#include <stdlib.h>\n'+ota_stub+'\n'+route+'\n'+ota_test)
 subprocess.run([shutil.which('gcc') or 'cc','-fsanitize=address,undefined',str(p/'ota.c'),'-o',str(p/'ota')],check=True)
 subprocess.run([str(p/'ota')],check=True,timeout=30)
