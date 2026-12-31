"""Exercise actual IDF 5.5.3 read/body C and actual http_parser before/after
the same CMake patch used by firmware. This is a host reproduction, not TLS
hardware validation. All upstream inputs are verified against pinned SHA256.
"""
import hashlib, json, os, shutil, subprocess, tempfile, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
INPUTS={
 'components/esp_http_client/esp_http_client.c':'b13fe33b1e63c1c3686ee8ea1072c6bdee994476c283885bc031fc0eb99a6767',
 'components/http_parser/http_parser.c':'c164edcb06099b026e7ed853ed4d25536e83b4463d5e79921b28621e16588455',
 'components/http_parser/http_parser.h':'21fcfe834198349472a878e0334dd74b8571fafc70c6dd701169f525dd463041'}
PREFIX=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <inttypes.h>
#include "http_parser.h"
typedef int esp_err_t,esp_log_level_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_LOGD(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
#define ESP_LOG_LEVEL(...) ((void)0)
#define ESP_LOG_WARN 1
#define ESP_LOG_DEBUG 0
#define HTTP_EVENT_ON_DATA 1
#define HTTP_EVENT_ERROR 2
#define HTTP_STATE_RES_ON_DATA_START 5
#define HTTP_METHOD_HEAD 2
#define ESP_ERR_HTTP_EAGAIN 0x7007
#define ERR_TCP_TRANSPORT_CONNECTION_TIMEOUT 0
#define ERR_TCP_TRANSPORT_CONNECTION_CLOSED_BY_FIN -1
typedef struct {char *data,*output_ptr,*orig_raw_data,*raw_data;int raw_len;} esp_http_buffer_t;
typedef struct {esp_http_buffer_t *buffer;int64_t data_process,content_length;bool is_chunked;} response_t;
typedef struct {int state;struct {int method;} connection_info;response_t *response;void *transport;int buffer_size_rx,timeout_ms;bool is_async,is_chunk_complete;int cache_data_in_fetch_hdr;http_parser *parser;http_parser_settings *parser_settings;} esp_http_client_t;
typedef esp_http_client_t *esp_http_client_handle_t;
typedef struct {int64_t data_process;esp_http_client_handle_t client;} esp_http_client_on_data_t;
static int reads,step,wire[10],count,callback_calls,reject;
static int http_dispatch_event(esp_http_client_handle_t c,int event,void *data,int len){if(event==HTTP_EVENT_ON_DATA){callback_calls++;return reject?77:0;}return 0;}
static int http_dispatch_event_to_event_loop(int event,void *data,int len){return 0;}
static int esp_transport_read(void *transport,char *data,int capacity,int timeout){assert(step<count);int n=wire[step++];reads++;if(n>0){assert(n<=capacity);memset(data,'x',n);}return n;}
static int esp_transport_translate_error(int value){return value;}
static void *esp_transport_get_error_handle(void *transport){return NULL;}
static void esp_http_client_cached_buf_cleanup(esp_http_buffer_t *buffer){free(buffer->orig_raw_data);buffer->orig_raw_data=buffer->raw_data=NULL;}
/* SDK_FUNCTIONS */
static int complete(http_parser *parser){esp_http_client_handle_t c=parser->data;c->is_chunk_complete=true;return 0;}
static void setup(esp_http_client_handle_t c,http_parser *parser,http_parser_settings *settings,response_t *response,esp_http_buffer_t *buffer,char *scratch){
 reads=step=count=callback_calls=reject=0;*buffer=(esp_http_buffer_t){.data=scratch};*response=(response_t){.buffer=buffer,.content_length=32};*settings=(http_parser_settings){.on_body=http_on_body,.on_message_complete=complete};*c=(esp_http_client_t){.state=5,.response=response,.buffer_size_rx=4096,.timeout_ms=2000,.parser=parser,.parser_settings=settings};http_parser_init(parser,HTTP_RESPONSE);parser->data=c;
 const char *header="HTTP/1.1 200 OK\r\nContent-Length: 32\r\n\r\n";assert(http_parser_execute(parser,settings,header,strlen(header))==strlen(header));
}
int main(void){
 char scratch[4096],out[64];esp_http_buffer_t buffer;response_t response;http_parser parser;http_parser_settings settings;esp_http_client_t c;
 setup(&c,&parser,&settings,&response,&buffer,scratch);wire[count++]=16;wire[count++]=0;wire[count++]=16;
 assert(esp_http_client_get_data(&c)==16);assert(esp_http_client_get_data(&c)==0);
#if PATCHED
 assert(HTTP_PARSER_ERRNO(&parser)==HPE_OK);assert(esp_http_client_get_data(&c)==16&&esp_http_client_is_complete_data_received(&c));
#else
 assert(HTTP_PARSER_ERRNO(&parser)==HPE_INVALID_EOF_STATE);
#endif
 setup(&c,&parser,&settings,&response,&buffer,scratch);wire[count++]=16;wire[count++]=0;wire[count++]=16;
 assert(esp_http_client_read(&c,out,32)==16);assert(HTTP_PARSER_ERRNO(&parser)==HPE_OK);assert(esp_http_client_read(&c,out+16,16)==16);assert(esp_http_client_is_complete_data_received(&c)&&callback_calls==2);
 setup(&c,&parser,&settings,&response,&buffer,scratch);wire[count++]=16;wire[count++]=16;reject=1;
 int result=esp_http_client_read(&c,out,32);
#if PATCHED
 assert(result==ESP_FAIL&&reads==1&&callback_calls==1&&!esp_http_client_is_complete_data_received(&c)&&HTTP_PARSER_ERRNO(&parser)==HPE_CB_body);
#else
 assert(result==32&&reads==2&&callback_calls==2&&esp_http_client_is_complete_data_received(&c));
#endif
 setup(&c,&parser,&settings,&response,&buffer,scratch);wire[count++]=0;
 assert(esp_http_client_read(&c,out,16)==-ESP_ERR_HTTP_EAGAIN&&HTTP_PARSER_ERRNO(&parser)==HPE_OK);
 setup(&c,&parser,&settings,&response,&buffer,scratch);wire[count++]=-1;
 assert(esp_http_client_read(&c,out,16)==ESP_FAIL&&!esp_http_client_is_complete_data_received(&c));
 printf("PASS actual pinned IDF/parser patched=%d: zero-read EOF, native EAGAIN resume, callback cancellation and FIN boundaries\n",PATCHED);
}
'''

def functions(source):
    a=source.index('static int http_on_body(');b=source.index('static int http_on_message_complete',a)
    c=source.index('static int esp_http_client_get_data(')
    d=source.index('\nesp_err_t esp_http_client_perform(',c)
    return source[a:b]+source[c:d]

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder);sdk=Path(os.environ.get('IDF_PATH',''))
    for name,digest in INPUTS.items():
        local=sdk/name
        if local.is_file():data=local.read_bytes()
        else:
            with urllib.request.urlopen('https://raw.githubusercontent.com/espressif/esp-idf/v5.5.3/'+name,timeout=45) as r:data=r.read(500000)
        assert hashlib.sha256(data).hexdigest()==digest, 'Pinned SDK input mismatch: '+name
        (root/Path(name).name).write_bytes(data)
    patch=ROOT/'firmware/main/http_client_checked_read.cmake'
    runner=root/'patch.cmake'
    runner.write_text(f'include("{patch.as_posix()}")\nflux_patch_http_client("{(root/"esp_http_client.c").as_posix()}" "{(root/"checked.c").as_posix()}")\n')
    subprocess.run([os.environ.get('CMAKE','cmake'),'-P',str(runner)],check=True,timeout=30)
    for patched in (False,True):
        source=(root/('checked.c' if patched else 'esp_http_client.c')).read_text()
        test=root/'test.c';test.write_text(PREFIX.replace('/* SDK_FUNCTIONS */',functions(source)))
        exe=root/('test.exe' if os.name=='nt' else 'test')
        cmd=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
        cmd+=['-std=gnu11','-g','-UNDEBUG','-DPATCHED='+str(int(patched)),'-I',str(root),str(test),str(root/'http_parser.c'),'-o',str(exe)]
        subprocess.run(cmd,check=True,timeout=180)
        subprocess.run([str(exe)],check=True,timeout=30)
    # Patch must fail closed on an unknown source instead of silently omitting a guard.
    (root/'esp_http_client.c').write_text('/* unknown SDK */')
    bad=subprocess.run([os.environ.get('CMAKE','cmake'),'-P',str(runner)],capture_output=True,timeout=30)
    assert bad.returncode!=0
