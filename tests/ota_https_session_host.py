"""Compile the production session helper; inject HTTP SDK outcomes, never a live device.
Tests lifecycle and replay boundaries, not physical TLS throughput.
"""
import json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'firmware/main/ota.c').read_text(encoding='utf-8')
production=source[source.index('typedef struct {esp_http_client_handle_t client;'):source.index('static bool get_asset(')]
event_source=source[source.index('static esp_err_t http_event('):source.index('/* One session belongs')]
STUB=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_INVALID_ARG 2
#define ESP_ERR_NO_MEM 3
#define ESP_LOGI(...) ((void)0)
typedef struct {size_t bytes;} mbedtls_sha256_context;
typedef struct {size_t received,expected,capacity;int64_t write_us,max_write_us,hash_us;uint8_t *buffer;int handle,error;bool redirected,write_ota,memory_web;mbedtls_sha256_context sha;} http_context_t;
static unsigned s_progress;static size_t app_bytes;static int write_error,sha_error;
static int esp_ota_write(int h,const void *p,size_t n){if(write_error)return write_error;app_bytes+=n;return 0;}
static int mbedtls_sha256_update(mbedtls_sha256_context *s,const uint8_t *p,size_t n){s->bytes+=n;return sha_error;}
typedef struct Client {http_context_t *user;int timeout,status;int64_t length;bool alive;} *esp_http_client_handle_t;
typedef struct {const char *url;void *event_handler,*user_data,*crt_bundle_attach;int timeout_ms,buffer_size;bool disable_auto_redirect,keep_alive_enable;} esp_http_client_config_t;
static void *esp_crt_bundle_attach;
#define HTTP_EVENT_ON_DATA 1
#define HTTP_EVENT_REDIRECT 2
#define ESP_ERR_INVALID_SIZE 9
typedef struct {void *user_data;int event_id,data_len;void *data;esp_http_client_handle_t client;} esp_http_client_event_t;
static int creates,destroys,performs,urls,timeouts;static int setter_error;
typedef struct {int error,status;int64_t length;size_t bytes;bool redirected;int context_error;} Step;
static Step plan[32];static int next_step,step_count;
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
 c->status=s.status;c->length=s.length;c->user->received+=s.bytes;c->user->redirected=s.redirected;c->user->error=s.context_error;return s.error;
}
static int esp_http_client_get_status_code(esp_http_client_handle_t c){assert(c->alive);return c->status;}
static int64_t esp_http_client_get_content_length(esp_http_client_handle_t c){assert(c->alive);return c->length;}
static void success(void){plan[step_count++]=(Step){0,200,3,3,false,0};}
static void failure(size_t bytes,int context_error){plan[step_count++]=(Step){-1,200,3,bytes,false,context_error};}
'''
TEST=r'''
static int request(https_session_t *s,const char *url,bool app){http_context_t c={.write_ota=app};int st;int64_t n;int err=perform_https(s,url,&c,&st,&n);if(s->client)assert(!s->client->user);return err;}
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
 puts("PASS production HTTPS session: same-origin reuse, timeout/context reset, redirect/origin isolation, bounded zero-byte reconnect, partial-data/validation no replay, status rejection cleanup, independent tasks and no leaks; production data callback bounds/write/hash error paths");
}
'''
with tempfile.TemporaryDirectory() as temp:
 root=Path(temp);c=root/'session.c';c.write_text(STUB+event_source+production+TEST,encoding='utf-8');exe=root/('test.exe' if os.name=='nt' else 'test')
 cmd=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))+['-std=gnu11','-Wall','-Werror','-Wno-unused-parameter','-Wno-unused-function','-Wno-unused-variable',str(c),'-o',str(exe)]
 subprocess.run(cmd,check=True,timeout=180);subprocess.run([str(exe)],check=True,timeout=30)
