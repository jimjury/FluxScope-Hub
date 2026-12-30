"""Compile the production session helper; inject HTTP SDK outcomes, never a live device.
Tests lifecycle and replay boundaries, not physical TLS throughput.
"""
import json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'firmware/main/ota.c').read_text(encoding='utf-8')
production=source[source.index('typedef struct {esp_http_client_handle_t client;'):source.index('static bool get_asset(')]
event_source=source[source.index('static esp_err_t http_event('):source.index('/* One session belongs')]
diagnostic_source=source[source.index('/* OTA HTTP diagnostics begin'):source.index('/* OTA HTTP diagnostics end */')]
context_source=source[source.index('typedef struct {uint8_t *buffer;'):source.index('} http_context_t;')+len('} http_context_t;')]
stream_header=(ROOT/'firmware/main/ota_stream.h').read_text(encoding='utf-8')
stream_policy=stream_header[stream_header.index('typedef struct {'):stream_header.index('esp_err_t ota_stream_receive(')]
STUB=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <errno.h>
#include "ota_diagnostics.h"
#include "recovery_policy.h"
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_INVALID_ARG 2
#define ESP_ERR_NO_MEM 3
#define ESP_ERR_TIMEOUT 4
#define ESP_ERR_INVALID_CRC 0x109
#define ESP_ERR_HTTP_CONNECT 0x7002
#define ESP_ERR_HTTP_READ_TIMEOUT 0x700b
#define ESP_ERR_ESP_TLS_CANNOT_RESOLVE_HOSTNAME 0x8001
#define ESP_ERR_ESP_TLS_CANNOT_CREATE_SOCKET 0x8002
#define ESP_ERR_ESP_TLS_FAILED_CONNECT_TO_HOST 0x8004
#define ESP_ERR_ESP_TLS_CONNECTION_TIMEOUT 0x8006
#define ESP_ERR_ESP_TLS_SERVER_HANDSHAKE_TIMEOUT 0x8009
#define ESP_ERR_MBEDTLS_CERT_PARTLY_OK 0x8010
#define OTA_RELEASE_BASE "https://github.com/jimjury/FluxScope-Hub/releases/download/"
#define OTA_INDEX_URL "https://raw.githubusercontent.com/jimjury/FluxScope-Hub/esp32-ota-stable/firmware-release.txt"
#define MALLOC_CAP_INTERNAL 1
#define MALLOC_CAP_8BIT 2
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define taskENTER_CRITICAL(p) ((void)(p))
#define taskEXIT_CRITICAL(p) ((void)(p))
static size_t heap_caps_get_free_size(int caps){return 120000;}
static size_t heap_caps_get_largest_free_block(int caps){return 64000;}
#define ESP_LOGI(...) ((void)0)
typedef struct {size_t bytes;} mbedtls_sha256_context;
typedef int esp_ota_handle_t;
/* HOST_HTTP_CONTEXT */
static unsigned s_progress;static size_t app_bytes;static int write_error,sha_error;
static int esp_ota_write(int h,const void *p,size_t n){if(write_error)return write_error;app_bytes+=n;return 0;}
static int mbedtls_sha256_update(mbedtls_sha256_context *s,const uint8_t *p,size_t n){s->bytes+=n;return sha_error;}
typedef struct Client {http_context_t *user;int timeout,status,socket_errno,tls_error,tls_code,tls_flags;int64_t length;bool alive;} *esp_http_client_handle_t;
typedef struct {const char *url;void *event_handler,*user_data,*crt_bundle_attach;int timeout_ms,buffer_size;bool disable_auto_redirect,keep_alive_enable;} esp_http_client_config_t;
static void *esp_crt_bundle_attach;
#define HTTP_EVENT_ON_DATA 1
#define HTTP_EVENT_REDIRECT 2
#define HTTP_EVENT_ON_HEADER 3
#define HTTP_EVENT_ERROR 4
#define ESP_ERR_INVALID_SIZE 9
typedef struct {void *user_data;int event_id,data_len;void *data;esp_http_client_handle_t client;const char *header_key,*header_value;} esp_http_client_event_t;
static esp_err_t http_event(esp_http_client_event_t *event);
static bool s_cancel;
static int64_t s_transfer_deadline;
#define ESP_ERR_INVALID_STATE 0x103
static int creates,destroys,performs,urls,timeouts;static int setter_error;
typedef struct {int error,status;int64_t length;size_t bytes;bool redirected;int context_error;} Step;
static Step plan[128];static int next_step,step_count;
static int next_errno,next_tls_error,next_tls_code,next_tls_flags;static const char *next_redirect;
static int64_t esp_timer_get_time(void){return 123456;}
static size_t host_strlcpy(char *d,const char *s,size_t n){size_t k=strlen(s);if(n){memcpy(d,s,k<n-1?k:n-1);d[k<n-1?k:n-1]=0;}return k;}
#define strlcpy host_strlcpy
static esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *config){
 assert(config->buffer_size==4096&&config->keep_alive_enable&&!config->disable_auto_redirect);
 esp_http_client_handle_t c=calloc(1,sizeof(*c));assert(c);c->alive=true;c->user=config->user_data;c->timeout=config->timeout_ms;creates++;return c;
}
static int esp_http_client_cleanup(esp_http_client_handle_t c){assert(c&&c->alive);c->alive=false;free(c);destroys++;return 0;}
static int esp_http_client_set_url(esp_http_client_handle_t c,const char *url){assert(c->alive);urls++;return setter_error;}
static int esp_http_client_set_user_data(esp_http_client_handle_t c,void *data){assert(c->alive);c->user=data;return 0;}
static int esp_http_client_set_timeout_ms(esp_http_client_handle_t c,int ms){assert(c->alive);c->timeout=ms;timeouts++;return 0;}
static int esp_http_client_set_header(esp_http_client_handle_t c,const char *key,const char *value){assert(c->alive);return 0;}
static int esp_http_client_perform(esp_http_client_handle_t c){
 assert(c->alive&&c->user&&next_step<step_count);Step s=plan[next_step++];performs++;
 c->status=s.status;c->length=s.length;c->user->received+=s.bytes;c->user->redirected=s.redirected;c->user->error=s.context_error;
 c->user->response_seen=s.status>=100;
 c->socket_errno=next_errno;c->tls_error=next_tls_error;c->tls_code=next_tls_code;c->tls_flags=next_tls_flags;
 next_errno=next_tls_error=next_tls_code=next_tls_flags=0;
 if(next_redirect){esp_http_client_event_t event={.user_data=c->user,.client=c,.event_id=HTTP_EVENT_ON_HEADER,.header_key="Location",.header_value=next_redirect};http_event(&event);next_redirect=NULL;}
 return s.error;
}
static int esp_http_client_get_errno(esp_http_client_handle_t c){assert(c&&c->alive);return c->socket_errno;}
static int esp_http_client_get_and_clear_last_tls_error(esp_http_client_handle_t c,int *code,int *flags){assert(c&&c->alive);int result=c->tls_error;if(code)*code=c->tls_code;if(flags)*flags=c->tls_flags;c->tls_error=c->tls_code=c->tls_flags=0;return result;}
static int esp_http_client_get_status_code(esp_http_client_handle_t c){assert(c->alive);return c->status;}
static int64_t esp_http_client_get_content_length(esp_http_client_handle_t c){assert(c->alive);return c->length;}
static void success(void){plan[step_count++]=(Step){0,200,3,3,false,0};}
static void failure(size_t bytes,int context_error){plan[step_count++]=(Step){-1,200,3,bytes,false,context_error};}
'''
TEST=r'''
static int request(https_session_t *s,const char *url,bool app){http_context_t c={.write_ota=app,.expected=3};int st;int64_t n;int err=perform_https(s,url,&c,&st,&n);if(s->client)assert(!s->client->user);return err;}
int main(void){
 struct Client connection={.status=200,.alive=true};uint8_t memory[4]={0};
 http_context_t data={.buffer=memory,.capacity=sizeof(memory),.expected=3,.memory_web=true};
 esp_http_client_event_t event={.user_data=&data,.event_id=HTTP_EVENT_REDIRECT,.client=&connection};
 assert(http_event(&event)==0&&data.redirected);data.redirected=false;
 event.event_id=HTTP_EVENT_ON_DATA;event.data="abc";event.data_len=3;assert(http_event(&event)==0&&data.received==3&&!strcmp((char*)memory,"abc")&&s_progress==100);
 event.data_len=1;assert(http_event(&event)!=0&&data.received==3&&data.error==ESP_ERR_INVALID_SIZE);
 data=(http_context_t){.write_ota=true,.expected=3};event.data_len=3;connection.status=302;assert(http_event(&event)==0&&app_bytes==0);connection.status=200;
 write_error=66;assert(http_event(&event)!=0&&data.error==66&&data.received==0);write_error=0;data.error=0;
 assert(http_event(&event)==0&&data.received==3&&app_bytes==3&&data.sha.bytes==3);
 data=(http_context_t){.write_ota=true,.expected=3};sha_error=7;assert(http_event(&event)!=0&&data.error==ESP_FAIL&&data.received==0);sha_error=0;
 event.user_data=NULL;assert(http_event(&event)==0);
 https_session_t a={0},b={0};
 success();assert(request(&a,"https://mirror.example/api/manifest",false)==0);assert(creates==1&&destroys==0&&a.client&&a.client->timeout==8000);
 success();assert(request(&a,"https://mirror.example/api/app",true)==0);assert(creates==1&&destroys==0&&a.client->timeout==60000);
 success();assert(request(&a,"https://other.example/api/app",true)==0);assert(creates==2&&destroys==1);
 plan[step_count++]=(Step){0,200,3,3,true,0};assert(request(&a,"https://other.example/redirect",false)==0);assert(!a.client&&destroys==2);
 int before=performs;failure(0,0);assert(request(&a,"https://mirror.example/new-failure",false)!=0);assert(performs==before+1&&!a.client);
 success();assert(request(&a,"https://mirror.example/seed",false)==0);
 before=performs;failure(0,0);success();assert(request(&a,"https://mirror.example/stale",false)==0);assert(performs==before+2&&a.client);
 before=performs;failure(1,0);assert(request(&a,"https://mirror.example/partial-app",true)!=0);assert(performs==before+1&&!a.client);
 success();assert(request(&a,"https://mirror.example/seed",false)==0);
 before=performs;failure(0,77);assert(request(&a,"https://mirror.example/validation-failure",true)==77);assert(performs==before+1&&!a.client);
 success();assert(request(&a,"https://mirror.example/seed",false)==0);
 plan[step_count++]=(Step){0,403,0,0,false,0};assert(request(&a,"https://mirror.example/forbidden",false)==0);assert(!a.client);
 success();assert(request(&a,"https://mirror.example/seed",false)==0);
 before=performs;assert(request(&a,"http://mirror.example/unsafe",false)==ESP_ERR_INVALID_ARG);assert(request(&a,"https://user@mirror.example/unsafe",false)==ESP_ERR_INVALID_ARG);assert(performs==before);
 setter_error=1;assert(request(&a,"https://mirror.example/setter-failure",false)!=0);assert(!a.client);setter_error=0;
 success();success();assert(request(&a,"https://mirror.example/a",false)==0);assert(request(&b,"https://mirror.example/b",false)==0);assert(a.client&&b.client&&a.client!=b.client);
 close_https(&a);assert(!a.client&&b.client);close_https(&b);close_https(&b);assert(creates==destroys&&next_step==step_count);
  success();http_context_t bulk={.memory_app=true,.expected=3};int bulk_status=0;int64_t bulk_length=-1;
  assert(perform_https(&a,"https://mirror.example/app",&bulk,&bulk_status,&bulk_length)==ESP_OK);
  assert(host_stream_calls==1&&bulk.received==3&&bulk_status==200&&bulk_length==3);close_https(&a);
 /* Both source failures survive cleanup, fallback and a later explicit check. */
 s_http_history=(ota_http_history_t){0};begin_http_operation(true);
 next_tls_error=ESP_ERR_ESP_TLS_CANNOT_RESOLVE_HOSTNAME;
 plan[step_count++]=(Step){ESP_ERR_HTTP_CONNECT,0,-1,0,false,0};
 assert(request(&a,"https://private-mirror.example/api/ota/hub-fw-1.2.29/FluxScope-Hub-web.bin",false)==ESP_ERR_HTTP_CONNECT);
 next_tls_error=0x801a;next_tls_code=-9984;next_tls_flags=8;next_redirect="https://release-assets.githubusercontent.com/file?signature=do-not-retain";
 plan[step_count++]=(Step){ESP_ERR_HTTP_CONNECT,302,-1,0,true,0};
 assert(request(&a,OTA_RELEASE_BASE "hub-fw-1.2.29/FluxScope-Hub-web.bin",false)==ESP_ERR_HTTP_CONNECT);
 assert(s_http_history.count==2);
 const ota_http_record_t *first=ota_history_at(&s_http_history,0),*last=ota_history_at(&s_http_history,1);
 assert(first->source==OTA_FROM_MIRROR&&first->destination==OTA_HOST_MIRROR&&first->cause==OTA_CAUSE_DNS&&first->tls_error==ESP_ERR_ESP_TLS_CANNOT_RESOLVE_HOSTNAME);
 assert(last->source==OTA_FROM_RELEASE&&last->destination==OTA_HOST_CDN&&last->cause==OTA_CAUSE_TLS&&last->http_status==302&&last->received==0&&last->redirects==1&&last->tls_code==-9984&&last->tls_flags==8);
 assert(first->operation==last->operation&&first->install&&last->sequence==first->sequence+1&&last->file==OTA_FILE_WEB);
 begin_http_operation(false);success();assert(request(&a,OTA_INDEX_URL,false)==0);close_https(&a);
 assert(s_http_history.count==3&&ota_history_at(&s_http_history,0)->cause==OTA_CAUSE_DNS);
 last=ota_history_at(&s_http_history,2);assert(!last->install&&last->operation==2&&last->cause==OTA_CAUSE_OK&&last->tls_error==0&&last->tls_code==0&&last->tls_flags==0&&last->expected==0);
 uint32_t successful_sequence=last->sequence;record_post_error(successful_sequence,ESP_ERR_INVALID_CRC,OTA_CAUSE_VERIFY);
 last=ota_history_at(&s_http_history,2);assert(last->result==ESP_OK&&last->post_error==ESP_ERR_INVALID_CRC&&last->cause==OTA_CAUSE_VERIFY);
 record_post_error(ota_history_at(&s_http_history,1)->sequence,ESP_ERR_INVALID_CRC,OTA_CAUSE_VERIFY);
 assert(ota_history_at(&s_http_history,1)->cause==OTA_CAUSE_TLS&&ota_history_at(&s_http_history,1)->post_error==0);
 http_context_t empty={0};
 assert(http_failure_cause(ESP_ERR_HTTP_CONNECT,302,ETIMEDOUT,0,0,0,&empty,-1)==OTA_CAUSE_TIMEOUT);
 assert(http_failure_cause(ESP_ERR_HTTP_READ_TIMEOUT,200,0,0,0,0,&empty,-1)==OTA_CAUSE_TIMEOUT);
 assert(http_failure_cause(ESP_ERR_HTTP_CONNECT,0,0,ESP_ERR_ESP_TLS_CONNECTION_TIMEOUT,0,0,&empty,-1)==OTA_CAUSE_TIMEOUT);
 assert(http_failure_cause(ESP_ERR_HTTP_CONNECT,0,ECONNREFUSED,0,0,0,&empty,-1)==OTA_CAUSE_CONNECT);
 assert(http_failure_cause(ESP_OK,503,0,0,0,0,&empty,0)==OTA_CAUSE_HTTP);
 assert(http_failure_cause(ESP_OK,200,0,0,0,0,&empty,3)==OTA_CAUSE_INCOMPLETE);
 assert(http_failure_cause(ESP_ERR_NO_MEM,0,0,0,0,0,&empty,-1)==OTA_CAUSE_MEMORY);
 empty.error=77;assert(http_failure_cause(77,200,0,0,0,0,&empty,-1)==OTA_CAUSE_PAYLOAD);
 assert(http_host_role("https://github.com.evil.example/path",OTA_HOST_MIRROR)==OTA_HOST_OTHER);
 assert(http_host_role("/relative?secret=do-not-retain",OTA_HOST_CDN)==OTA_HOST_CDN);
 assert(http_host_role("https://raw.githubusercontent.com/x",OTA_HOST_OTHER)==OTA_HOST_RAW);
  /* An SDK ERROR callback can be followed by SDK cleanup. Preserve its
   * numeric details and do not relabel a payload error as transport result. */
  http_context_t captured={.error=77};
  connection.socket_errno=ETIMEDOUT;connection.tls_error=0x801a;connection.tls_code=-9984;connection.tls_flags=8;
  event=(esp_http_client_event_t){.user_data=&captured,.client=&connection,.event_id=HTTP_EVENT_ERROR};
  assert(http_event(&event)==ESP_OK&&captured.tls_error==0x801a);
  connection.socket_errno=connection.tls_error=connection.tls_code=connection.tls_flags=0;
  record_http_request(OTA_INDEX_URL,&captured,&connection,ESP_FAIL,200,3,0,1,false);
  last=ota_history_at(&s_http_history,s_http_history.count-1);
  assert(last->result==ESP_FAIL&&last->post_error==77&&last->socket_errno==ETIMEDOUT&&last->tls_error==0x801a&&last->tls_code==-9984&&last->tls_flags==8);
 for(unsigned i=0;i<40;i++)ota_history_append(&s_http_history,(ota_http_record_t){.http_status=(int)i});
 assert(s_http_history.count==OTA_HTTP_HISTORY&&ota_history_at(&s_http_history,0)->http_status==24&&ota_history_at(&s_http_history,15)->http_status==39&&!ota_history_at(&s_http_history,16));
 for(unsigned i=1;i<s_http_history.count;i++)assert(ota_history_at(&s_http_history,i)->sequence==ota_history_at(&s_http_history,i-1)->sequence+1);
 assert(creates==destroys&&next_step==step_count);
 puts("PASS production OTA diagnostics: mirror DNS and GitHub redirected TLS failures retained across cleanup/fallback/new operation; no stale TLS on next success; timeout/refusal/HTTP/truncation/memory/payload causes; fixed role-only history bounded to latest 16 requests");
 puts("PASS production HTTPS session: same-origin reuse, timeout/context reset, redirect/origin isolation, bounded zero-byte reconnect, partial-data/validation no replay, status rejection cleanup, independent tasks and no leaks; production data callback bounds/write/hash error paths");
}
'''
with tempfile.TemporaryDirectory() as temp:
 root=Path(temp);c=root/'session.c';c.write_text(STUB.replace('/* HOST_HTTP_CONTEXT */',context_source)+stream_policy+'\nstatic int host_stream_calls;static int ota_stream_receive(esp_http_client_handle_t c,const ota_stream_policy_t *p){assert(p->context==c->user&&p->expected==c->user->expected&&p->deadline_us==s_transfer_deadline);host_stream_calls++;return esp_http_client_perform(c);}\n'+diagnostic_source+event_source+production+TEST,encoding='utf-8');exe=root/('test.exe' if os.name=='nt' else 'test')
 cmd=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))+['-std=gnu11','-Wall','-Werror','-Wno-unused-parameter','-Wno-unused-function','-Wno-unused-variable','-I',str(ROOT/'firmware/main'),str(c),'-o',str(exe)]
 subprocess.run(cmd,check=True,timeout=180);subprocess.run([str(exe)],check=True,timeout=30)
