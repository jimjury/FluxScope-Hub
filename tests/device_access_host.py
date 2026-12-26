"""Actual policy/session/USB route C, real cJSON; simulated SDK, clock and sockets."""
from pathlib import Path
import ast,re,shutil,subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
compiler=shutil.which('gcc') or shutil.which('cc')
if not compiler:raise SystemExit('Linux host C compiler and libcjson-dev required')
tree=ast.parse((ROOT/'tests/mobile_access_host.py').read_text(encoding='utf-8'))
stub=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='stub' for t in n.targets))
stub=stub.replace('typedef struct {char *valuestring;}cJSON;','').replace('response[1024]','response[8192]')
stub='\n'.join(line for line in stub.splitlines() if not re.match(r'(static .*cJSON_|static bool access_denied|static uint8_t test_peer_mac|bool device_access_)',line))
stub=stub.replace('static int nvs_commit(int s){return 0;}','')
extra=r'''
#include <cjson/cJSON.h>
#define ESP_ERR_INVALID_SIZE 5
#define ESP_ERR_INVALID_ARG 6
#define ESP_ERR_INVALID_STATE 7
#define ESP_ERR_NO_MEM 8
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(x) ((void)(x))
#define portEXIT_CRITICAL(x) ((void)(x))
typedef const char *esp_event_base_t;
#define WIFI_EVENT "wifi"
#define ESP_EVENT_ANY_ID -1
#define WIFI_EVENT_AP_STACONNECTED 1
#define WIFI_EVENT_AP_STADISCONNECTED 2
typedef struct {uint8_t mac[6];uint8_t aid;} wifi_event_ap_staconnected_t;
typedef wifi_event_ap_staconnected_t wifi_event_ap_stadisconnected_t;
typedef struct {uint8_t mac[6];} fake_sta_t;
typedef struct {fake_sta_t sta[10];int num;} wifi_sta_list_t;
typedef struct {uint8_t mac[6];esp_ip4_addr_t ip;} esp_netif_pair_mac_ip_t;
static void (*event_handler)(void*,esp_event_base_t,int32_t,void*);
static int esp_event_handler_register(esp_event_base_t b,int32_t id,void(*h)(void*,esp_event_base_t,int32_t,void*),void *arg){event_handler=h;return 0;}
static wifi_sta_list_t driver;
static uint32_t driver_ip[10];static uint16_t driver_aid[10];
static bool fail_driver=false,fail_addresses=false,fail_deauth=false;static int deauth_calls;static uint16_t last_aid;
static int esp_wifi_ap_get_sta_list(wifi_sta_list_t *out){if(fail_driver)return ESP_FAIL;*out=driver;return 0;}
static int esp_netif_dhcps_get_clients_by_mac(void *ap,int n,esp_netif_pair_mac_ip_t *pairs){if(fail_addresses)return ESP_FAIL;for(int i=0;i<n;i++){pairs[i].ip.addr=0;for(int j=0;j<driver.num;j++)if(!memcmp(pairs[i].mac,driver.sta[j].mac,6))pairs[i].ip.addr=driver_ip[j];}return 0;}
static int esp_wifi_ap_get_sta_aid(const uint8_t mac[6],uint16_t *aid){for(int j=0;j<driver.num;j++)if(!memcmp(mac,driver.sta[j].mac,6)){*aid=driver_aid[j];return 0;}return ESP_ERR_NOT_FOUND;}
static int esp_wifi_deauth_sta(uint16_t aid){assert(aid!=0);deauth_calls++;last_aid=aid;if(fail_deauth)return ESP_FAIL;for(int i=0;i<driver.num;i++)if(driver_aid[i]==aid){wifi_event_ap_stadisconnected_t event={.aid=(uint8_t)aid};memcpy(event.mac,driver.sta[i].mac,6);for(int j=i;j<driver.num-1;j++){driver.sta[j]=driver.sta[j+1];driver_ip[j]=driver_ip[j+1];driver_aid[j]=driver_aid[j+1];}driver.num--;if(event_handler)event_handler(NULL,WIFI_EVENT,WIFI_EVENT_AP_STADISCONNECTED,&event);return 0;}return ESP_ERR_NOT_FOUND;}
static uint8_t persisted[1024],staged_blob[1024];static size_t persisted_size,staged_size;static bool blob_present=false,staged_pending=false,fail_set=false;static int fail_commits=0,policy_writes=0;
static int nvs_get_blob(int store,const char *key,void *out,size_t *size){assert(!strcmp(key,"dev_blocks_v1"));if(!blob_present)return ESP_ERR_NVS_NOT_FOUND;if(*size<persisted_size)return ESP_ERR_INVALID_SIZE;memcpy(out,persisted,persisted_size);*size=persisted_size;return 0;}
static int nvs_set_blob(int store,const char *key,const void *raw,size_t size){assert(!strcmp(key,"dev_blocks_v1")&&size<=sizeof(persisted));if(fail_set)return ESP_FAIL;memcpy(staged_blob,raw,size);staged_size=size;staged_pending=true;policy_writes++;return 0;}
static int nvs_commit(int store){if(fail_commits){fail_commits--;return ESP_FAIL;}if(staged_pending){memcpy(persisted,staged_blob,staged_size);persisted_size=staged_size;blob_present=true;staged_pending=false;}return 0;}
static bool restarting=false,ota_active=false;static uint8_t usb_subnet=10;
static bool flux_ota_busy(void){return ota_active;}
static void join(const uint8_t mac[6],const char *ip,uint16_t aid){assert(driver.num<10);int i=driver.num++;memcpy(driver.sta[i].mac,mac,6);driver_ip[i]=inet_addr(ip);driver_aid[i]=aid;wifi_event_ap_staconnected_t event={.aid=(uint8_t)aid};memcpy(event.mac,mac,6);if(event_handler)event_handler(NULL,WIFI_EVENT,WIFI_EVENT_AP_STACONNECTED,&event);}
'''
source=(ROOT/'firmware/main/main.c').read_text(encoding='utf-8')
def function(name):
 match=re.search(r'static [^\n]*\b'+name+r'\([^\n]*\)\s*\{',source);assert match,name
 start=match.start();pos=source.index('{',match.start());depth=1;end=pos+1
 while depth:
  depth+= (source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]
