"""Run the actual C handlers against host HTTP/NVS/clock stubs; not radio/hardware QA."""
import subprocess,tempfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
cc=shutil.which('gcc') or shutil.which('cc')
if not cc:raise SystemExit('Host C compiler required; run this test in Linux CI')
stub=r'''
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <assert.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
typedef int esp_err_t;typedef int nvs_handle_t;typedef void *esp_netif_t;typedef void *httpd_handle_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_NOT_FOUND 2
#define ESP_ERR_NVS_NOT_FOUND 3
#define ESP_ERROR_CHECK(e) assert((e)==0)
#define HTTPD_403_FORBIDDEN 403
#define HTTPD_400_BAD_REQUEST 400
#define HTTPD_500_INTERNAL_SERVER_ERROR 500
#define HTTP_POST 1
#define WIFI_AUTH_WPA2_PSK 1
#define WIFI_MODE_APSTA 3
#define WIFI_IF_AP 1
typedef struct {uint32_t addr;} esp_ip4_addr_t;
typedef struct {esp_ip4_addr_t ip;} esp_netif_ip_info_t;
#define IPSTR "%u.%u.%u.%u"
#define IP2STR(p) ((unsigned char*)&(p)->addr)[0],((unsigned char*)&(p)->addr)[1],((unsigned char*)&(p)->addr)[2],((unsigned char*)&(p)->addr)[3]
typedef struct {const char *host,*origin,*cookie,*type,*body;int content_len,read,status;char issued[200];} httpd_req_t;
typedef struct {const char *uri;int method;esp_err_t(*handler)(httpd_req_t*);} httpd_uri_t;
typedef struct {struct {unsigned char ssid[32],password[64];int ssid_len,channel,max_connection,authmode;}ap;}wifi_config_t;
typedef struct {char *valuestring;}cJSON;
static char saved[64];static int64_t clock_us=1;static const char *destination="192.168.4.1";
static int fake_getsockname(int fd,struct sockaddr *s,socklen_t *n){struct sockaddr_in *a=(void*)s;a->sin_family=AF_INET;inet_pton(AF_INET,destination,&a->sin_addr);return 0;}
#define getsockname fake_getsockname
static int httpd_req_to_sockfd(httpd_req_t *r){return 1;}
static int esp_netif_get_ip_info(esp_netif_t *n,esp_netif_ip_info_t *ip){ip->ip.addr=inet_addr(n==(void*)1?"192.168.43.5":"192.168.4.1");return 0;}
static int httpd_req_get_hdr_value_str(httpd_req_t *r,const char *key,char *out,size_t max){const char *v=!strcmp(key,"Host")?r->host:!strcmp(key,"Origin")?r->origin:!strcmp(key,"Cookie")?r->cookie:r->type;if(!v)return ESP_ERR_NOT_FOUND;if(strlen(v)>=max)return 9;strcpy(out,v);return 0;}
static int64_t esp_timer_get_time(void){return clock_us;}
static int httpd_resp_send_err(httpd_req_t *r,int status,const char *text){r->status=status;return -1;}
static int httpd_resp_set_status(httpd_req_t*r,const char *s){r->status=atoi(s);return 0;}
static int httpd_req_recv(httpd_req_t*r,char*b,int n){int left=r->content_len-r->read;if(n>left)n=left;memcpy(b,r->body+r->read,n);r->read+=n;return n;}
static cJSON *cJSON_Parse(const char*s){cJSON*j=calloc(1,sizeof(*j));j->valuestring=strdup(s);return j;}
static cJSON *cJSON_GetObjectItemCaseSensitive(cJSON*j,const char*k){return j;}
static int cJSON_IsString(cJSON*j){return j!=NULL;}
static void cJSON_Delete(cJSON*j){if(j){free(j->valuestring);free(j);}}
static int nvs_set_str(int s,const char*k,const char*v){strcpy(saved,v);return 0;}
static int nvs_commit(int s){return 0;}
static int nvs_get_str(int s,const char*k,char*v,size_t*n){if(!saved[0])return ESP_ERR_NOT_FOUND;strcpy(v,saved);return 0;}
static int nvs_erase_key(int s,const char*k){saved[0]=0;return 0;}
static void esp_fill_random(void*b,size_t n){memset(b,0x45,n);}
static int httpd_resp_set_hdr(httpd_req_t*r,const char*k,const char*v){if(!strcmp(k,"Set-Cookie"))snprintf(r->issued,sizeof(r->issued),"%s",v);return 0;}
static int httpd_resp_set_type(httpd_req_t*r,const char*t){return 0;}
static int httpd_resp_sendstr(httpd_req_t*r,const char*t){if(!r->status)r->status=200;return 0;}
static int httpd_register_uri_handler(void*h,const httpd_uri_t*r){return 0;}
static int esp_netif_set_hostname(void*n,const char*h){return 0;}
static esp_netif_t* esp_netif_create_default_wifi_ap(void){return (void*)2;}
static int esp_wifi_set_mode(int m){return 0;}
static int esp_wifi_set_config(int m,wifi_config_t*c){return 0;}
static int mdns_init(void){return 0;}
static int mdns_hostname_set(const char*s){return 0;}
static int mdns_service_add(const char*a,const char*b,const char*c,int d,void*e,int f){return 0;}
'''
test=r'''
int main(void){
 sta=(void*)1;ap=(void*)2;strcpy(hostname,"fluxscope-aabbcc");
 assert(mobile_public("/mobile.js?v=123"));assert(!mobile_public("/mobile.js/evil"));
 httpd_req_t r={.host="192.168.4.1",.type="application/json",.body="test-password-123",.content_len=17};
 assert(login(&r)==0&&r.status==200&&saved[0]);assert(strstr(r.issued,"HttpOnly")&&strstr(r.issued,"SameSite=Strict"));
 char cookie[160];snprintf(cookie,sizeof(cookie),"other=value; hub_session=%s",session);r.cookie=cookie;
 assert(mobile_authorized(&r));r.origin="https://evil.test";assert(!mobile_authorized(&r));r.origin=NULL;
 r.host="evil.test";assert(!mobile_authorized(&r));r.host="192.168.4.1";
 char wrong[160];snprintf(wrong,sizeof(wrong),"bad_hub_session=%s",session);r.cookie=wrong;assert(!mobile_authorized(&r));r.cookie=cookie;
 clock_us=expires;assert(!mobile_authorized(&r));clock_us+=3000000;
 r.body="wrong-password-123";r.content_len=strlen(r.body);r.read=0;assert(login(&r)!=0&&r.status==403);
 r.read=0;assert(login(&r)==0&&r.status==429);clock_us+=3000000;
 password[0]=0;destination="192.168.43.5";r.host=destination;r.body="new-password-123";r.content_len=strlen(r.body);r.read=0;assert(login(&r)!=0&&r.status==403);
 destination="10.0.0.5";r.host=destination;assert(!mobile_authorized(&r));
 assert(mobile_reset_password(&r)==0&&!saved[0]&&!session[0]);
 puts("PASS actual C mobile handlers: AP-only registration, Host/Origin, cookie boundary, expiry, rate limit, wrong password, public asset allowlist and reset; simulated platform");
}
'''
with tempfile.TemporaryDirectory() as d:
 w=Path(d);(w/'stub.h').write_text(stub)
 for name in ['esp_http_server.h','esp_netif.h','nvs.h','esp_wifi.h','esp_timer.h','esp_random.h','mdns.h','cJSON.h','lwip/sockets.h','lwip/inet.h']:
  p=w/name;p.parent.mkdir(exist_ok=True);p.write_text('#include "stub.h"\n')
 src=w/'test.c';src.write_text('#include "'+(ROOT/'firmware/main/mobile_access.c').as_posix()+'"\n'+test)
 subprocess.run([cc,'-std=gnu11','-I'+str(w),str(src),'-o',str(w/'test')],check=True)
 subprocess.run([str(w/'test')],check=True)
