"""Run the actual C handlers against host HTTP/NVS/clock stubs; not radio/hardware QA."""
import subprocess,tempfile,shutil,sys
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
#define ESP_ERR_NVS_KEY_TOO_LONG 4
#define ESP_ERROR_CHECK(e) assert((e)==0)
#define HTTPD_403_FORBIDDEN 403
#define HTTPD_400_BAD_REQUEST 400
#define HTTPD_500_INTERNAL_SERVER_ERROR 500
#define HTTP_POST 1
#define HTTP_GET 0
#define LWIP_IPV6 1
#define WIFI_AUTH_WPA2_PSK 1
#define WIFI_MODE_APSTA 3
#define WIFI_IF_AP 1
typedef struct {uint32_t addr;} esp_ip4_addr_t;
typedef struct {esp_ip4_addr_t ip;} esp_netif_ip_info_t;
#define IPSTR "%u.%u.%u.%u"
#define IP2STR(p) ((unsigned char*)&(p)->addr)[0],((unsigned char*)&(p)->addr)[1],((unsigned char*)&(p)->addr)[2],((unsigned char*)&(p)->addr)[3]
typedef struct {const char *host,*origin,*cookie,*type,*body,*agent;int content_len,read,status;char issued[200],response[1024];} httpd_req_t;
typedef struct {const char *uri;int method;esp_err_t(*handler)(httpd_req_t*);} httpd_uri_t;
typedef struct {struct {unsigned char ssid[32],password[64];int ssid_len,channel,max_connection,authmode;}ap;}wifi_config_t;
typedef struct {char *valuestring;}cJSON;
static char saved[64],legacy_saved[64];static int64_t clock_us=1;static const char *destination="192.168.4.1";
static int ipv6_mode=0,native_ipv6=0,socket_fail=0;
static int fake_getsockname(int fd,struct sockaddr *s,socklen_t *n){
 if(socket_fail)return -1;
 struct sockaddr_storage out={0};socklen_t size;
 if(ipv6_mode){struct sockaddr_in6 *a=(void*)&out;a->sin6_family=AF_INET6;char ip[80];snprintf(ip,sizeof(ip),"::ffff:%s",destination);inet_pton(AF_INET6,native_ipv6?"fe80::1234":ip,&a->sin6_addr);size=sizeof(*a);}
 else{struct sockaddr_in *a=(void*)&out;a->sin_family=AF_INET;inet_pton(AF_INET,destination,&a->sin_addr);size=sizeof(*a);}
 memcpy(s,&out,*n<size?*n:size);*n=size;return 0;
}
#define getsockname fake_getsockname

static const char *peer_destination="192.168.4.2";
static int fake_getpeername(int fd,struct sockaddr *s,socklen_t *n){const char *old=destination;destination=peer_destination;int result=fake_getsockname(fd,s,n);destination=old;return result;}
#define getpeername fake_getpeername
static bool access_denied=false,known_peer=true;
static uint8_t test_peer_mac[6]={2,1,2,3,4,5};
bool device_access_allowed(uint32_t ip){return !access_denied;}
bool device_access_peer_mac(uint32_t ip,uint8_t mac[6]){memcpy(mac,test_peer_mac,6);return known_peer;}

