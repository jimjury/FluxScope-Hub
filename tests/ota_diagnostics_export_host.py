"""Production OTA snapshot serialization with real cJSON and simulated SDK errors."""
import ast,json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'firmware/main/ota.c').read_text(encoding='utf-8')
tree=ast.parse((ROOT/'tests/ota_https_session_host.py').read_text(encoding='utf-8'))
stub=next(ast.literal_eval(node.value) for node in tree.body if isinstance(node,ast.Assign) and any(isinstance(target,ast.Name) and target.id=='STUB' for target in node.targets))
context=source[source.index('typedef struct {uint8_t *buffer;'):source.index('} http_context_t;')+len('} http_context_t;')]
diagnostics=source[source.index('/* OTA HTTP diagnostics begin'):source.index('/* OTA HTTP diagnostics end */')]
serializer=source[source.index('static void add_http_diagnostics('):source.index('static esp_err_t http_event(')]
event=source[source.index('static esp_err_t http_event('):source.index('/* One session belongs')]
extra=r'''
#define HUB_VERSION "1.2.29"
#define HUB_BUILD_SHA "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
static char s_latest_version[]="1.2.30",s_latest_commit[]="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
#define MALLOC_CAP_SPIRAM 4
static bool snapshot_oom;
static bool operation_busy;
static bool flux_ota_busy(void){return operation_busy;}
static void *heap_caps_malloc(size_t n,int flags){assert(flags==(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));return snapshot_oom?NULL:malloc(n);}
static const char *esp_err_to_name(int error){return error==ESP_OK?"ESP_OK":"ESP_ERR_HTTP_CONNECT";}
'''
test=r'''
int main(void){
 begin_http_operation(true);
 esp_http_client_config_t config={.buffer_size=4096,.keep_alive_enable=true};
 esp_http_client_handle_t client=esp_http_client_init(&config);
 http_context_t context={.expected=1219929,.destination=OTA_HOST_MIRROR};
 client->tls_error=ESP_ERR_ESP_TLS_CANNOT_RESOLVE_HOSTNAME;
 record_http_request("https://private.example/api/ota/hub-fw-1.2.30/FluxScope-Hub-web.bin?token=private-token",&context,client,ESP_ERR_HTTP_CONNECT,0,-1,100000,1,false);
 context.destination=OTA_HOST_CDN;context.redirects=1;context.response_seen=true;client->tls_error=0x801a;client->tls_code=-9984;client->tls_flags=8;
 record_http_request(OTA_RELEASE_BASE "hub-fw-1.2.30/FluxScope-Hub-web.bin",&context,client,ESP_ERR_HTTP_CONNECT,302,-1,110000,1,false);
 esp_http_client_cleanup(client);
 cJSON *json=cJSON_CreateObject();add_http_diagnostics(json);
 char *text=cJSON_PrintUnformatted(json);assert(text);puts(text);free(text);cJSON_Delete(json);
 snapshot_oom=true;json=cJSON_CreateObject();add_http_diagnostics(json);
 const cJSON *diag=cJSON_GetObjectItemCaseSensitive(json,"ota_http");assert(cJSON_IsFalse(cJSON_GetObjectItemCaseSensitive(diag,"available"))&&!cJSON_GetObjectItemCaseSensitive(diag,"requests"));cJSON_Delete(json);
 snapshot_oom=false;assert(s_http_history.count==2&&ota_history_at(&s_http_history,0)->tls_error==ESP_ERR_ESP_TLS_CANNOT_RESOLVE_HOSTNAME);
 operation_busy=true;json=cJSON_CreateObject();add_http_diagnostics(json);diag=cJSON_GetObjectItemCaseSensitive(json,"ota_http");assert(cJSON_IsFalse(cJSON_GetObjectItemCaseSensitive(diag,"available"))&&cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(diag,"busy"))&&!cJSON_GetObjectItemCaseSensitive(diag,"requests"));cJSON_Delete(json);assert(s_http_history.count==2);
}
'''
compiler=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory);program=work/'test.c';exe=work/('test.exe' if os.name=='nt' else 'test')
    cjson_source=os.environ.get('FLUX_TEST_CJSON_SOURCE')
    include='#include "cJSON.h"\n' if cjson_source else '#include <cjson/cJSON.h>\n'
    program.write_text(include+stub.replace('/* HOST_HTTP_CONTEXT */',context)+extra+diagnostics+serializer+event+test,encoding='utf-8')
    args=compiler+['-std=gnu11','-Wall','-Werror','-Wno-unused-function','-Wno-unused-parameter','-Wno-unused-variable','-I',str(ROOT/'firmware/main'),str(program)]
    args+=['-I',str(Path(cjson_source).parent),cjson_source] if cjson_source else ['-lcjson']
    subprocess.run(args+['-o',str(exe)],check=True,timeout=180)
    result=subprocess.run([str(exe)],capture_output=True,text=True,check=True,timeout=30)
    raw=result.stdout.strip();report=json.loads(raw);trace=report['ota_http'];rows=trace['requests']
    assert trace['schema']==1 and trace['available'] and trace['firmware_version']=='1.2.29' and trace['current_target_version']=='1.2.30'
    assert len(rows)==2 and rows[0]['cause']=='dns' and rows[1]['cause']=='tls' and rows[1]['http_status']==302
    assert rows[0]['tls_error']==32769 and rows[1]['tls_error']==32794 and rows[1]['tls_code']==-9984 and rows[1]['tls_flags']==8
    assert rows[0]['received_bytes']==rows[1]['received_bytes']==0 and rows[1]['expected_bytes']==1219929
    assert rows[0]['source']=='mirror' and rows[1]['source']=='release' and rows[1]['destination']=='github-cdn'
    assert rows[0]['started_ms']==100 and rows[1]['started_ms']==110 and rows[1]['elapsed_ms']==13
    assert not any(secret in raw for secret in ('private.example','private-token','https://','Location','Authorization'))
    assert rows[0]['response_seen'] is False and rows[1]['response_seen'] is True
    assert rows[0]['transport_error']==28674 and rows[0]['post_error']==0
    assert set(rows[0])=={'sequence','operation','action','started_ms','source','file','destination','cause','attempt','reused','redirects','http_status','response_seen','error','transport_error','post_error','error_name','socket_errno','tls_error','tls_code','tls_flags','received_bytes','expected_bytes','content_length','elapsed_ms','internal_free_after','internal_largest_after'}
print('PASS actual C/cJSON snapshot: both failures and firmware/target identity, pre-cleanup TLS details, monotonic time, fixed field set without URLs/credentials, allocation failure stays unavailable and preserves history')