routes='\n'.join(function(name) for name in ['error','usb_allowed','json_send','read_body','jstr','ok','format_device_mac','device_ip_json','device_clients_route','device_clients_action'])
test=r'''
static httpd_req_t usb_request(const char *body){return (httpd_req_t){.host="192.168.10.1",.origin="http://192.168.10.1",.type="application/json",.body=body,.content_len=body?(int)strlen(body):0};}
static int post(const char *body,httpd_req_t *r){*r=usb_request(body);destination="192.168.10.1";return device_clients_action(r);}
int main(void){
 mobile_init(0,(void*)1,"AABBCCDDEEFF");assert(device_access_init(0,(void*)2)==0);bool healthy=false;device_block_t rules[DEVICE_BLOCK_LIMIT];assert(device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==0&&healthy);
 uint8_t a[6]={2,1,2,3,4,5},b[6]={2,6,7,8,9,10};join(a,"192.168.4.2",1);join(b,"192.168.4.3",2);
 device_client_t clients[DEVICE_CLIENT_LIMIT];size_t count;assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0&&count==2&&clients[0].ip==inet_addr("192.168.4.2"));uint32_t first=clients[0].connection_id;
 int writes=policy_writes;for(int i=0;i<20;i++)assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0);assert(policy_writes==writes&&deauth_calls==0);
 uint8_t ambiguous_mac[6];driver_ip[1]=driver_ip[0];assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0&&clients[0].ip==0&&clients[1].ip==0);assert(!device_access_peer_mac(driver_ip[0],ambiguous_mac));driver_ip[1]=inet_addr("192.168.4.3");
 fail_addresses=true;assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0&&clients[0].ip==0);fail_addresses=false;
 fail_driver=true;assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)!=0);fail_driver=false;
 uint8_t parsed[6];assert(device_access_parse_mac("02:01:02:03:04:05",parsed)&&!memcmp(parsed,a,6));assert(!device_access_parse_mac("FF:FF:FF:FF:FF:FF",parsed)&&!device_access_parse_mac("00:00:00:00:00:00",parsed)&&!device_access_parse_mac("02:01:02:03:04:0500",parsed));
 strcpy(password,"abc123");httpd_req_t login_a={.host="192.168.4.1",.type="application/json",.body="{\"password\":\"abc123\"}",.agent="Android Chrome"};login_a.content_len=strlen(login_a.body);destination="192.168.4.1";peer_destination="192.168.4.2";clock_us+=3000000;assert(login(&login_a)==0&&login_a.status==200);char cookie_a[160],id_a[17];snprintf(cookie_a,sizeof(cookie_a),"hub_session=%s",sessions[0].token);strcpy(id_a,sessions[0].info.id);
 httpd_req_t login_b=login_a;login_b.read=login_b.status=0;destination="192.168.43.5";login_b.host=destination;peer_destination="192.168.43.2";clock_us+=3000000;assert(login(&login_b)==0&&login_b.status==200);char cookie_b[160];snprintf(cookie_b,sizeof(cookie_b),"hub_session=%s",sessions[1].token);
 httpd_req_t r=usb_request(NULL);destination="192.168.10.1";assert(device_clients_route(&r)==0&&r.status==200);cJSON *view=cJSON_Parse(r.response);assert(view&&cJSON_GetArraySize(cJSON_GetObjectItem(view,"clients"))==2&&cJSON_GetArraySize(cJSON_GetObjectItem(view,"sessions"))==2);assert(!strstr(r.response,sessions[0].token)&&!strstr(r.response,"abc123"));cJSON_Delete(view);
 /* A valid phone cookie and forged USB Host must not grant admin privileges. */
 r=usb_request(NULL);r.cookie=cookie_a;destination="192.168.4.1";assert(device_clients_route(&r)==0&&r.status==403);r=usb_request("{\"action\":\"reset_policy\",\"confirm\":\"manage-device\"}");r.cookie=cookie_a;assert(device_clients_action(&r)==0&&r.status==403&&policy_writes==writes);
 destination="192.168.10.1";r=usb_request(NULL);r.origin="http://evil.test";assert(device_clients_route(&r)==0&&r.status==403);
 assert(post("{\"action\":\"reset_policy\"}",&r)==0&&r.status==400);
 char body[300];snprintf(body,sizeof(body),"{\"action\":\"revoke\",\"confirm\":\"manage-device\",\"id\":\"%s\"}",id_a);assert(post(body,&r)==0&&r.status==200);destination="192.168.4.1";login_a.cookie=cookie_a;assert(!mobile_authorized(&login_a));destination="192.168.43.5";login_b.cookie=cookie_b;assert(mobile_authorized(&login_b));assert(post(body,&r)==0&&r.status==409);
 /* Old association IDs cannot disconnect a later connection with the same MAC. */
 assert(device_access_disconnect(a,first)==0&&last_aid==1);join(a,"192.168.4.2",3);assert(device_access_disconnect(a,first)==ESP_ERR_NOT_FOUND);assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0);uint32_t current=0;for(size_t i=0;i<count;i++)if(!memcmp(clients[i].mac,a,6))current=clients[i].connection_id;
 snprintf(body,sizeof(body),"{\"action\":\"block\",\"confirm\":\"manage-device\",\"mac\":\"02:01:02:03:04:05\",\"connection_id\":%u,\"label\":\"测试手机\"}",current);assert(post(body,&r)==0&&r.status==200);assert(device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==1&&healthy&&!strcmp(rules[0].label,"测试手机"));int stale_calls=deauth_calls;wifi_event_ap_staconnected_t stale={.aid=2};memcpy(stale.mac,a,6);event_handler(NULL,WIFI_EVENT,WIFI_EVENT_AP_STACONNECTED,&stale);assert(deauth_calls==stale_calls&&driver.num==1&&!memcmp(driver.sta[0].mac,b,6));int before=deauth_calls;join(a,"192.168.4.2",4);assert(deauth_calls==before+1&&last_aid==4);
 /* Policy survives reboot; unblocking never creates a login or Wi-Fi connection. */
 driver.num=0;assert(device_access_init(0,(void*)2)==0);assert(device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==1&&healthy);assert(device_access_unblock(a)==0&&device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==0);destination="192.168.4.1";assert(!mobile_authorized(&login_a));destination="192.168.43.5";assert(mobile_authorized(&login_b));
 /* Commit failure keeps old RAM and disk policy; persistent failure closes AP admission. */
 join(a,"192.168.4.2",5);assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0);current=clients[0].connection_id;fail_commits=1;assert(device_access_block(a,current,"x")!=0&&device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==0&&healthy);fail_set=true;assert(device_access_block(a,current,"x")!=0);fail_set=false;assert(device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==0&&!healthy);assert(!device_access_allowed(inet_addr("192.168.4.2")));
 assert(post("{\"action\":\"reset_policy\",\"confirm\":\"manage-device\"}",&r)==0&&r.status==200);assert(device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==0&&healthy);
 /* Corrupt NVS does not silently clear access restrictions. USB reset recovers. */
 persisted[0]='!';assert(device_access_init(0,(void*)2)==0);assert(!device_access_allowed(inet_addr("192.168.4.2")));destination="192.168.10.1";r=usb_request(NULL);assert(device_clients_route(&r)==0&&strstr(r.response,"\"policy_healthy\":false"));assert(device_access_reset()==0);
 /* Connection churn, bounded policy capacity, zero AID, partial deauth failure. */
 driver.num=0;for(int i=0;i<DEVICE_BLOCK_LIMIT;i++){uint8_t m[6]={2,8,0,0,0,(uint8_t)(i+1)};join(m,"192.168.4.2",1);assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0);assert(device_access_block(m,clients[0].connection_id,"bound")==0);assert(device_access_disconnect(m,clients[0].connection_id)==0);}join(a,"192.168.4.2",1);assert(device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count)==0);assert(device_access_block(a,clients[0].connection_id,"full")==ESP_ERR_NO_MEM);assert(device_access_reset()==0);
 driver_aid[0]=0;int previous_calls=deauth_calls;assert(device_access_disconnect(a,clients[0].connection_id)==ESP_ERR_NOT_FOUND&&deauth_calls==previous_calls);driver_aid[0]=1;fail_deauth=true;
 snprintf(body,sizeof(body),"{\"action\":\"block\",\"confirm\":\"manage-device\",\"mac\":\"02:01:02:03:04:05\",\"connection_id\":%u}",clients[0].connection_id);assert(post(body,&r)==0&&r.status==503&&strstr(r.response,"BLOCK_SAVED"));assert(device_access_blocks(rules,DEVICE_BLOCK_LIMIT,&healthy)==1);fail_deauth=false;
 device_access_enforce();assert(driver.num==0);ota_active=true;assert(post("{\"action\":\"reset_policy\",\"confirm\":\"manage-device\"}",&r)==0&&r.status==409);ota_active=false;
 puts("PASS actual C: USB-only routes/Host/Origin, inventory/no credentials, session revocation, stale IDs, DHCP unknown, block/reconnect, reboot, transactional NVS failures, corrupt policy recovery, capacity, no deauth-all, partial failure and OTA busy");
}
'''
with tempfile.TemporaryDirectory() as temp:
 work=Path(temp);(work/'stub.h').write_text(stub+'\n'+extra,encoding='utf-8')
 for name in ['esp_err.h','esp_http_server.h','esp_netif.h','nvs.h','esp_wifi.h','esp_event.h','esp_timer.h','esp_random.h','mdns.h','lwip/sockets.h','lwip/inet.h','freertos/FreeRTOS.h']:
  path=work/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('#include "stub.h"\n')
 (work/'cJSON.h').write_text('#include <cjson/cJSON.h>\n')
 program=work/'test.c';program.write_text('#include "'+(ROOT/'firmware/main/device_access.c').as_posix()+'"\n#include "'+(ROOT/'firmware/main/mobile_access.c').as_posix()+'"\n'+routes+'\n'+test,encoding='utf-8')
 subprocess.run([compiler,'-std=gnu11','-Werror=misleading-indentation','-I'+str(work),'-I'+str(ROOT/'firmware/main'),str(program),'-lcjson','-o',str(work/'test')],check=True)
 subprocess.run([str(work/'test')],check=True,timeout=20)
