"""Compile the real stream policy; fault-inject the public SDK API boundary.

Parser/SDK callback semantics are separately tested with actual pinned SDK C.
No device, firmware installation or network transfer is performed here.
"""
import json, os, subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HEADER=r'''
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
typedef int esp_err_t;
typedef struct Client *esp_http_client_handle_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_INVALID_ARG 0x102
#define ESP_ERR_INVALID_STATE 0x103
#define ESP_ERR_INVALID_SIZE 0x104
#define ESP_ERR_TIMEOUT 0x107
#define ESP_ERR_HTTP_EAGAIN 0x7007
#define ESP_ERR_HTTP_READ_TIMEOUT 0x700b
#define ESP_ERR_HTTP_FETCH_HEADER 0x7004
#define ESP_ERR_HTTP_INCOMPLETE_DATA 0x700c
#define ESP_ERR_HTTP_MAX_REDIRECT 0x7001
#define HTTP_TRANSPORT_OVER_SSL 2
int esp_http_client_set_timeout_ms(esp_http_client_handle_t,int);
int esp_http_client_get_transport_type(esp_http_client_handle_t);
int esp_http_client_open(esp_http_client_handle_t,int);
int64_t esp_http_client_fetch_headers(esp_http_client_handle_t);
int esp_http_client_get_status_code(esp_http_client_handle_t);
int esp_http_client_set_redirection(esp_http_client_handle_t);
int esp_http_client_close(esp_http_client_handle_t);
bool esp_http_client_is_chunked_response(esp_http_client_handle_t);
int64_t esp_http_client_get_content_length(esp_http_client_handle_t);
bool esp_http_client_is_complete_data_received(esp_http_client_handle_t);
int esp_http_client_read(esp_http_client_handle_t,char*,int);
'''
TEST=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "ota_stream.h"
struct Client {int unused;};
static int64_t now;
static size_t accepted;
static int error,reads,opens,closes,headers,redirects,timeouts,max_timeout;
static bool cancelled,complete,chunked;
static int transport=2,status=200;
static int64_t length=16;
static int header_again,redirect_count,downgrade_after,open_error,header_error;
typedef struct {int n;size_t accepted;int ms,error;bool cancel,complete;} step_t;
static step_t steps[100];static int count,next;
int64_t esp_timer_get_time(void){return now;}
void vTaskDelay(int ticks){now+=ticks*1000;}
int esp_http_client_set_timeout_ms(esp_http_client_handle_t c,int ms){assert(ms>0&&ms<=8000);timeouts++;if(ms>max_timeout)max_timeout=ms;return 0;}
int esp_http_client_get_transport_type(esp_http_client_handle_t c){return transport;}
int esp_http_client_open(esp_http_client_handle_t c,int n){assert(n==0);opens++;return open_error;}
int64_t esp_http_client_fetch_headers(esp_http_client_handle_t c){headers++;if(header_again){header_again--;now+=2000000;return -ESP_ERR_HTTP_EAGAIN;}return header_error?-1:length;}
int esp_http_client_get_status_code(esp_http_client_handle_t c){return redirects<redirect_count?302:status;}
int esp_http_client_set_redirection(esp_http_client_handle_t c){redirects++;if(redirects==downgrade_after)transport=1;return 0;}
int esp_http_client_close(esp_http_client_handle_t c){closes++;return 0;}
bool esp_http_client_is_chunked_response(esp_http_client_handle_t c){return chunked;}
int64_t esp_http_client_get_content_length(esp_http_client_handle_t c){return length;}
bool esp_http_client_is_complete_data_received(esp_http_client_handle_t c){return complete;}
int esp_http_client_read(esp_http_client_handle_t c,char *data,int capacity){
 assert(next<count&&capacity==1024);reads++;step_t s=steps[next++];
 now+=s.ms*1000LL;accepted+=s.accepted;error=s.error;cancelled=s.cancel;complete=s.complete;return s.n;
}
static bool cancel(void *p){return cancelled;}
static int payload_error(void *p){return error;}
static size_t received(void *p){return accepted;}
static ota_stream_policy_t policy;
static struct Client client;
static void reset(void){now=accepted=error=reads=opens=closes=headers=redirects=timeouts=max_timeout=count=next=0;cancelled=complete=chunked=false;transport=2;status=200;length=16;header_again=redirect_count=downgrade_after=open_error=header_error=0;policy=(ota_stream_policy_t){.cancelled=cancel,.error=payload_error,.received=received,.expected=16,.deadline_us=1200000000};}
static void add(int n,size_t bytes,int ms,int e,bool cancel,bool done){steps[count++]=(step_t){n,bytes,ms,e,cancel,done};}
static int run(void){return ota_stream_receive(&client,&policy);}
int main(void){
 reset();add(8,8,10,0,false,false);add(-ESP_ERR_HTTP_EAGAIN,0,2000,0,false,false);add(8,8,10,0,false,true);assert(run()==0&&opens==1&&reads==3&&accepted==16);
 reset();header_again=2;add(16,16,1,0,false,true);assert(run()==0&&opens==1&&headers==3);
 reset();for(int i=0;i<30;i++)add(-ESP_ERR_HTTP_EAGAIN,0,2000,0,false,false);assert(run()==ESP_ERR_HTTP_READ_TIMEOUT&&reads==30);
 reset();policy.deadline_us=3000000;add(-ESP_ERR_HTTP_EAGAIN,0,2000,0,false,false);add(-ESP_ERR_HTTP_EAGAIN,0,1000,0,false,false);assert(run()==ESP_ERR_TIMEOUT&&reads==2);
 reset();policy.deadline_us=1;now=1;assert(run()==ESP_ERR_TIMEOUT&&opens==0);
 reset();cancelled=true;assert(run()==ESP_ERR_INVALID_STATE&&opens==0);
 reset();add(8,8,1,0,true,false);assert(run()==ESP_ERR_INVALID_STATE&&reads==1);
 reset();add(8,8,1,77,false,false);assert(run()==77&&reads==1);
 reset();add(-1,0,1,0,false,false);assert(run()==ESP_FAIL&&reads==1);
 reset();add(0,0,1,0,false,false);assert(run()==ESP_ERR_HTTP_INCOMPLETE_DATA);
 reset();add(8,8,1,0,false,true);assert(run()==ESP_ERR_INVALID_SIZE);
 reset();add(17,17,1,0,false,true);assert(run()==ESP_ERR_INVALID_SIZE);
 reset();length=15;assert(run()==ESP_ERR_INVALID_SIZE&&reads==0);
 reset();chunked=true;length=0;add(16,16,1,0,false,false);add(1,0,1,0,false,true);assert(run()==0&&reads==2);
 reset();accepted=16;complete=true;assert(run()==0&&reads==0);
 reset();redirect_count=2;add(16,16,1,0,false,true);assert(run()==0&&opens==3&&closes==2&&redirects==2);
 reset();redirect_count=1;downgrade_after=1;assert(run()==ESP_ERR_INVALID_ARG&&opens==1);
 reset();redirect_count=11;assert(run()==ESP_ERR_HTTP_MAX_REDIRECT&&redirects==10&&opens==11);
 reset();status=503;assert(run()==0&&reads==0); /* Caller owns HTTP retry policy. */
 reset();open_error=91;assert(run()==91&&reads==0);
 reset();header_error=1;assert(run()==ESP_ERR_HTTP_FETCH_HEADER);
 reset();assert(ota_stream_receive(NULL,&policy)==ESP_ERR_INVALID_ARG);
 puts("PASS real stream policy: same-connection EAGAIN resume, bounded stall/deadline/cancel, payload error/FIN/truncation, cached body, chunk trailer, HTTPS redirects and HTTP status isolation");
}
'''
with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);(root/'freertos').mkdir()
    (root/'esp_http_client.h').write_text(HEADER)
    (root/'esp_timer.h').write_text('#include <stdint.h>\nint64_t esp_timer_get_time(void);\n')
    (root/'freertos/FreeRTOS.h').write_text('')
    (root/'freertos/task.h').write_text('void vTaskDelay(int);\n')
    (root/'test.c').write_text(TEST)
    exe=root/('stream.exe' if os.name=='nt' else 'stream')
    cmd=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
    cmd+=['-std=gnu11','-Wall','-Werror','-Wno-unused-parameter','-I',str(root),'-I',str(ROOT/'firmware/main'),str(ROOT/'firmware/main/ota_stream.c'),str(root/'test.c'),'-o',str(exe)]
    subprocess.run(cmd,check=True,timeout=180)
    subprocess.run([str(exe)],check=True,timeout=30)
