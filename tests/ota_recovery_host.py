"""Production OTA transfer loops with deterministic HTTP/flash/clock fault injection.

This is a host state-machine test, not hardware TLS, flash endurance or a
replacement for the separate real signature/hash validation tests.
"""
import json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'firmware/main/ota.c').read_text(encoding='utf-8')
context=s[s.index('typedef struct {uint8_t *buffer;'):s.index('} http_context_t;')+len('} http_context_t;')]
fail=s[s.index('static __attribute__((noreturn)) void fail_update'):s.index('static void web_progress')]
flow=s[s.index('static bool transfer_retryable('):s.index('static void pending_watchdog(')]
STUB=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <setjmp.h>
#include "recovery_policy.h"
#include "ota_diagnostics.h"
typedef int esp_err_t,esp_ota_handle_t;
static void app_ota_reset_diagnostics(void){}
#include "web_ota_diag.h"
void web_ota_get_diagnostics(web_ota_diag_t *d){memset(d,0,sizeof(*d));strcpy(d->failed_stage,"write");strcpy(d->file,"fluxscope/index.html");d->sys_errno=28;d->spiffs_error=-10001;}
enum{ESP_OK,ESP_FAIL,ESP_ERR_NO_MEM,ESP_ERR_HTTP_CONNECT,ESP_ERR_HTTP_EAGAIN,ESP_ERR_HTTP_FETCH_HEADER,ESP_ERR_HTTP_INCOMPLETE_DATA,ESP_ERR_HTTP_READ_TIMEOUT,ESP_ERR_TIMEOUT,ESP_ERR_INVALID_CRC,ESP_ERR_INVALID_SIZE,ESP_ERR_INVALID_STATE};
typedef struct{size_t bytes;}mbedtls_sha256_context;
typedef struct{int dummy;}https_session_t;
typedef struct{int dummy;}esp_partition_t;
typedef struct{char version[32],project_name[32];}esp_app_desc_t;
typedef struct{char version[32],commit[41],tag[64],asset[64],sha256[65],web_sha[65];size_t size,web_size;}release_info_t;
/* CONTEXT */
#define FULL 50000
#define OTA_RELEASE_BASE "https://github.com/jimjury/FluxScope-Hub/releases/download/"
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
#define WIFI_PS_NONE 0
#define pdMS_TO_TICKS(x) (x)
#define ESP_LOGI(...) ((void)0)
static bool s_cancel,s_busy,s_restore_ps,s_last_retryable;
static int s_saved_ps;
static unsigned s_progress,s_request_budget,s_retry_count,s_retry_after_ms;
static int64_t clock_us=1000000,s_transfer_deadline;
static char s_latest_version[32],s_latest_commit[41],s_latest_tag[64],s_latest_asset[64],s_latest_sha[65],s_web_sha[65],s_release_base[256],s_source[32],s_fetch_error[160],s_mirror[192],phase[32];
static size_t s_latest_size,s_web_size,app_bytes;
static int app_begins,app_aborts,app_ends,boots,web_commits,requests,closes,next_step,step_count,web_error;
static bool fatal_tls,bad_web_hash,bad_app_hash,cancel_last,online;
static jmp_buf completed;
static flux_ota_gate_t gate;
static int64_t esp_timer_get_time(void){return clock_us;}
static unsigned esp_random(void){return 0;}
static void vTaskDelay(unsigned ticks){clock_us+=(int64_t)ticks*1000;}
static void vTaskDelete(void *unused){longjmp(completed,2);}
static void esp_restart(void){longjmp(completed,1);}
static void close_https(https_session_t *session){closes++;}
static void restore_wifi_ps(void){s_restore_ps=false;}
static void set_state(const char *p,const char *message){snprintf(phase,sizeof(phase),"%s",p);}
static void begin_http_operation(bool install){}
static bool wifi_and_clock_ready(void){return online;}
static bool ota_layout_ready(const esp_partition_t **out){static esp_partition_t partition;if(out)*out=&partition;return true;}
static int esp_wifi_get_ps(int *ps){*ps=1;return ESP_OK;}
static int esp_wifi_set_ps(int ps){return ESP_OK;}
static void log_ota_memory(const char *stage){}
static void *heap_caps_malloc(size_t n,int flags){return malloc(n);}
static size_t host_strlcpy(char *dst,const char *src,size_t n){size_t len=strlen(src);if(n)snprintf(dst,n,"%s",src);return len;}
#define strlcpy host_strlcpy
static const char *esp_err_to_name(int e){return "injected";}
static void record_post_error(unsigned seq,int e,int cause){}
static void web_progress(size_t n,size_t total){}
static int web_ota_prepare_memory(const char *v,const char *c,const uint8_t *p,size_t n,void(*cb)(size_t,size_t)){if(web_error)return web_error;assert(n==FULL);web_commits++;return ESP_OK;}
static int mbedtls_sha256(const uint8_t *p,size_t n,uint8_t *hash,int is224){memset(hash,bad_web_hash?1:0,32);return 0;}
static void mbedtls_sha256_init(mbedtls_sha256_context *sha){sha->bytes=0;}
static int mbedtls_sha256_starts(mbedtls_sha256_context *sha,int is224){assert(sha->bytes==0);return 0;}
static int mbedtls_sha256_update(mbedtls_sha256_context *sha,const void *p,size_t n){sha->bytes+=n;return 0;}
static int mbedtls_sha256_finish(mbedtls_sha256_context *sha,uint8_t *hash){assert(sha->bytes==FULL);memset(hash,bad_app_hash?1:0,32);return 0;}
static void mbedtls_sha256_free(mbedtls_sha256_context *sha){}
static int esp_ota_begin(const esp_partition_t *p,size_t n,int *handle){assert(n==FULL);*handle=++app_begins;app_bytes=0;return ESP_OK;}
static int esp_ota_abort(int handle){assert(handle==app_begins);app_aborts++;return 0;}
static int esp_ota_end(int handle){assert(handle==app_begins&&app_bytes==FULL);app_ends++;return 0;}
static int esp_ota_get_partition_description(const esp_partition_t *p,esp_app_desc_t *out){snprintf(out->version,sizeof(out->version),"1.2.31");snprintf(out->project_name,sizeof(out->project_name),"fluxscope_hub");return 0;}
static int esp_ota_set_boot_partition(const esp_partition_t *p){boots++;return 0;}
static int app_ota_prepare_memory(const esp_partition_t *p,const uint8_t *data,size_t n,const uint8_t expected[32],bool(*cancelled)(void),void(*progress)(size_t,size_t),int *h){assert(!cancelled()&&n==FULL);int e=esp_ota_begin(p,n,h);if(e)return e;app_bytes=n;return ESP_OK;}
static bool enter_commit(void){return flux_ota_commit(&gate);}
typedef struct{bool app;size_t bytes;int status,error;unsigned retry_after;}Step;
static Step steps[16];
static esp_err_t perform_https(https_session_t *session,const char *url,http_context_t *ctx,int *status,int64_t *length){
 assert(next_step<step_count&&ctx->budget&&*ctx->budget);--*ctx->budget;requests++;
 Step step=steps[next_step++];assert(ctx->memory_app==step.app&&!ctx->write_ota);assert(ctx->received==0&&ctx->error==ESP_OK);
 *status=step.status;*length=FULL;ctx->fatal_tls=fatal_tls;ctx->retry_after_ms=step.retry_after;
 assert(app_begins==0&&app_bytes==0);memset(ctx->buffer,0,step.bytes);
 ctx->received=step.bytes;
 if(cancel_last&&step.app&&step.bytes==FULL){s_cancel=true;flux_ota_cancel(&gate);}
 return step.error;
}
'''
TEST=r'''
static void reset(void){
 s_cancel=s_busy=s_restore_ps=s_last_retryable=false;fatal_tls=bad_web_hash=bad_app_hash=cancel_last=false;online=true;
 app_begins=app_aborts=app_ends=boots=web_commits=requests=closes=next_step=step_count=web_error=0;app_bytes=0;clock_us=1000000;gate=(flux_ota_gate_t){0};
 strcpy(s_latest_version,"1.2.31");memset(s_latest_commit,'a',40);s_latest_commit[40]=0;strcpy(s_latest_tag,"hub-fw-1.2.31");strcpy(s_latest_asset,"FluxScope-Hub-rndis-ota.bin");
 memset(s_latest_sha,'0',64);s_latest_sha[64]=0;memcpy(s_web_sha,s_latest_sha,65);s_latest_size=s_web_size=FULL;
 strcpy(s_release_base,"https://mirror.invalid/api/ota/");strcpy(s_mirror,"https://mirror.invalid");strcpy(s_source,"云端镜像");s_fetch_error[0]=0;
}
static void step(bool app,size_t bytes,int status,int error){steps[step_count++]=(Step){app,bytes,status,error,0};}
static int run(void){int result=setjmp(completed);if(!result)update_task(NULL);return result;}
int main(void){
 size_t cuts[]={0,20003,FULL/2,FULL-1};
 for(unsigned i=0;i<4;i++)for(unsigned app=0;app<2;app++){
  reset();if(app)step(false,FULL,200,ESP_OK);step(app,cuts[i],200,ESP_ERR_HTTP_INCOMPLETE_DATA);step(app,FULL,200,ESP_OK);if(!app)step(true,FULL,200,ESP_OK);
  assert(run()==1&&boots==1&&app_ends==1&&web_commits==1&&requests==3);assert(app_begins==1&&app_aborts==0);assert(clock_us>=3000000&&!s_restore_ps);
 }
 reset();for(int i=0;i<4;i++)step(false,0,0,ESP_ERR_HTTP_CONNECT);assert(run()==2&&requests==4&&!boots&&!web_commits&&strstr(s_release_base,"github.com"));
 reset();step(false,FULL,200,0);for(int i=0;i<4;i++)step(true,0,0,ESP_ERR_HTTP_CONNECT);assert(run()==2&&requests==5&&app_begins==0&&app_aborts==0&&web_commits==1&&!boots);
 reset();step(false,0,429,ESP_OK);steps[0].retry_after=60000;step(false,FULL,200,0);step(true,FULL,200,0);assert(run()==1&&clock_us>=61000000);
 reset();fatal_tls=true;step(false,0,0,ESP_ERR_HTTP_CONNECT);assert(run()==2&&requests==1&&!boots);
 reset();bad_web_hash=true;step(false,FULL,200,0);assert(run()==2&&requests==1&&!web_commits&&!boots);
 reset();bad_app_hash=true;step(false,FULL,200,0);step(true,FULL,200,0);assert(run()==2&&!app_begins&&!app_aborts&&!app_ends&&!boots);
 reset();web_error=ESP_FAIL;step(false,FULL,200,0);assert(run()==2&&requests==1&&!app_begins&&!boots);assert(strstr(s_fetch_error,"write fluxscope/index.html")&&strstr(s_fetch_error,"SPIFFS=-10001"));
 reset();cancel_last=true;step(false,FULL,200,0);step(true,FULL,200,0);assert(run()==2&&!strcmp(phase,"cancelled")&&!app_begins&&!app_aborts&&!app_ends&&!boots);
 assert(flux_retry_after_ms("120")==60000&&flux_retry_after_ms("999999999999999999999")==60000&&flux_retry_after_ms("17")==17000&&!flux_retry_after_ms("-1")&&!flux_retry_after_ms("Wed, 1 Jan"));
 puts("PASS production OTA loops: web/app cuts at 0,20003,50%,last byte; download retries before any erase; shared 3+1 request limit; one web commit; bounded Retry-After; TLS/hash/storage/cancel fail closed without boot activation");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp);(p/'esp_err.h').write_text('#pragma once\ntypedef int esp_err_t;\n');c=p/'recovery.c';c.write_text(STUB.replace('/* CONTEXT */',context)+fail+flow+TEST,encoding='utf-8');exe=p/('test.exe' if os.name=='nt' else 'test')
    cc=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
    subprocess.run(cc+['-std=gnu11','-Wall','-Werror','-Wno-unused-function','-Wno-unused-variable','-Wno-unused-parameter','-I',str(p),'-I',str(ROOT/'firmware/main'),str(c),'-o',str(exe)],check=True,timeout=180)
    subprocess.run([str(exe)],check=True,timeout=30)
