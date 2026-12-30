#include "ota.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "esp_http_client.h"
#include "esp_tls_errors.h"
#include "ota_diagnostics.h"
#include <errno.h>
#include <strings.h>
#include "esp_crt_bundle.h"
#include "esp_ota_ops.h"
#include "esp_app_desc.h"
#include "esp_partition.h"
#include "esp_flash.h"
#include "mbedtls/sha256.h"
#include "mbedtls/pk.h"
#include "web_ota.h"
#include "app_ota.h"
#include "ota_stream.h"
#include "esp_spiffs.h"
#include "esp_timer.h"
#include "esp_heap_caps.h"
#include <unistd.h>
extern const unsigned char ota_trust_pem_start[] asm("_binary_ota_trust_pem_start");
extern const unsigned char ota_trust_pem_end[] asm("_binary_ota_trust_pem_end");
#ifndef HUB_VERSION
#define HUB_VERSION "0.0.0"
#endif
#ifndef HUB_BUILD_SHA
#define HUB_BUILD_SHA "local-build"
#endif
#define OTA_INDEX_URL "https://raw.githubusercontent.com/jimjury/FluxScope-Hub/esp32-ota-stable/firmware-release.txt"
#define OTA_RELEASE_BASE "https://github.com/jimjury/FluxScope-Hub/releases/download/"
#define OTA_LAYOUT_ID "fluxscope-s3-16m-ota3m-web9m-v1"
#define OTA_MANIFEST_MAX 8192
#define OTA_TASK_STACK 16384
#include "recovery_policy.h"
#include "esp_random.h"
static unsigned s_request_budget;
static volatile bool s_cancel;
static flux_ota_gate_t s_commit_gate;
static portMUX_TYPE s_commit_lock=portMUX_INITIALIZER_UNLOCKED;
static bool enter_commit(void){taskENTER_CRITICAL(&s_commit_lock);bool allowed=flux_ota_commit(&s_commit_gate);taskEXIT_CRITICAL(&s_commit_lock);return allowed;}
static int64_t s_transfer_deadline;
static bool s_last_retryable,s_direct_check;
static unsigned s_retry_count,s_retry_after_ms;
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
#define OTA_PROFILE "rndis"
#define OTA_ASSET "FluxScope-Hub-rndis-ota.bin"
#else
#define OTA_PROFILE "ncm"
#define OTA_ASSET "FluxScope-Hub-ncm-ota.bin"
#endif
static const char *TAG="flux_ota";
static volatile bool s_busy=false,s_pending_verify=false;
static volatile unsigned s_progress=0;
static char s_phase[24]="idle",s_error[160]="";
static char s_latest_version[32]="",s_latest_commit[41]="",s_latest_tag[64]="",s_latest_asset[64]="",s_latest_sha[65]="";
static char s_mirror[192]="",s_release_base[256]=OTA_RELEASE_BASE,s_source[24]="",s_fetch_error[160]="";
void flux_ota_set_mirror(const char *origin){if(!flux_ota_busy())strlcpy(s_mirror,origin?origin:"",sizeof(s_mirror));}
static size_t s_latest_size=0,s_web_size=0;
static char s_web_sha[65];static int64_t checked_at;
static int64_t s_phase_started;
static wifi_ps_type_t s_saved_ps;static bool s_restore_ps;
typedef struct {uint8_t *buffer;size_t capacity,received,expected;esp_ota_handle_t handle;bool write_ota,memory_web,memory_app,redirected,response_seen,fatal_tls;unsigned redirects,retry_after_ms;unsigned *budget;uint32_t trace_sequence;ota_host_t destination;int64_t write_us,max_write_us,hash_us;int socket_error,tls_error,tls_code,tls_flags;esp_err_t error;mbedtls_sha256_context sha;} http_context_t;
typedef struct {char version[32],commit[41],tag[64],asset[64],sha256[65],web_sha[65];size_t size,web_size;} release_info_t;
static void set_state(const char *phase,const char *error){s_phase_started=esp_timer_get_time();strlcpy(s_phase,phase?phase:"idle",sizeof(s_phase));strlcpy(s_error,error?error:"",sizeof(s_error));}
static void restore_wifi_ps(void){if(s_restore_ps){esp_wifi_set_ps(s_saved_ps);s_restore_ps=false;}}
static bool hex_string(const char *s,size_t n){if(!s||strlen(s)!=n)return false;for(size_t i=0;i<n;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return false;return true;}
static bool valid_tag(const char *s){if(!s||!*s||strlen(s)>=64||strstr(s,".."))return false;for(const char *p=s;*p;p++)if(!((*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||(*p>='0'&&*p<='9')||*p=='-'||*p=='.'))return false;return !strncmp(s,"hub-",4)||*s=='v';}
static int version_compare(const char *a,const char *b){unsigned aa=0,ab=0,ac=0,ba=0,bb=0,bc=0;char extra;if(!a||!b||sscanf(a,"%u.%u.%u%c",&aa,&ab,&ac,&extra)!=3||sscanf(b,"%u.%u.%u%c",&ba,&bb,&bc,&extra)!=3)return -2;if(aa!=ba)return aa>ba?1:-1;if(ab!=bb)return ab>bb?1:-1;if(ac!=bc)return ac>bc?1:-1;return 0;}
static bool wifi_and_clock_ready(void){wifi_ap_record_t ap;return esp_wifi_sta_get_ap_info(&ap)==ESP_OK&&time(NULL)>1700000000;}
/* OTA HTTP diagnostics begin: host tests compile this production code. */
static ota_http_history_t s_http_history;
static portMUX_TYPE s_http_lock=portMUX_INITIALIZER_UNLOCKED;
static void begin_http_operation(bool install){taskENTER_CRITICAL(&s_http_lock);ota_history_begin(&s_http_history,install);taskEXIT_CRITICAL(&s_http_lock);}
static ota_source_t http_source_role(const char *url){return !strncmp(url,OTA_RELEASE_BASE,strlen(OTA_RELEASE_BASE))||!strncmp(url,OTA_INDEX_URL,strlen(OTA_INDEX_URL))?OTA_FROM_RELEASE:OTA_FROM_MIRROR;}
static ota_host_t http_host_role(const char *url,ota_host_t fallback){
 if(!url||!strncmp(url,"/",1))return fallback;
 if(!strncmp(url,"https://github.com/",strlen("https://github.com/")))return OTA_HOST_GITHUB;
 if(!strncmp(url,"https://raw.githubusercontent.com/",strlen("https://raw.githubusercontent.com/")))return OTA_HOST_RAW;
 if(!strncmp(url,"https://release-assets.githubusercontent.com/",strlen("https://release-assets.githubusercontent.com/"))||!strncmp(url,"https://objects.githubusercontent.com/",strlen("https://objects.githubusercontent.com/")))return OTA_HOST_CDN;
 return OTA_HOST_OTHER;
}
static ota_file_t http_file_role(const char *url){
 if(strstr(url,"/firmware-release.txt"))return OTA_FILE_INDEX;
 if(strstr(url,"/ota-manifest.json"))return OTA_FILE_MANIFEST;
 if(strstr(url,"/ota-manifest.sig"))return OTA_FILE_SIGNATURE;
 if(strstr(url,"/FluxScope-Hub-web.bin"))return OTA_FILE_WEB;
 if(strstr(url,"-ota.bin"))return OTA_FILE_APP;
 return OTA_FILE_OTHER;
}
static ota_cause_t http_failure_cause(esp_err_t result,int status,int socket_error,int tls_error,int tls_code,int flags,const http_context_t *ctx,int64_t length){
 if(result==ESP_ERR_NO_MEM)return OTA_CAUSE_MEMORY;
 if(ctx->error!=ESP_OK)return OTA_CAUSE_PAYLOAD;
 if(result==ESP_OK){if(status!=200)return OTA_CAUSE_HTTP;return length>=0&&(size_t)length!=ctx->received?OTA_CAUSE_INCOMPLETE:OTA_CAUSE_OK;}
 if(tls_error==ESP_ERR_ESP_TLS_CANNOT_RESOLVE_HOSTNAME)return OTA_CAUSE_DNS;
 if(result==ESP_ERR_TIMEOUT||result==ESP_ERR_HTTP_READ_TIMEOUT||socket_error==ETIMEDOUT||tls_error==ESP_ERR_ESP_TLS_CONNECTION_TIMEOUT||tls_error==ESP_ERR_ESP_TLS_SERVER_HANDSHAKE_TIMEOUT)return OTA_CAUSE_TIMEOUT;
 if(tls_code||flags||tls_error>=ESP_ERR_MBEDTLS_CERT_PARTLY_OK)return OTA_CAUSE_TLS;
 if(result==ESP_ERR_HTTP_CONNECT||tls_error==ESP_ERR_ESP_TLS_FAILED_CONNECT_TO_HOST||tls_error==ESP_ERR_ESP_TLS_CANNOT_CREATE_SOCKET)return OTA_CAUSE_CONNECT;
 return OTA_CAUSE_OTHER;
}
static uint32_t record_http_request(const char *url,http_context_t *ctx,esp_http_client_handle_t client,esp_err_t result,int status,int64_t length,int64_t started,unsigned attempt,bool reused){
 /* Read SDK errors before cleanup or another request clears the transport. */
 int tls_code=0,tls_flags=0,socket_error=client?esp_http_client_get_errno(client):0;
 int tls_error=client?esp_http_client_get_and_clear_last_tls_error(client,&tls_code,&tls_flags):0;
 if(!socket_error)socket_error=ctx->socket_error;
 if(!tls_error&&!tls_code&&!tls_flags){tls_error=ctx->tls_error;tls_code=ctx->tls_code;tls_flags=ctx->tls_flags;}
 ctx->fatal_tls=tls_flags!=0||tls_error>=ESP_ERR_MBEDTLS_CERT_PARTLY_OK;
 ota_file_t file=http_file_role(url);
 ota_http_record_t record={.elapsed_ms=(uint32_t)((esp_timer_get_time()-started)/1000),.result=result,.http_status=status,.socket_errno=socket_error,.tls_error=tls_error,.tls_code=tls_code,.tls_flags=tls_flags,.content_length=length,.received=ctx->received,.expected=file==OTA_FILE_WEB||file==OTA_FILE_APP?ctx->expected:0,.source=http_source_role(url),.file=file,.destination=ctx->destination,.attempt=attempt,.redirects=ctx->redirects,.reused=reused,.internal_free=heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT),.internal_largest=heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT)};
  record.post_error=ctx->error;
  record.cause=http_failure_cause(result,status,socket_error,tls_error,tls_code,tls_flags,ctx,length);
 record.started_ms=started/1000;
 record.response_seen=ctx->response_seen;
 taskENTER_CRITICAL(&s_http_lock);uint32_t sequence=ota_history_append(&s_http_history,record);taskEXIT_CRITICAL(&s_http_lock);
 ESP_LOGI(TAG,"OTA_TRACE seq=%u source=%s file=%s attempt=%u reused=%d status=%d result=%d cause=%s errno=%d tls=%d code=%d flags=%d redirects=%u destination=%s bytes=%u",(unsigned)sequence,ota_source_name(record.source),ota_file_name(file),attempt,reused,status,result,ota_cause_name(record.cause),socket_error,tls_error,tls_code,tls_flags,ctx->redirects,ota_host_name(ctx->destination),(unsigned)ctx->received);
 return sequence;
}
static void record_post_error(uint32_t sequence,esp_err_t error,ota_cause_t cause){
 if(!sequence||error==ESP_OK)return;
 taskENTER_CRITICAL(&s_http_lock);
 for(unsigned i=0;i<s_http_history.count;i++){
  ota_http_record_t *record=&s_http_history.records[i];
  if(record->sequence==sequence&&record->result==ESP_OK&&record->http_status==200){record->post_error=error;if(record->cause==OTA_CAUSE_OK)record->cause=cause;break;}
 }
 taskEXIT_CRITICAL(&s_http_lock);
 ESP_LOGI(TAG,"OTA_TRACE_POST seq=%u result=%d cause=%s",(unsigned)sequence,error,ota_cause_name(cause));
}
/* OTA HTTP diagnostics end */
static void add_http_diagnostics(cJSON *json){
 cJSON *diag=cJSON_AddObjectToObject(json,"ota_http");if(!diag)return;
 cJSON_AddNumberToObject(diag,"schema",1);cJSON_AddStringToObject(diag,"firmware_version",HUB_VERSION);cJSON_AddStringToObject(diag,"firmware_commit",HUB_BUILD_SHA);cJSON_AddStringToObject(diag,"current_target_version",s_latest_version);cJSON_AddStringToObject(diag,"current_target_commit",s_latest_commit);cJSON_AddStringToObject(diag,"timebase","boot-monotonic-ms");
 if(flux_ota_busy()){cJSON_AddBoolToObject(diag,"available",false);cJSON_AddBoolToObject(diag,"busy",true);return;}
 ota_http_history_t *snapshot=heap_caps_malloc(sizeof(*snapshot),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
 if(!snapshot){cJSON_AddBoolToObject(diag,"available",false);return;}
 taskENTER_CRITICAL(&s_http_lock);*snapshot=s_http_history;taskEXIT_CRITICAL(&s_http_lock);
 cJSON_AddBoolToObject(diag,"available",true);cJSON_AddNumberToObject(diag,"capacity",OTA_HTTP_HISTORY);cJSON_AddNumberToObject(diag,"operation",snapshot->operation);cJSON_AddNumberToObject(diag,"total_requests",snapshot->sequence);
 cJSON *records=cJSON_AddArrayToObject(diag,"requests");
 if(records)for(unsigned i=0;i<snapshot->count;i++){
  const ota_http_record_t *r=ota_history_at(snapshot,i);cJSON *item=cJSON_CreateObject();if(!item)break;
  cJSON_AddNumberToObject(item,"sequence",r->sequence);cJSON_AddNumberToObject(item,"operation",r->operation);cJSON_AddStringToObject(item,"action",r->install?"install":"check");
  cJSON_AddNumberToObject(item,"started_ms",(double)r->started_ms);
  cJSON_AddStringToObject(item,"source",ota_source_name(r->source));cJSON_AddStringToObject(item,"file",ota_file_name(r->file));cJSON_AddStringToObject(item,"destination",ota_host_name(r->destination));cJSON_AddStringToObject(item,"cause",ota_cause_name(r->cause));
  cJSON_AddNumberToObject(item,"attempt",r->attempt);cJSON_AddBoolToObject(item,"reused",r->reused);cJSON_AddNumberToObject(item,"redirects",r->redirects);cJSON_AddNumberToObject(item,"http_status",r->http_status);
  cJSON_AddBoolToObject(item,"response_seen",r->response_seen);
  cJSON_AddNumberToObject(item,"error",r->post_error?r->post_error:r->result);cJSON_AddNumberToObject(item,"transport_error",r->result);cJSON_AddNumberToObject(item,"post_error",r->post_error);cJSON_AddStringToObject(item,"error_name",esp_err_to_name(r->post_error?r->post_error:r->result));cJSON_AddNumberToObject(item,"socket_errno",r->socket_errno);cJSON_AddNumberToObject(item,"tls_error",r->tls_error);cJSON_AddNumberToObject(item,"tls_code",r->tls_code);cJSON_AddNumberToObject(item,"tls_flags",r->tls_flags);
  cJSON_AddNumberToObject(item,"received_bytes",r->received);cJSON_AddNumberToObject(item,"expected_bytes",r->expected);cJSON_AddNumberToObject(item,"content_length",(double)r->content_length);cJSON_AddNumberToObject(item,"elapsed_ms",r->elapsed_ms);cJSON_AddNumberToObject(item,"internal_free_after",r->internal_free);cJSON_AddNumberToObject(item,"internal_largest_after",r->internal_largest);
  cJSON_AddItemToArray(records,item);
 }
 free(snapshot);
}
static esp_err_t http_event(esp_http_client_event_t *event){
 http_context_t *ctx=(http_context_t*)event->user_data;if(!ctx)return ESP_OK;
 if(event->event_id==HTTP_EVENT_ERROR){
  int code=0,flags=0,socket_error=esp_http_client_get_errno(event->client);
  int tls_error=esp_http_client_get_and_clear_last_tls_error(event->client,&code,&flags);
  if(socket_error)ctx->socket_error=socket_error;
  if(tls_error||code||flags){ctx->tls_error=tls_error;ctx->tls_code=code;ctx->tls_flags=flags;}
  return ESP_OK;
 }
 if(event->event_id==HTTP_EVENT_REDIRECT){ctx->redirected=true;return ESP_OK;}
 if(event->event_id==HTTP_EVENT_ON_HEADER){ctx->response_seen=true;if(event->header_key&&!strcasecmp(event->header_key,"Retry-After"))ctx->retry_after_ms=flux_retry_after_ms(event->header_value);}
 if(event->event_id==HTTP_EVENT_ON_HEADER&&event->header_key&&!strcasecmp(event->header_key,"Location")&&event->header_value){
  int status=esp_http_client_get_status_code(event->client);
  if(status>=300&&status<400){ctx->redirected=true;if(ctx->redirects<255)ctx->redirects++;ctx->destination=http_host_role(event->header_value,ctx->destination);}
  return ESP_OK;
 }
 if((ctx->write_ota||ctx->memory_web||ctx->memory_app)&&(s_cancel||(s_transfer_deadline&&esp_timer_get_time()>s_transfer_deadline))){ctx->error=s_cancel?ESP_ERR_INVALID_STATE:ESP_ERR_TIMEOUT;return ESP_FAIL;}
 if(event->event_id!=HTTP_EVENT_ON_DATA)return ESP_OK;
 if(esp_http_client_get_status_code(event->client)!=200||event->data_len<=0)return ESP_OK;
 if(ctx->received+(size_t)event->data_len>ctx->expected){ctx->error=ESP_ERR_INVALID_SIZE;return ESP_FAIL;}
 if(ctx->write_ota){int64_t write_started=esp_timer_get_time();esp_err_t err=esp_ota_write(ctx->handle,event->data,event->data_len);int64_t elapsed=esp_timer_get_time()-write_started;ctx->write_us+=elapsed;if(elapsed>ctx->max_write_us)ctx->max_write_us=elapsed;if(err!=ESP_OK){ctx->error=err;return ESP_FAIL;}int64_t hash_started=esp_timer_get_time();int hashed=mbedtls_sha256_update(&ctx->sha,event->data,(size_t)event->data_len);ctx->hash_us+=esp_timer_get_time()-hash_started;if(hashed!=0){ctx->error=ESP_FAIL;return ESP_FAIL;}ctx->received+=(size_t)event->data_len;s_progress=ctx->expected?(unsigned)(ctx->received*100/ctx->expected):0;}
 else{if(!ctx->buffer||ctx->received+(size_t)event->data_len>=ctx->capacity){ctx->error=ESP_ERR_INVALID_SIZE;return ESP_FAIL;}memcpy(ctx->buffer+ctx->received,event->data,(size_t)event->data_len);ctx->received+=(size_t)event->data_len;ctx->buffer[ctx->received]=0;if(ctx->memory_web||ctx->memory_app)s_progress=(unsigned)(ctx->received*100/ctx->expected);}
 return ESP_OK;
}
/* One session belongs to one check/update task. Never retain a caller's
 * stack context, cross an origin, or replay a partly consumed response. */
typedef struct {esp_http_client_handle_t client;char origin[256];} https_session_t;
static void close_https(https_session_t *session){
 if(session->client){esp_http_client_cleanup(session->client);session->client=NULL;}
 session->origin[0]=0;
}
static bool https_origin(const char *url,char *out,size_t capacity){
 if(!url||strncmp(url,"https://",8))return false;
 const char *end=strpbrk(url+8,"/?#");size_t n=end?(size_t)(end-url):strlen(url);
 if(n<=8||n>=capacity)return false;
 for(size_t i=8;i<n;i++)if((unsigned char)url[i]<=32||url[i]=='@'||url[i]=='\\')return false;
 memcpy(out,url,n);out[n]=0;return true;
}
static bool stream_cancelled(void *context){(void)context;return s_cancel;}
static esp_err_t stream_error(void *context){return ((http_context_t*)context)->error;}
static size_t stream_received(void *context){return ((http_context_t*)context)->received;}
static esp_err_t perform_https(https_session_t *session,const char *url,http_context_t *ctx,int *status,int64_t *content_length){
 char origin[256];if(!https_origin(url,origin,sizeof(origin)))return ESP_ERR_INVALID_ARG;
 if(session->client&&strcmp(origin,session->origin))close_https(session);
 int timeout=ctx->write_ota||ctx->memory_web||ctx->memory_app?60000:8000;
 bool reused=session->client!=NULL;
 for(int attempt=0;attempt<2;attempt++){
   ctx->destination=http_source_role(url)==OTA_FROM_MIRROR?OTA_HOST_MIRROR:http_host_role(url,OTA_HOST_OTHER);ctx->redirects=0;ctx->response_seen=false;
  if(!session->client){
   esp_http_client_config_t config={.url=url,.event_handler=http_event,.user_data=ctx,.crt_bundle_attach=esp_crt_bundle_attach,.timeout_ms=timeout,.buffer_size=4096,.disable_auto_redirect=false,.keep_alive_enable=true};
    session->client=esp_http_client_init(&config);if(!session->client){record_http_request(url,ctx,NULL,ESP_ERR_NO_MEM,0,-1,esp_timer_get_time(),(unsigned)attempt+1,reused);return ESP_ERR_NO_MEM;}
   strlcpy(session->origin,origin,sizeof(session->origin));
   }else{
    if(esp_http_client_set_url(session->client,url)!=ESP_OK||esp_http_client_set_user_data(session->client,ctx)!=ESP_OK||esp_http_client_set_timeout_ms(session->client,timeout)!=ESP_OK){record_http_request(url,ctx,session->client,ESP_FAIL,0,-1,esp_timer_get_time(),(unsigned)attempt+1,reused);close_https(session);return ESP_FAIL;}
  }
   esp_http_client_get_and_clear_last_tls_error(session->client,NULL,NULL);
  esp_http_client_set_header(session->client,"User-Agent","FluxScope-ESP32-OTA");esp_http_client_set_header(session->client,"Cache-Control","no-cache");
  if(ctx->budget){if(!*ctx->budget){close_https(session);return ESP_ERR_TIMEOUT;}--*ctx->budget;}
   int64_t started=esp_timer_get_time();
   ota_stream_policy_t policy={.context=ctx,.cancelled=stream_cancelled,.error=stream_error,.received=stream_received,.expected=ctx->expected,.deadline_us=s_transfer_deadline};
   esp_err_t err=ctx->memory_web||ctx->memory_app?ota_stream_receive(session->client,&policy):esp_http_client_perform(session->client);
  int response=esp_http_client_get_status_code(session->client);int64_t length=esp_http_client_get_content_length(session->client);
  if(status)*status=response;
  if(content_length)*content_length=length;
   ctx->trace_sequence=record_http_request(url,ctx,session->client,err,response,length,started,(unsigned)attempt+1,reused);
   if(ctx->error!=ESP_OK)err=ctx->error;
  /* Release stack context even on successful keep-alive requests. */
  if(esp_http_client_set_user_data(session->client,NULL)!=ESP_OK)close_https(session);
  ESP_LOGI(TAG,"OTA_HTTP result=%d status=%d bytes=%u reused=%d elapsed_ms=%lld",err,response,(unsigned)ctx->received,reused,(long long)((esp_timer_get_time()-started)/1000));
  if(ctx->write_ota)ESP_LOGI(TAG,"OTA_APP_IO write_ms=%lld max_write_ms=%lld hash_ms=%lld",(long long)(ctx->write_us/1000),(long long)(ctx->max_write_us/1000),(long long)(ctx->hash_us/1000));
  bool stale=reused&&attempt==0&&err!=ESP_OK&&ctx->received==0&&ctx->error==ESP_OK;
  if(err!=ESP_OK||response!=200||ctx->redirected||(length>=0&&(size_t)length!=ctx->received))close_https(session);
  if(!stale||(ctx->budget&&!*ctx->budget))return err;
  /* Exactly one fresh reconnect for an idle reused connection, before any
   * payload/OTA write. Existing source fallback handles other failures. */
  close_https(session);reused=false;ctx->redirected=false;
 }
 return ESP_FAIL;
}
static bool get_asset(cJSON *obj,const char *expected,char *hash,size_t *size,size_t limit){
 cJSON *name=cJSON_GetObjectItemCaseSensitive(obj,"name"),*n=cJSON_GetObjectItemCaseSensitive(obj,"size"),*sha=cJSON_GetObjectItemCaseSensitive(obj,"sha256");
 if(!cJSON_IsString(name)||strcmp(name->valuestring,expected)||!cJSON_IsNumber(n)||n->valuedouble<1||n->valuedouble>limit||(double)(size_t)n->valuedouble!=n->valuedouble||!cJSON_IsString(sha)||!hex_string(sha->valuestring,64))return false;
 strlcpy(hash,sha->valuestring,65);*size=(size_t)n->valuedouble;return true;
}
static esp_err_t parse_release(const uint8_t *data,size_t len,release_info_t *out){
 cJSON *root=cJSON_ParseWithLength((const char*)data,len);if(!root)return ESP_ERR_INVALID_RESPONSE;
 cJSON *schema=cJSON_GetObjectItemCaseSensitive(root,"schema"),*version=cJSON_GetObjectItemCaseSensitive(root,"version"),*commit=cJSON_GetObjectItemCaseSensitive(root,"commit"),*tag=cJSON_GetObjectItemCaseSensitive(root,"tag"),*target=cJSON_GetObjectItemCaseSensitive(root,"target"),*flash=cJSON_GetObjectItemCaseSensitive(root,"flash_bytes"),*profiles=cJSON_GetObjectItemCaseSensitive(root,"firmware"),*profile=cJSON_GetObjectItemCaseSensitive(profiles,OTA_PROFILE),*web=cJSON_GetObjectItemCaseSensitive(root,"web");
 bool ok=cJSON_IsNumber(schema)&&schema->valuedouble==1&&cJSON_IsString(version)&&strlen(version->valuestring)<24&&version_compare(version->valuestring,version->valuestring)==0&&cJSON_IsString(commit)&&hex_string(commit->valuestring,40)&&cJSON_IsString(tag)&&valid_tag(tag->valuestring)&&cJSON_IsString(target)&&!strcmp(target->valuestring,"esp32s3")&&cJSON_IsNumber(flash)&&flash->valuedouble==16777216&&get_asset(profile,OTA_ASSET,out->sha256,&out->size,0x300000)&&get_asset(web,"FluxScope-Hub-web.bin",out->web_sha,&out->web_size,4*1024*1024);
 if(ok){strlcpy(out->version,version->valuestring,sizeof(out->version));strlcpy(out->commit,commit->valuestring,sizeof(out->commit));strlcpy(out->tag,tag->valuestring,sizeof(out->tag));strlcpy(out->asset,OTA_ASSET,sizeof(out->asset));}
 cJSON_Delete(root);return ok?ESP_OK:ESP_ERR_INVALID_RESPONSE;
}
static bool signature_ok(const uint8_t *raw,size_t n,const uint8_t *sig,size_t sig_n){
 uint8_t hash[32];if(mbedtls_sha256(raw,n,hash,0)!=0)return false;
 mbedtls_pk_context pk;mbedtls_pk_init(&pk);
 int rc=mbedtls_pk_parse_public_key(&pk,ota_trust_pem_start,ota_trust_pem_end-ota_trust_pem_start);
 if(!rc)rc=mbedtls_pk_verify(&pk,MBEDTLS_MD_SHA256,hash,32,sig,sig_n);
 mbedtls_pk_free(&pk);return rc==0;
}
static bool ota_trust_ready(void){
 mbedtls_pk_context pk;mbedtls_pk_init(&pk);
 int rc=mbedtls_pk_parse_public_key(&pk,ota_trust_pem_start,ota_trust_pem_end-ota_trust_pem_start);
 mbedtls_pk_free(&pk);return rc==0;
}
static bool ota_layout_ready(const esp_partition_t **target_out){
 const esp_partition_t *running=esp_ota_get_running_partition(),*otadata=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,ESP_PARTITION_SUBTYPE_DATA_OTA,NULL),*target=esp_ota_get_next_update_partition(NULL);uint32_t flash_size=0;
 if(esp_flash_get_size(NULL,&flash_size)!=ESP_OK||flash_size!=16*1024*1024||!running||running->type!=ESP_PARTITION_TYPE_APP||!otadata||!target||target->size<0x300000)return false;
 if(target_out){*target_out=target;}
 return true;
}
static esp_err_t fetch_release_from(https_session_t *session,const char *index_url,const char *base,release_info_t *release){
 if(!wifi_and_clock_ready()){return ESP_ERR_INVALID_STATE;}
 if(!ota_layout_ready(NULL)){return ESP_ERR_NOT_SUPPORTED;}
 uint8_t *buffer=calloc(1,OTA_MANIFEST_MAX+1);if(!buffer)return ESP_ERR_NO_MEM;
 http_context_t ctx={.buffer=buffer,.capacity=OTA_MANIFEST_MAX+1,.expected=OTA_MANIFEST_MAX,.error=ESP_OK};int status=0;int64_t length=-1;
 /* The discovery pointer is not trusted: both manifest and payload must pass
  * signature, version and hash verification. Fetch the pair from one immutable tag. */
 char tag[64]={0},url[384];
 http_context_t index={.buffer=(uint8_t*)tag,.capacity=sizeof(tag),.expected=sizeof(tag)-1,.error=ESP_OK};
 esp_err_t err=perform_https(session,index_url,&index,&status,&length);
 if(err!=ESP_OK||status!=200||!index.received||strlen(tag)!=index.received||strncmp(tag,"hub-fw-",7)||!valid_tag(tag)){
  record_post_error(index.trace_sequence,ESP_ERR_INVALID_RESPONSE,OTA_CAUSE_VERIFY);
  snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_INDEX · HTTP %d · %s",status,esp_err_to_name(err));free(buffer);return status==404?ESP_ERR_NOT_FOUND:ESP_ERR_INVALID_RESPONSE;
 }
 snprintf(url,sizeof(url),"%s%s/ota-manifest.json",base,tag);
 status=0;length=-1;
 err=perform_https(session,url,&ctx,&status,&length);
 if(err==ESP_OK&&status==200&&ctx.received>0&&(length<=0||(size_t)length==ctx.received)){
  uint8_t sig[129]={0};http_context_t sc={.buffer=sig,.capacity=sizeof(sig),.expected=128,.error=ESP_OK};int st=0;int64_t sl=-1;
  snprintf(url,sizeof(url),"%s%s/ota-manifest.sig",base,tag);
  err=perform_https(session,url,&sc,&st,&sl);
   bool verified=err==ESP_OK&&st==200&&sc.received&&signature_ok(buffer,ctx.received,sig,sc.received);
   if(verified)err=parse_release(buffer,ctx.received,release);else {snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_SIGNATURE · HTTP %d · %s",st,esp_err_to_name(err));err=ESP_ERR_INVALID_CRC;}
  if(err==ESP_OK&&(strcmp(release->tag,tag)||strcmp(tag+7,release->version)))err=ESP_ERR_INVALID_RESPONSE;
   if(err!=ESP_OK)record_post_error(verified?ctx.trace_sequence:sc.trace_sequence,err,OTA_CAUSE_VERIFY);
  if(err!=ESP_OK&&!s_fetch_error[0])snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_MANIFEST_INVALID · %s",esp_err_to_name(err));
 }else {snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_MANIFEST · HTTP %d · %s",status,esp_err_to_name(err));if(status==404)err=ESP_ERR_NOT_FOUND;else if(err==ESP_OK)err=ESP_FAIL;}
 free(buffer);return err;
}
static esp_err_t fetch_release(https_session_t *session,release_info_t *release){
 if(!wifi_and_clock_ready())return ESP_ERR_INVALID_STATE;
 if(!ota_layout_ready(NULL))return ESP_ERR_NOT_SUPPORTED;
 char index[256],base[256]; release_info_t mirror={0};
 bool have_mirror=false;
 s_source[0]=0;s_fetch_error[0]=0;
 if(!s_direct_check&&!strncmp(s_mirror,"https://",8)){
  snprintf(index,sizeof(index),"%s/api/ota/firmware-release.txt",s_mirror);
  snprintf(base,sizeof(base),"%s/api/ota/",s_mirror);
  esp_err_t e=fetch_release_from(session,index,base,&mirror);
  have_mirror=e==ESP_OK;
  if(e==ESP_ERR_INVALID_CRC)return e;
  if(have_mirror){
   *release=mirror;strlcpy(s_release_base,base,sizeof(s_release_base));strlcpy(s_source,"云端镜像",sizeof(s_source));if(version_compare(mirror.version,HUB_VERSION)<0)strlcpy(s_fetch_error,"镜像待同步",sizeof(s_fetch_error));return ESP_OK;
  }
 }
 char mirror_error[160];strlcpy(mirror_error,s_fetch_error,sizeof(mirror_error));s_fetch_error[0]=0;
 esp_err_t e=fetch_release_from(session,OTA_INDEX_URL,OTA_RELEASE_BASE,release);
 if(e==ESP_OK){strlcpy(s_release_base,OTA_RELEASE_BASE,sizeof(s_release_base));strlcpy(s_source,"正式发布源",sizeof(s_source));return ESP_OK;}
 if(have_mirror){*release=mirror;strlcpy(s_release_base,base,sizeof(s_release_base));strlcpy(s_source,"云端镜像",sizeof(s_source));strlcpy(s_fetch_error,"正式发布源不可达，仅确认镜像版本",sizeof(s_fetch_error));return ESP_OK;}
 if(mirror_error[0]){char direct[160];strlcpy(direct,s_fetch_error,sizeof(direct));snprintf(s_fetch_error,sizeof(s_fetch_error),"镜像 %.60s；正式源 %.65s",mirror_error,direct);}
 return e;
}
static void publish_release(const release_info_t *r){strlcpy(s_latest_version,r->version,sizeof(s_latest_version));strlcpy(s_latest_commit,r->commit,sizeof(s_latest_commit));strlcpy(s_latest_tag,r->tag,sizeof(s_latest_tag));strlcpy(s_latest_asset,r->asset,sizeof(s_latest_asset));strlcpy(s_latest_sha,r->sha256,sizeof(s_latest_sha));s_latest_size=r->size;s_web_size=r->web_size;strlcpy(s_web_sha,r->web_sha,sizeof(s_web_sha));checked_at=esp_timer_get_time();}
static void check_task(void *arg){
 begin_http_operation(false);
 (void)arg;https_session_t session={0};release_info_t release={0};esp_err_t err=fetch_release(&session,&release);close_https(&session);
 if(err!=ESP_OK)set_state("failed",!wifi_and_clock_ready()?"请先连接 Wi-Fi 并等待设备时间同步":err==ESP_ERR_NOT_SUPPORTED?"当前设备分区或 Flash 配置不支持 OTA，请使用烧录器升级":s_fetch_error[0]?s_fetch_error:err==ESP_ERR_NOT_FOUND?"最新版本未提供签名 OTA，请使用 Windows 烧录工具通过 USB 升级":"无法读取或验证正式固件清单；请检查网络及签名配置");
 else{int cmp=version_compare(release.version,HUB_VERSION);publish_release(&release);if(cmp<=0)set_state("up-to-date",!strcmp(s_source,"云端镜像")?s_fetch_error:"");else{s_progress=0;set_state("available","");}}
 vTaskDelete(NULL);
}
static __attribute__((noreturn)) void fail_update(https_session_t *session,const char *message){close_https(session);restore_wifi_ps();set_state(s_cancel?"cancelled":"failed",s_cancel?"更新已取消，当前固件保持不变":message);s_busy=false;vTaskDelete(NULL);__builtin_unreachable();}
static void web_progress(size_t completed,size_t total){s_progress=total?(unsigned)(completed*100/total):0;}
/* Snapshots are diagnostics, not a claim to sample every allocation peak. */
static void log_ota_memory(const char *stage){
 ESP_LOGI(TAG,"OTA_MEMORY stage=%s internal_free=%u internal_largest=%u psram_free=%u psram_largest=%u stack_free=%u",stage,(unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT),(unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT),(unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT),(unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT),(unsigned)uxTaskGetStackHighWaterMark(NULL));
}
static bool transfer_retryable(const http_context_t *ctx,esp_err_t err,int status){
 if(ctx->fatal_tls||ctx->error!=ESP_OK||err==ESP_ERR_NO_MEM||s_cancel)return false;
 if(flux_retry_http_status(status))return true;
 if(status>=400)return false;
 return err==ESP_ERR_HTTP_CONNECT||err==ESP_ERR_HTTP_EAGAIN||err==ESP_ERR_HTTP_FETCH_HEADER||err==ESP_ERR_HTTP_INCOMPLETE_DATA||err==ESP_ERR_HTTP_READ_TIMEOUT||err==ESP_ERR_TIMEOUT||(err==ESP_OK&&status==200&&ctx->received<ctx->expected);
}
static bool transfer_wait(https_session_t *session){
 close_https(session);s_retry_count++;set_state("retry-wait","");s_progress=0;
 unsigned delay=flux_retry_delay_ms(s_retry_count);if(s_retry_after_ms>delay)delay=s_retry_after_ms;s_retry_after_ms=0;
 int64_t until=esp_timer_get_time()+(int64_t)(delay+esp_random()%401)*1000;
 int64_t network_until=until+20000000;
 do{if(s_cancel||esp_timer_get_time()>s_transfer_deadline)return false;vTaskDelay(pdMS_TO_TICKS(200));}while(esp_timer_get_time()<until||(!wifi_and_clock_ready()&&esp_timer_get_time()<network_until));
 return wifi_and_clock_ready()&&esp_timer_get_time()<s_transfer_deadline;
}
static esp_err_t stage_web(https_session_t *session){
 s_last_retryable=false;
 if(!s_web_size||s_web_size>4*1024*1024)return ESP_ERR_INVALID_SIZE;
 uint8_t *package=heap_caps_malloc(s_web_size+1,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);if(!package)return ESP_ERR_NO_MEM;
 http_context_t ctx={.buffer=package,.capacity=s_web_size+1,.memory_web=true,.expected=s_web_size,.error=ESP_OK,.budget=&s_request_budget};
 int status=0;int64_t length=-1;char url[384];uint8_t hash[32];char hex[65];s_progress=0;set_state("staging-web","");
 snprintf(url,sizeof(url),"%s%s/FluxScope-Hub-web.bin",s_release_base,s_latest_tag);
  esp_err_t e=perform_https(session,url,&ctx,&status,&length);bool writing=false;s_last_retryable=transfer_retryable(&ctx,e,status);s_retry_after_ms=ctx.retry_after_ms;
 if(e==ESP_OK&&(status!=200||ctx.received!=s_web_size||(length>0&&(size_t)length!=s_web_size)||mbedtls_sha256(package,s_web_size,hash,0)!=0))e=ESP_FAIL;
 if(e==ESP_OK){for(int i=0;i<32;i++)snprintf(hex+i*2,3,"%02x",hash[i]);if(strcmp(hex,s_web_sha))e=ESP_ERR_INVALID_CRC;}
  if(e==ESP_OK){s_progress=0;set_state("writing-web","");writing=true;e=web_ota_prepare_memory(s_latest_version,s_latest_commit,package,s_web_size,web_progress);}
  if(e!=ESP_OK)record_post_error(ctx.trace_sequence,e,writing?OTA_CAUSE_STORAGE:ctx.received!=s_web_size?OTA_CAUSE_INCOMPLETE:OTA_CAUSE_VERIFY);
 if(e!=ESP_OK)snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_WEB HTTP %d / %s / %u of %u bytes",status,esp_err_to_name(e),(unsigned)ctx.received,(unsigned)s_web_size);
 if(e!=ESP_OK&&writing){web_ota_diag_t d;web_ota_get_diagnostics(&d);snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_WEB %.24s %.23s %.48s errno=%d SPIFFS=%d Flash=%d",esp_err_to_name(e),d.failed_stage,d.file,d.sys_errno,d.spiffs_error,d.flash_error);}
 free(package);return e;
}
static bool alternate_source(void){
 if(!strcmp(s_release_base,OTA_RELEASE_BASE)){
  if(strncmp(s_mirror,"https://",8))return false;
  snprintf(s_release_base,sizeof(s_release_base),"%s/api/ota/",s_mirror);
  strlcpy(s_source,"云端镜像",sizeof(s_source));
 }else{
  strlcpy(s_release_base,OTA_RELEASE_BASE,sizeof(s_release_base));
  strlcpy(s_source,"正式发布源",sizeof(s_source));
 }
 return true;
}
static bool app_cancelled(void){return s_cancel||(s_transfer_deadline&&esp_timer_get_time()>s_transfer_deadline);}
static void update_task(void *arg){
 app_ota_reset_diagnostics();
 begin_http_operation(true);
 (void)arg;https_session_t session={0};release_info_t release={0};strlcpy(release.version,s_latest_version,sizeof(release.version));strlcpy(release.commit,s_latest_commit,sizeof(release.commit));strlcpy(release.tag,s_latest_tag,sizeof(release.tag));strlcpy(release.asset,s_latest_asset,sizeof(release.asset));strlcpy(release.sha256,s_latest_sha,sizeof(release.sha256));release.size=s_latest_size;
 const esp_partition_t *target=NULL;if(!wifi_and_clock_ready()||!ota_layout_ready(&target))fail_update(&session,"设备网络或 OTA 分区不可用");
 if(esp_wifi_get_ps(&s_saved_ps)==ESP_OK&&s_saved_ps!=WIFI_PS_NONE&&esp_wifi_set_ps(WIFI_PS_NONE)==ESP_OK)s_restore_ps=true;
 log_ota_memory("start");
 s_transfer_deadline=esp_timer_get_time()+1200000000LL;s_retry_count=0;s_retry_after_ms=0;s_request_budget=3;
 bool web_alternate=false;
 for(;;){
  if(s_cancel)fail_update(&session,"更新已取消");
  if(stage_web(&session)==ESP_OK)break;
  if(!s_last_retryable)fail_update(&session,s_fetch_error[0]?s_fetch_error:"网页校验或写入失败");
  if(!s_request_budget){if(web_alternate||!alternate_source())fail_update(&session,s_fetch_error);web_alternate=true;s_request_budget=1;}
  if(!transfer_wait(&session))fail_update(&session,s_fetch_error);
 }
 /* A long filesystem commit may outlive the server keep-alive. Start app fresh. */
 close_https(&session);s_request_budget=3;s_retry_count=0;bool app_alternate=false;
 log_ota_memory("web-ready");
 for(int attempt=0;attempt<4;attempt++){
 if(s_cancel)fail_update(&session,"更新已取消");
 /* The web PSRAM package has been freed. Keep the entire application off
  * Flash until its length and signed digest are verified. */
 uint8_t *package=heap_caps_malloc(release.size+1,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
 if(!package)fail_update(&session,"无法分配固件暂存内存；旧固件保持不变");
 http_context_t ctx={.buffer=package,.capacity=release.size+1,.expected=release.size,.memory_app=true,.error=ESP_OK,.budget=&s_request_budget};
 char url[384];snprintf(url,sizeof(url),"%s%s/%s",s_release_base,release.tag,release.asset);
 int status=0;int64_t length=-1;set_state("downloading","");
 esp_err_t err=perform_https(&session,url,&ctx,&status,&length);s_retry_after_ms=ctx.retry_after_ms;
 if(s_cancel||err!=ESP_OK||status!=200||ctx.received!=release.size||(length>0&&(size_t)length!=release.size)){
  free(package);snprintf(s_fetch_error,sizeof(s_fetch_error),"OTA_APP_DOWNLOAD HTTP %d / %s / %u of %u bytes",status,esp_err_to_name(err),(unsigned)ctx.received,(unsigned)release.size);
  if(transfer_retryable(&ctx,err,status)){if(!s_request_budget&&!app_alternate&&attempt<3&&alternate_source()){app_alternate=true;s_request_budget=1;}if(s_request_budget&&transfer_wait(&session))continue;}
  fail_update(&session,s_fetch_error);
 }
 close_https(&session);set_state("checking-app","");
 uint8_t digest[32];char hex[65];mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);
 int hashed=mbedtls_sha256_starts(&sha,0);if(!hashed)hashed=mbedtls_sha256_update(&sha,package,release.size);if(!hashed)hashed=mbedtls_sha256_finish(&sha,digest);mbedtls_sha256_free(&sha);
 if(hashed){free(package);fail_update(&session,"SHA256 计算失败");}
 for(int i=0;i<32;i++)snprintf(hex+i*2,3,"%02x",digest[i]);
 if(strcmp(hex,release.sha256)){record_post_error(ctx.trace_sequence,ESP_ERR_INVALID_CRC,OTA_CAUSE_VERIFY);free(package);fail_update(&session,"SHA256 不匹配；旧固件保持不变");}
 esp_ota_handle_t handle=0;set_state("writing-app","");s_progress=0;
 err=app_ota_prepare_memory(target,package,release.size,digest,app_cancelled,web_progress,&handle);free(package);
 if(err!=ESP_OK){record_post_error(ctx.trace_sequence,err,OTA_CAUSE_VERIFY);fail_update(&session,"备用固件校验或写入失败；旧固件保持不变");}
 if(!enter_commit()){esp_ota_abort(handle);fail_update(&session,"更新已取消");}
  set_state("verifying","");err=esp_ota_end(handle);if(err!=ESP_OK)fail_update(&session,"固件镜像结构校验失败；旧固件保持不变");
 esp_app_desc_t desc={0};if(esp_ota_get_partition_description(target,&desc)!=ESP_OK||strcmp(desc.version,release.version)||strcmp(desc.project_name,"fluxscope_hub"))fail_update(&session,"固件版本或项目标识与发布清单不一致");
 if(esp_ota_set_boot_partition(target)!=ESP_OK)fail_update(&session,"无法切换到新固件；旧固件保持不变");
 log_ota_memory("app-ready");
 s_progress=100;set_state("rebooting","");vTaskDelay(pdMS_TO_TICKS(1200));close_https(&session);restore_wifi_ps();esp_restart();vTaskDelete(NULL);return;
 }
 fail_update(&session,"OTA_APP_DOWNLOAD：备用来源也无法完成下载");
}
static void pending_watchdog(void *arg){
 (void)arg;
 vTaskDelay(pdMS_TO_TICKS(180000));
 if(s_pending_verify){
  const esp_partition_t *running=esp_ota_get_running_partition();esp_ota_img_states_t state;
  if(running&&esp_ota_get_state_partition(running,&state)==ESP_OK&&state==ESP_OTA_IMG_PENDING_VERIFY){
   ESP_LOGE(TAG,"New app did not confirm USB portal; rolling back");
   esp_ota_mark_app_invalid_rollback_and_reboot();
   esp_restart();
  }
 }
 vTaskDelete(NULL);
}
void flux_ota_init(void){
 const esp_partition_t *running=esp_ota_get_running_partition();esp_ota_img_states_t state;
 if(running&&esp_ota_get_state_partition(running,&state)==ESP_OK&&state==ESP_OTA_IMG_PENDING_VERIFY){s_pending_verify=true;set_state("pending-verify","新固件等待首次工作台自检");if(xTaskCreate(pending_watchdog,"ota_verify",3072,NULL,3,NULL)!=pdPASS){ESP_LOGE(TAG,"Cannot start OTA verification watchdog");esp_restart();}}
}
bool flux_ota_busy(void){return s_busy||!strcmp(s_phase,"checking");}
esp_err_t flux_ota_confirm_pending(void){
 if(!s_pending_verify){return ESP_OK;}
 if(!web_ota_ready()){return ESP_ERR_INVALID_STATE;}
 esp_err_t err=esp_ota_mark_app_valid_cancel_rollback();
 if(err==ESP_OK){s_pending_verify=false;set_state("confirmed","");ESP_LOGI(TAG,"OTA application confirmed after successful USB portal request");}else ESP_LOGE(TAG,"Could not confirm OTA app: %s",esp_err_to_name(err));return err;
}
static void add_app_diagnostics(cJSON *json){
 app_ota_diag_t s;app_ota_get_diagnostics(&s);cJSON *v=cJSON_AddObjectToObject(json,"app_storage");if(!v)return;
 cJSON_AddNumberToObject(v,"schema",1);cJSON_AddBoolToObject(v,"available",s.available);cJSON_AddBoolToObject(v,"active",s.active);cJSON_AddBoolToObject(v,"verified",s.verified);
#define APP_NUMBER(key) cJSON_AddNumberToObject(v,#key,s.key)
 APP_NUMBER(error);APP_NUMBER(bytes);APP_NUMBER(written);APP_NUMBER(buffer_bytes);APP_NUMBER(write_calls);APP_NUMBER(prepare_ms);APP_NUMBER(write_ms);APP_NUMBER(max_write_ms);APP_NUMBER(hash_ms);
#undef APP_NUMBER
}
void flux_ota_add_diagnostics(cJSON *json){
 add_http_diagnostics(json);web_ota_add_diagnostics(json);add_app_diagnostics(json);
 const esp_partition_t *running=esp_ota_get_running_partition(),*next=esp_ota_get_next_update_partition(NULL);uint32_t flash_size=0;esp_flash_get_size(NULL,&flash_size);esp_ota_img_states_t state=ESP_OTA_IMG_UNDEFINED;if(running)esp_ota_get_state_partition(running,&state);
 const char *name=state==ESP_OTA_IMG_VALID?"valid":state==ESP_OTA_IMG_PENDING_VERIFY?"pending-verify":state==ESP_OTA_IMG_NEW?"new":state==ESP_OTA_IMG_ABORTED?"aborted":state==ESP_OTA_IMG_INVALID?"invalid":"undefined";
 cJSON_AddNumberToObject(json,"flash_bytes",flash_size);cJSON_AddBoolToObject(json,"ota_supported",ota_layout_ready(NULL));cJSON_AddBoolToObject(json,"ota_pending_verify",s_pending_verify);cJSON_AddStringToObject(json,"ota_state",name);cJSON_AddStringToObject(json,"ota_phase",s_phase);cJSON_AddNumberToObject(json,"ota_progress",s_progress);cJSON_AddNumberToObject(json,"ota_slot_bytes",next?next->size:0);if(running)cJSON_AddStringToObject(json,"ota_active_partition",running->label);
}
static esp_err_t send_state(httpd_req_t *req,int status){
 /* The same bounded snapshot is visible in status and the existing export. */
 cJSON *json=cJSON_CreateObject();if(!json)return ESP_FAIL;cJSON_AddStringToObject(json,"state",s_phase);cJSON_AddStringToObject(json,"current_version",HUB_VERSION);cJSON_AddStringToObject(json,"latest_version",s_latest_version);cJSON_AddStringToObject(json,"commit",s_latest_commit);cJSON_AddStringToObject(json,"profile",OTA_PROFILE);cJSON_AddStringToObject(json,"asset",s_latest_asset);cJSON_AddNumberToObject(json,"size",s_latest_size);cJSON_AddNumberToObject(json,"web_size",s_web_size);cJSON_AddNumberToObject(json,"retry_count",s_retry_count);cJSON_AddNumberToObject(json,"progress",s_progress);cJSON_AddBoolToObject(json,"busy",s_busy);cJSON_AddBoolToObject(json,"pending_verify",s_pending_verify);cJSON_AddBoolToObject(json,"has_update",!strcmp(s_phase,"available"));cJSON_AddBoolToObject(json,"ota_supported",ota_layout_ready(NULL));cJSON_AddBoolToObject(json,"ota_trust_ready",ota_trust_ready());cJSON_AddStringToObject(json,"error",s_error);cJSON_AddStringToObject(json,"source",s_source);
 /* Polling remains small while TLS/flash work is active. Details are opt-in. */
 taskENTER_CRITICAL(&s_http_lock);uint32_t requests=s_http_history.sequence,operation=s_http_history.operation;taskEXIT_CRITICAL(&s_http_lock);
 cJSON_AddNumberToObject(json,"ota_http_requests",requests);cJSON_AddNumberToObject(json,"ota_http_operation",operation);
 char query[32],details[4];size_t query_size=httpd_req_get_url_query_len(req);
 if(query_size>0&&query_size<sizeof(query)&&httpd_req_get_url_query_str(req,query,sizeof(query))==ESP_OK&&httpd_query_key_value(query,"trace",details,sizeof(details))==ESP_OK&&!strcmp(details,"1")){add_http_diagnostics(json);web_ota_add_diagnostics(json);add_app_diagnostics(json);}
 cJSON_AddNumberToObject(json,"phase_seconds",s_phase_started?(double)(esp_timer_get_time()-s_phase_started)/1000000.0:0);
 char *raw=cJSON_PrintUnformatted(json);cJSON_Delete(json);if(!raw)return ESP_FAIL;httpd_resp_set_status(req,status==202?"202 Accepted":status==409?"409 Conflict":status==503?"503 Service Unavailable":"200 OK");httpd_resp_set_type(req,"application/json; charset=utf-8");httpd_resp_set_hdr(req,"Cache-Control","no-store");esp_err_t err=httpd_resp_sendstr(req,raw);free(raw);return err;
}
esp_err_t flux_ota_check_handler(httpd_req_t *req){
 if(s_busy||s_pending_verify){return send_state(req,409);}
 if(!strcmp(s_phase,"checking")){return send_state(req,202);}
 if(!ota_trust_ready()){set_state("failed","本固件未配置无线 OTA 信任公钥，请使用 Windows 烧录工具通过 USB 升级");return send_state(req,200);}
 if(!wifi_and_clock_ready()){set_state("failed","请先连接 Wi-Fi 并等待设备时间同步");return send_state(req,503);}
 char source_query[32]={0},source_value[16]={0};s_direct_check=false;if(httpd_req_get_url_query_str(req,source_query,sizeof(source_query))==ESP_OK&&httpd_query_key_value(source_query,"source",source_value,sizeof(source_value))==ESP_OK)s_direct_check=!strcmp(source_value,"release");
 set_state("checking","");if(xTaskCreate(check_task,"hub_ota_check",8192,NULL,4,NULL)!=pdPASS){set_state("failed","无法启动更新检查任务");return send_state(req,503);}return send_state(req,202);
}
esp_err_t flux_ota_start_handler(httpd_req_t *req){
 if(!ota_trust_ready()){return send_state(req,409);}
 if(s_busy||s_pending_verify||strcmp(s_phase,"available")||!checked_at||esp_timer_get_time()-checked_at>600000000LL){return send_state(req,409);}
 if(!wifi_and_clock_ready()){return send_state(req,503);}
 if(req->content_len<1||req->content_len>512){return send_state(req,409);}
 char body[513];size_t pos=0;while(pos<req->content_len){int n=httpd_req_recv(req,body+pos,req->content_len-pos);if(n<=0)return send_state(req,409);pos+=(size_t)n;}body[pos]=0;
 cJSON *json=cJSON_Parse(body);const cJSON *version=json?cJSON_GetObjectItemCaseSensitive(json,"version"):NULL,*commit=json?cJSON_GetObjectItemCaseSensitive(json,"commit"):NULL;bool match=cJSON_IsString(version)&&cJSON_IsString(commit)&&!strcmp(version->valuestring,s_latest_version)&&!strcmp(commit->valuestring,s_latest_commit);if(json)cJSON_Delete(json);if(!match)return send_state(req,409);
 taskENTER_CRITICAL(&s_commit_lock);s_commit_gate=(flux_ota_gate_t){0};s_cancel=false;s_busy=true;taskEXIT_CRITICAL(&s_commit_lock);s_progress=0;set_state("downloading","");if(xTaskCreate(update_task,"hub_ota_update",OTA_TASK_STACK,NULL,5,NULL)!=pdPASS){s_busy=false;set_state("failed","无法启动固件下载任务");return send_state(req,503);}return send_state(req,202);
}
esp_err_t flux_ota_cancel_handler(httpd_req_t *req){taskENTER_CRITICAL(&s_commit_lock);bool accepted=s_busy&&flux_ota_cancel(&s_commit_gate);if(accepted)s_cancel=true;taskEXIT_CRITICAL(&s_commit_lock);return send_state(req,accepted?202:409);}
esp_err_t flux_ota_status_handler(httpd_req_t *req){return send_state(req,200);}
