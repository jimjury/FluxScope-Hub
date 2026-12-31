"""Compile actual recovery policies and transport classification with injected SDK outcomes."""
import os,json,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=(ROOT/'firmware/main/ota.c').read_text(encoding='utf-8');classification=s[s.index('static bool transfer_retryable('):s.index('static bool transfer_wait(')]
stub=r'''
#include <assert.h>
#include <stdio.h>
#include "recovery_policy.h"
typedef int esp_err_t;
enum{ESP_OK,ESP_ERR_NO_MEM,ESP_ERR_HTTP_CONNECT,ESP_ERR_HTTP_EAGAIN,ESP_ERR_HTTP_FETCH_HEADER,ESP_ERR_HTTP_INCOMPLETE_DATA,ESP_ERR_HTTP_READ_TIMEOUT,ESP_ERR_TIMEOUT,ESP_ERR_INVALID_CRC};
typedef struct{bool fatal_tls;int error;unsigned received,expected;}http_context_t;
static bool s_cancel;
'''
test=r'''
int main(void){
 flux_wifi_recovery_t wifi={0};assert(flux_wifi_due(&wifi,1,true,false,false));
 for(unsigned i=1;i<=100;i++){int64_t now=31536000000LL+i*100000;flux_wifi_failed(&wifi,now,false);unsigned shift=i>5?5:i-1;assert(wifi.next_ms==now+(2000LL<<shift));assert(!flux_wifi_due(&wifi,wifi.next_ms-1,true,false,false));assert(flux_wifi_due(&wifi,wifi.next_ms,true,false,false));assert(!flux_wifi_due(&wifi,wifi.next_ms,false,false,false));assert(!flux_wifi_due(&wifi,wifi.next_ms,true,true,false));assert(!flux_wifi_due(&wifi,wifi.next_ms,true,false,true));}
 assert(wifi.failures==32);flux_wifi_failed(&wifi,1,true);assert(!flux_wifi_due(&wifi,999999,true,false,false));flux_wifi_reset(&wifi);assert(!wifi.credentials_required&&wifi.failures==0);
 flux_ota_gate_t gate={0};assert(flux_ota_cancel(&gate));assert(!flux_ota_commit(&gate));assert(flux_ota_cancel(&gate));gate=(flux_ota_gate_t){0};assert(flux_ota_commit(&gate));assert(!flux_ota_cancel(&gate));
 http_context_t ctx={.expected=100,.received=20};assert(transfer_retryable(&ctx,ESP_ERR_HTTP_INCOMPLETE_DATA,200));assert(transfer_retryable(&ctx,ESP_OK,200));assert(transfer_retryable(&ctx,ESP_ERR_HTTP_CONNECT,0));
 for(int status=400;status<600;status++)assert(transfer_retryable(&ctx,ESP_OK,status)==(status==408||status==429||status==500||status==502||status==503||status==504));
 ctx.fatal_tls=true;assert(!transfer_retryable(&ctx,ESP_ERR_HTTP_CONNECT,0));ctx.fatal_tls=false;ctx.error=ESP_ERR_INVALID_CRC;assert(!transfer_retryable(&ctx,ESP_ERR_HTTP_CONNECT,503));ctx.error=0;assert(!transfer_retryable(&ctx,ESP_ERR_INVALID_CRC,200));assert(!transfer_retryable(&ctx,ESP_ERR_NO_MEM,0));s_cancel=true;assert(!transfer_retryable(&ctx,ESP_ERR_TIMEOUT,0));
 puts("PASS actual policies: 100 disconnects, 64-second cap, authentication/manual stop, long clock, serialized cancel/commit, transient-only transport retries");
}
'''
with tempfile.TemporaryDirectory() as temp:
 p=Path(temp);source=p/'test.c';source.write_text(stub+classification+test,encoding='utf-8');exe=p/('test.exe' if os.name=='nt' else 'test')
 compiler=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'));subprocess.run(compiler+['-std=gnu11','-Wall','-Werror','-I',str(ROOT/'firmware/main'),str(source),'-o',str(exe)],check=True,timeout=180);subprocess.run([str(exe)],check=True,timeout=20)
