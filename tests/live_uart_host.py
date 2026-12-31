"""Actual UART C handlers under deterministic SDK stubs; not an electrical or board test."""
import os,json,subprocess,tempfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
STUB=r'''
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <assert.h>
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_NO_MEM 2
#define ESP_ERR_INVALID_STATE 3
#define ESP_ERR_INVALID_ARG 4
#define UART_NUM_1 1
#define UART_PIN_NO_CHANGE -1
#define UART_DATA_8_BITS 8
#define UART_PARITY_DISABLE 0
#define UART_STOP_BITS_1 1
#define UART_HW_FLOWCTRL_DISABLE 0
#define UART_SCLK_DEFAULT 0
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
#define pdPASS 1
#define pdMS_TO_TICKS(n) (n)
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define taskENTER_CRITICAL(p) ((void)(p))
#define taskEXIT_CRITICAL(p) ((void)(p))
typedef struct{int baud_rate,data_bits,parity,stop_bits,flow_ctrl,source_clk;}uart_config_t;
typedef struct{const char *body,*query;int content_len;size_t read;int status;char response[32768];}httpd_req_t;
static int64_t clock_us;
static uint32_t random_counter;
static int fail_alloc,fail_task,fail_uart,driver_deleted;
static const char *feed;static size_t feed_pos,feed_len;static bool lease_test;
static void(*uart_task)(void*);
static int64_t esp_timer_get_time(void){return clock_us;}
static uint32_t esp_random(void){return ++random_counter;}
static void *heap_caps_calloc(size_t n,size_t size,int caps){return fail_alloc?NULL:calloc(n,size);}
static int xTaskCreate(void(*fn)(void*),const char*n,int stack,void*a,int prio,void*out){uart_task=fn;return !fail_task;}
static void vTaskDelete(void *p){}
static int uart_param_config(int id,const uart_config_t *cfg){assert(id==UART_NUM_1&&cfg->data_bits==8);return fail_uart;}
static int uart_set_pin(int id,int tx,int rx,int rts,int cts){assert(id==1&&tx==-1&&rts==-1&&cts==-1);return fail_uart;}
static int uart_driver_install(int id,int bytes,int tx,int q,void*out,int flags){assert(id==1&&tx==0&&bytes==2048);return fail_uart;}
static int uart_driver_delete(int id){driver_deleted++;return 0;}
static int uart_read_bytes(int id,void*out,size_t n,int timeout);
static size_t test_strlcpy(char*d,const char*s,size_t n){size_t k=strlen(s);if(n){size_t size=k<n-1?k:n-1;memcpy(d,s,size);d[size]=0;}return k;}
#define strlcpy test_strlcpy
static int httpd_resp_set_type(httpd_req_t*r,const char*s){return 0;}
static int httpd_resp_set_hdr(httpd_req_t*r,const char*k,const char*v){return 0;}
static int httpd_resp_set_status(httpd_req_t*r,const char*s){r->status=atoi(s);return 0;}
static int httpd_resp_sendstr(httpd_req_t*r,const char*s){assert(strlen(s)<sizeof(r->response));strcpy(r->response,s);return 0;}
static int httpd_req_recv(httpd_req_t*r,char*out,size_t n){size_t left=r->content_len-r->read;if(n>left)n=left;memcpy(out,r->body+r->read,n);r->read+=n;return n;}
static int httpd_req_get_url_query_str(httpd_req_t*r,char*out,size_t n){if(!r->query||strlen(r->query)>=n)return -1;strcpy(out,r->query);return 0;}
static int httpd_query_key_value(const char*q,const char*k,char*out,size_t n){size_t len=strlen(k);for(const char*p=q;*p;){if(!strncmp(p,k,len)&&p[len]=='='){p+=len+1;size_t size=strcspn(p,"&");if(size>=n)return -1;memcpy(out,p,size);out[size]=0;return 0;}const char*next=strchr(p,'&');if(!next)break;p=next+1;}return -1;}
'''
HARNESS=r'''
static int uart_read_bytes(int id,void*out,size_t n,int timeout){clock_us+=1000000;if(feed_pos<feed_len){size_t size=feed_len-feed_pos;if(size>n)size=n;memcpy(out,feed+feed_pos,size);feed_pos+=size;return size;}if(!lease_test||(sink_callback&&clock_us>=35000000))stopping=true;return 0;}
static int start(const char *body){httpd_req_t request={.body=body,.content_len=(int)strlen(body)};flux_live_control(&request);return request.status;}
static void collect(const char *text,bool expire){feed=text;feed_len=strlen(text);feed_pos=0;lease_test=expire;uart_task(NULL);}
static int sink_lines,sink_ended;
static bool consume(uint32_t seq,const char *line,int64_t received,void *context){assert(seq==0&&!strcmp(line,"7,8")&&received>0);sink_lines++;return true;}
static void ended(const char *error,void *context){assert(!error[0]);sink_ended++;}
int main(void){
 assert(start("{\"action\":\"start\",\"rx\":4}")==400);
 const char *bad[]={"{\"action\":\"start\",\"rx\":10,\"baud\":115200}","{\"action\":\"start\",\"rx\":19,\"baud\":115200}","{\"action\":\"start\",\"rx\":4.5,\"baud\":115200}","{\"action\":\"start\",\"rx\":4,\"baud\":1}"};
 for(unsigned i=0;i<sizeof(bad)/sizeof(*bad);i++)assert(start(bad[i])==400);
 const char *valid="{\"action\":\"start\",\"rx\":4,\"baud\":115200}";
 fail_alloc=1;assert(start(valid)==503);fail_alloc=0;fail_task=1;assert(start(valid)==503&&!flux_live_busy());fail_task=0;fail_uart=1;assert(start(valid)==503);fail_uart=0;
 assert(start(valid)==200&&flux_live_busy());assert(start(valid)==409);
 char old_session[17];strcpy(old_session,session);char text[5000]={0};for(int i=0;i<200;i++)strcat(text,"1,2\n");collect(text,false);assert(!flux_live_busy()&&next_seq==200&&first_seq==72);
 char query[120];snprintf(query,sizeof(query),"session=%s&after=0",session);httpd_req_t request={.query=query};flux_live_samples(&request);assert(request.status==409);
 snprintf(query,sizeof(query),"session=%s&after=72",session);request=(httpd_req_t){.query=query};flux_live_samples(&request);assert(request.status==200&&strlen(request.response)<32768);cJSON *j=cJSON_Parse(request.response);assert(cJSON_GetArraySize(cJSON_GetObjectItemCaseSensitive(j,"lines"))==24&&cJSON_GetObjectItemCaseSensitive(j,"next")->valueint==96);cJSON_Delete(j);
 assert(start(valid)==200);snprintf(query,sizeof(query),"session=%s&after=0",old_session);request=(httpd_req_t){.query=query};flux_live_samples(&request);assert(request.status==409);collect("1,2\n",true);assert(strstr(failure,"\xe5\xae\xa2\xe6\x88\xb7\xe7\xab\xaf")&&!flux_live_busy());
 assert(start(valid)==200);memset(text,'a',600);text[600]='\n';text[601]=0;collect(text,false);assert(failure[0]&&!flux_live_busy());
 assert(start(valid)==200);next_seq=UINT32_MAX;collect("1,2\n",false);assert(next_seq==UINT32_MAX&&failure[0]);
  clock_us=0;char sink_session[17];assert(flux_live_start_sink(4,115200,consume,ended,NULL,sink_session)==ESP_OK);assert(!flux_live_stop_sink("old-session"));collect("7,8\n",true);assert(clock_us>=35000000&&sink_lines==1&&sink_ended==1&&!failure[0]&&!flux_live_busy());
 free(ring);puts("PASS actual UART handlers: reserved/fractional/missing pins, memory/task/driver failure, one active session, bounded buffer/cursors, 24-line response, lease expiry, oversized line and sequence wrap");
}
'''
with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);headers=root/'include';headers.mkdir();(headers/'common.h').write_text(STUB,encoding='utf-8')
    for name in ('freertos/FreeRTOS.h','freertos/task.h','esp_heap_caps.h','esp_timer.h','esp_random.h','driver/uart.h','esp_http_server.h'):
        p=headers/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('#include "common.h"\n')
    if os.name=='nt':
        cjson=Path(os.environ['FLUX_TEST_CJSON_SOURCE']);shutil.copy2(cjson.with_suffix('.h'),headers/'cJSON.h');libs=[str(cjson)]
    else:(headers/'cJSON.h').write_text('#include <cjson/cJSON.h>\n');libs=['-lcjson']
    source=root/'test.c';source.write_text((ROOT/'firmware/main/live_capture.c').read_text(encoding='utf-8')+'\n'+HARNESS,encoding='utf-8');exe=root/('test.exe' if os.name=='nt' else 'test');compiler=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
    subprocess.run(compiler+['-std=gnu11','-Wall','-Werror','-Wno-unused-function','-Wno-unused-variable','-I'+str(headers),'-I'+str(ROOT/'firmware/main'),str(source),'-o',str(exe)]+libs,check=True,timeout=180);subprocess.run([str(exe)],check=True,timeout=30)