static int httpd_req_to_sockfd(httpd_req_t *r){return 1;}
static int esp_netif_get_ip_info(esp_netif_t *n,esp_netif_ip_info_t *ip){ip->ip.addr=inet_addr(n==(void*)1?"192.168.43.5":"192.168.4.1");return 0;}
static int httpd_req_get_hdr_value_str(httpd_req_t *r,const char *key,char *out,size_t max){const char *v=!strcmp(key,"Host")?r->host:!strcmp(key,"Origin")?r->origin:!strcmp(key,"Cookie")?r->cookie:!strcmp(key,"User-Agent")?r->agent:r->type;if(!v)return ESP_ERR_NOT_FOUND;if(strlen(v)>=max)return 9;strcpy(out,v);return 0;}
static int64_t esp_timer_get_time(void){return clock_us;}
static int httpd_resp_send_err(httpd_req_t *r,int status,const char *text){r->status=status;snprintf(r->response,sizeof(r->response),"%s",text);return -1;}
static int httpd_resp_set_status(httpd_req_t*r,const char *s){r->status=atoi(s);return 0;}
static int httpd_req_recv(httpd_req_t*r,char*b,int n){int left=r->content_len-r->read;if(n>left)n=left;memcpy(b,r->body+r->read,n);r->read+=n;return n;}
static cJSON *cJSON_Parse(const char*s){cJSON*j=calloc(1,sizeof(*j));j->valuestring=strdup(s);return j;}
static cJSON *cJSON_GetObjectItemCaseSensitive(cJSON*j,const char*k){return j;}
static int cJSON_IsString(cJSON*j){return j!=NULL;}
static void cJSON_Delete(cJSON*j){if(j){free(j->valuestring);free(j);}}
static int nvs_set_str(int s,const char*k,const char*v){if(strlen(k)>15)return ESP_ERR_NVS_KEY_TOO_LONG;strcpy(!strcmp(k,"mobile_pwd_v2")?saved:legacy_saved,v);return 0;}
static int nvs_commit(int s){return 0;}
static int nvs_get_str(int s,const char*k,char*v,size_t*n){if(strlen(k)>15)return ESP_ERR_NVS_KEY_TOO_LONG;const char *value=!strcmp(k,"mobile_pwd_v2")?saved:legacy_saved;if(!value[0])return ESP_ERR_NOT_FOUND;strcpy(v,value);return 0;}
static int nvs_erase_key(int s,const char*k){if(strlen(k)>15)return ESP_ERR_NVS_KEY_TOO_LONG;if(!strcmp(k,"mobile_pwd_v2"))saved[0]=0;else legacy_saved[0]=0;return 0;}
static unsigned char entropy=1;static void esp_fill_random(void*b,size_t n){memset(b,entropy++,n);}
static int httpd_resp_set_hdr(httpd_req_t*r,const char*k,const char*v){if(!strcmp(k,"Set-Cookie"))snprintf(r->issued,sizeof(r->issued),"%s",v);return 0;}
static int httpd_resp_set_type(httpd_req_t*r,const char*t){return 0;}
static int httpd_resp_sendstr(httpd_req_t*r,const char*t){if(!r->status)r->status=200;snprintf(r->response,sizeof(r->response),"%s",t);return 0;}
static int httpd_register_uri_handler(void*h,const httpd_uri_t*r){return 0;}
static int esp_netif_set_hostname(void*n,const char*h){return 0;}
static esp_netif_t* esp_netif_create_default_wifi_ap(void){return (void*)2;}
static int esp_wifi_set_mode(int m){return 0;}
static wifi_config_t configured_ap;
static int esp_wifi_set_config(int m,wifi_config_t*c){configured_ap=*c;return 0;}
static int mdns_init(void){return 0;}
static int mdns_hostname_set(const char*s){return 0;}
static int mdns_service_add(const char*a,const char*b,const char*c,int d,void*e,int f){return 0;}
'''
test=r'''
int main(void){
 sta=(void*)1;ap=(void*)2;strcpy(hostname,"fluxscope-aabbcc");
 bool via_ap=false;
 httpd_req_t state={.host="192.168.4.1",.origin="http://192.168.4.1"};
 assert(state_handler(&state)==0&&strstr(state.response,"\"password_set\":false"));
 ipv6_mode=1;assert(endpoint(&state,&via_ap)&&via_ap);
 state.host="192.168.4.1:80";assert(endpoint(&state,&via_ap));
 state.origin="http://192.168.4.1:80";state.host="192.168.4.1";assert(endpoint(&state,&via_ap));
 state.host="FLUXSCOPE-AABBCC.local:80";state.origin="http://fluxscope-aabbcc.local";assert(endpoint(&state,&via_ap));
 state.origin="http://evil.test";assert(!endpoint(&state,&via_ap));
 state.origin="null";assert(!endpoint(&state,&via_ap));state.origin=NULL;
 native_ipv6=1;assert(!endpoint(&state,&via_ap));native_ipv6=0;
 socket_fail=1;assert(!endpoint(&state,&via_ap));socket_fail=0;
 state.host=NULL;assert(!endpoint(&state,&via_ap));
 destination="192.168.43.5";state.host=destination;assert(endpoint(&state,&via_ap)&&!via_ap);
 destination="192.168.4.1";ipv6_mode=0;
 assert(mobile_public("/mobile.js?v=123"));assert(!mobile_public("/mobile.js/evil"));
 httpd_req_t r={.host="192.168.4.1",.type="application/json",.body="test-password-123",.content_len=17};
 assert(login(&r)==0&&r.status==200&&saved[0]);assert(strstr(r.issued,"HttpOnly")&&strstr(r.issued,"SameSite=Strict"));
 char cookie[160];snprintf(cookie,sizeof(cookie),"other=value; hub_session=%s",sessions[0].token);r.cookie=cookie;
 assert(mobile_authorized(&r));state.host=r.host;state.origin=r.origin;state.cookie=cookie;state.status=0;assert(state_handler(&state)==0&&strstr(state.response,"\"authenticated\":true"));r.origin="https://evil.test";assert(!mobile_authorized(&r));r.origin=NULL;
 r.host="evil.test";assert(!mobile_authorized(&r));r.host="192.168.4.1";
 char wrong[160];snprintf(wrong,sizeof(wrong),"bad_hub_session=%s",sessions[0].token);r.cookie=wrong;assert(!mobile_authorized(&r));r.cookie=cookie;
 clock_us=sessions[0].expires;assert(!mobile_authorized(&r));clock_us+=3000000;
 r.body="wrong-password-123";r.content_len=strlen(r.body);r.read=0;assert(login(&r)!=0&&r.status==403);
 r.read=0;assert(login(&r)==0&&r.status==429);clock_us+=3000000;
 password[0]=0;destination="192.168.43.5";r.host=destination;r.body="new-password-123";r.content_len=strlen(r.body);r.read=0;assert(login(&r)!=0&&r.status==403);
 destination="10.0.0.5";r.host=destination;assert(!mobile_authorized(&r));
 assert(mobile_reset_password(&r)==0&&!saved[0]&&!sessions[0].token[0]);
 destination="192.168.4.1";r.host=destination;r.origin="http://192.168.4.1";clock_us+=3000000;
 r.body="abc12";r.content_len=strlen(r.body);r.read=0;r.status=0;assert(login(&r)!=0&&r.status==400&&!saved[0]);
 r.body="abc123";r.content_len=6;r.read=0;r.status=0;clock_us+=3000000;ipv6_mode=1;
 assert(login(&r)==0&&r.status==200&&!strcmp(saved,"abc123"));
 password[0]=0;memset(sessions,0,sizeof(sessions));mobile_init(0,(void*)1,"AABBCCDDEEFF");
 assert(!strcmp(password,"abc123")&&!strcmp((char*)configured_ap.ap.password,"FluxScope-Setup"));
 assert(!legacy_saved[0]); /* Old firmware must never read a new six-character hotspot key. */
 destination="192.168.43.5";r.host=destination;r.origin="http://192.168.43.5";clock_us+=3000000;r.read=0;r.status=0;
 assert(login(&r)==0&&r.status==200);
 state.host=destination;state.origin=NULL;state.status=0;assert(state_handler(&state)==0&&strstr(state.response,"\"password_set\":true"));
 r.origin="http://evil.test";r.read=0;r.status=0;assert(login(&r)!=0&&r.status==403&&strstr(r.response,"DEVICE_ORIGIN"));
 r.origin="http://192.168.43.5";mobile_reset_password(&r);r.status=0;r.read=0;clock_us+=3000000;
 assert(login(&r)!=0&&r.status==403&&strstr(r.response,"DEVICE_SETUP_AP"));

 mobile_reset_password(&r);strcpy(legacy_saved,"legacy-password-123");password[0]=0;memset(sessions,0,sizeof(sessions));
 mobile_init(0,(void*)1,"AABBCCDDEEFF");assert(!strcmp(password,"legacy-password-123")&&!saved[0]);
 assert(mobile_reset_password(&r)==0&&!saved[0]&&!legacy_saved[0]);

 /* Distinct phones keep distinct authenticated sessions; no eviction on full. */
 destination="192.168.4.1";ipv6_mode=0;strcpy(password,"abc123");
 char first_cookie[160],second_cookie[160];
 r.host=destination;r.origin=NULL;r.body="abc123";r.content_len=6;r.cookie=NULL;
 for(int i=0;i<MOBILE_SESSION_LIMIT;i++){
  clock_us+=3000000;r.read=0;r.status=0;assert(login(&r)==0&&r.status==200);
  if(i==0)snprintf(first_cookie,sizeof(first_cookie),"hub_session=%s",sessions[0].token);
  if(i==1)snprintf(second_cookie,sizeof(second_cookie),"hub_session=%s",sessions[1].token);
 }
 r.cookie=first_cookie;assert(mobile_authorized(&r));r.cookie=second_cookie;assert(mobile_authorized(&r));
 r.cookie=NULL;clock_us+=3000000;r.read=0;r.status=0;assert(login(&r)==0&&r.status==503&&strstr(r.response,"DEVICE_SESSIONS_FULL"));
 r.cookie=first_cookie;assert(mobile_authorized(&r));clock_us+=3000000;r.read=0;r.status=0;assert(login(&r)==0&&r.status==200);
 assert(!mobile_authorized(&r));r.cookie=second_cookie;assert(mobile_authorized(&r));
 sessions[2].expires=clock_us;r.cookie=NULL;clock_us+=3000000;r.read=0;r.status=0;assert(login(&r)==0&&r.status==200);
 r.cookie=second_cookie;assert(mobile_authorized(&r));
 strcpy(ap_ssid,"FluxScope-ddeeff");r.status=0;assert(mobile_share_info(&r,true)==0);
 assert(strstr(r.response,"\"sta_ip\":\"192.168.43.5\"")&&strstr(r.response,"\"ap_ip\":\"192.168.4.1\"")&&strstr(r.response,"FluxScope-ddeeff"));
 r.status=0;assert(mobile_share_info(&r,false)==0&&strstr(r.response,"\"sta_ip\":\"0.0.0.0\"")&&strstr(r.response,"\"sta_connected\":false"));
 assert(!mobile_public("/share.html")&&!mobile_public("/qrcode.js")&&!mobile_public("/api/mobile/share"));
 mobile_reset_password(&r);assert(!mobile_authorized(&r));

 /* Administrative public IDs must not expose cookies and must survive no slot reuse. */
 strcpy(password,"abc123");destination="192.168.4.1";r.host=destination;r.origin=NULL;r.cookie=NULL;r.read=0;r.status=0;r.body="abc123";r.content_len=6;r.agent="Mozilla Android";clock_us+=3000000;
 assert(login(&r)==0&&r.status==200);char admin_id[17];strcpy(admin_id,sessions[0].info.id);snprintf(first_cookie,sizeof(first_cookie),"hub_session=%s",sessions[0].token);r.cookie=first_cookie;assert(mobile_authorized(&r));
 mobile_session_info_t info[MOBILE_SESSION_LIMIT];assert(mobile_session_snapshot(info,MOBILE_SESSION_LIMIT)==1&&strlen(info[0].id)==16&&!strcmp(info[0].client,"Android 浏览器"));
 access_denied=true;assert(!mobile_authorized(&r));access_denied=false;
 assert(mobile_session_revoke(admin_id)&&!mobile_authorized(&r));r.cookie=NULL;r.read=0;r.status=0;clock_us+=3000000;assert(login(&r)==0&&r.status==200);assert(!mobile_session_revoke(admin_id)&&sessions[0].token[0]);
 assert(mobile_session_revoke_mac(test_peer_mac)==1);assert(mobile_session_snapshot(info,MOBILE_SESSION_LIMIT)==0);
 puts("PASS session inventory, independent public IDs, targeted revoke, stale-ID rejection, AP policy denial and MAC revocation");
 puts("PASS independent mobile sessions: two phones, capacity rejection without eviction, own renewal, expiry reuse, all-session reset; share addresses online/offline");
 puts("PASS password persistence: new short password uses isolated key; legacy password fallback and USB reset preserve rollback compatibility");
 puts("PASS actual C mobile handlers: AP-only registration, Host/Origin, cookie boundary, expiry, rate limit, wrong password, public asset allowlist and reset; simulated platform");
}
'''
with tempfile.TemporaryDirectory() as d:
 w=Path(d);(w/'stub.h').write_text(stub)
 for name in ['esp_err.h','esp_http_server.h','esp_netif.h','nvs.h','esp_wifi.h','esp_timer.h','esp_random.h','mdns.h','cJSON.h','lwip/sockets.h','lwip/inet.h']:
  p=w/name;p.parent.mkdir(exist_ok=True);p.write_text('#include "stub.h"\n')
 source=ROOT/'firmware/main/mobile_access.c'
 if len(sys.argv)>1:
  source=Path(sys.argv[1]).resolve()
  test='int main(void){sta=(void*)1;ap=(void*)2;strcpy(hostname,"fluxscope-aabbcc");ipv6_mode=1;httpd_req_t r={.host="192.168.4.1",.origin="http://192.168.4.1"};bool via_ap;assert(!endpoint(&r,&via_ap));puts("REPRODUCED V1.2.6: valid IPv4-mapped IPv6 HTTP connection rejected by endpoint");}'
 if len(sys.argv)>2 and sys.argv[2]=='legacy-password-rollback':
  test='int main(void){strcpy(legacy_saved,"abc123");saved[0]=0;mobile_init(0,(void*)1,"AABBCCDDEEFF");assert(strlen((char*)configured_ap.ap.password)==6);puts("REPRODUCED old initialization: short legacy value becomes invalid WPA2 password");strcpy(saved,"abc123");legacy_saved[0]=0;mobile_init(0,(void*)1,"AABBCCDDEEFF");assert(!password[0]);assert(strlen((char*)configured_ap.ap.password)>=8);puts("PASS actual V1.2.6 initialization ignores new short-password key and retains a valid WPA2 hotspot");}'
 src=w/'test.c';src.write_text('#include "'+source.as_posix()+'"\n'+test)
 subprocess.run([cc,'-std=gnu11','-I'+str(w),'-I'+str(ROOT/'firmware/main'),str(src),'-o',str(w/'test')],check=True)
 subprocess.run([str(w/'test')],check=True)
