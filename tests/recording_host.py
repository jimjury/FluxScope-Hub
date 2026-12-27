"""Production recorder state/queue/trigger/file I/O under deterministic SDK stubs.

Real filesystem and SHA readback; not SD electrical, power-loss or throughput evidence.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
tree=ast.parse((ROOT/'tests/sd_resources_host.py').read_text(encoding='utf-8'))
COMMON=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='COMMON' for t in n.targets))
COMMON=COMMON.replace('static int xTaskCreate(void(*fn)(void*),const char*n,int stack,void*arg,int priority,void*out){if(task_failure)return 0;fn(arg);return pdPASS;}',
'''static void(*scheduled_writer)(void*);static void *scheduled_context;
static int xTaskCreate(void(*fn)(void*),const char*n,int stack,void*arg,int priority,void*out){if(task_failure)return 0;scheduled_writer=fn;scheduled_context=arg;return pdPASS;}''')
COMMON=COMMON.replace('static uint32_t esp_random(void){return 12345;}','static uint32_t random_counter=12345;static uint32_t esp_random(void){return ++random_counter;}')
COMMON=COMMON.replace('static size_t host_fwrite(const void *p,size_t size,size_t count,FILE *stream){return write_failure?0:fwrite(p,size,count,stream);}',
'''static int write_calls,fail_write_after;
static size_t host_fwrite(const void *p,size_t size,size_t count,FILE *stream){write_calls++;return write_failure||(fail_write_after&&write_calls>=fail_write_after)?0:fwrite(p,size,count,stream);}''')
EXTRA=r'''
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
#define pdMS_TO_TICKS(n) (n)
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define taskENTER_CRITICAL(p) ((void)(p))
#define taskEXIT_CRITICAL(p) ((void)(p))
static int fail_alloc,sd_owned,begin_calls,source_failure;
static void *heap_caps_calloc(size_t n,size_t size,int caps){return fail_alloc?NULL:calloc(n,size);}
typedef struct{uint8_t *storage;size_t size,capacity,head,count;}StaticQueue_t;
typedef StaticQueue_t *QueueHandle_t;
static void(*source_pump)(void);
static QueueHandle_t xQueueCreateStatic(size_t capacity,size_t size,uint8_t *storage,StaticQueue_t *q){*q=(StaticQueue_t){.storage=storage,.size=size,.capacity=capacity};return q;}
static int xQueueSend(QueueHandle_t q,const void *item,int ticks){if(q->count==q->capacity)return 0;memcpy(q->storage+((q->head+q->count)%q->capacity)*q->size,item,q->size);q->count++;return pdTRUE;}
static unsigned uxQueueMessagesWaiting(QueueHandle_t q){return q->count;}
static int xQueueReceive(QueueHandle_t q,void *out,int ticks){if(!q->count&&source_pump)source_pump();if(!q->count){clock_value+=ticks*1000;return 0;}memcpy(out,q->storage+q->head*q->size,q->size);q->head=(q->head+1)%q->capacity;q->count--;return pdTRUE;}
static void vQueueDelete(QueueHandle_t q){memset(q,0,sizeof(*q));}
static void vTaskDelay(int ticks){clock_value+=ticks*1000;}
'''
TRANSPORT=r'''
static flux_live_sink_t test_sink;static flux_live_end_t test_end;static void *test_context;static bool source_active;
bool flux_live_busy(void){return source_active;}
esp_err_t flux_live_start_sink(int rx,int baud,flux_live_sink_t sink,flux_live_end_t end,void *context,char out[17]){if(source_failure)return ESP_FAIL;assert(rx==4&&baud==115200);test_sink=sink;test_end=end;test_context=context;strcpy(out,"0011223344556677");source_active=true;return ESP_OK;}
bool flux_live_stop_sink(const char *id){assert(!strcmp(id,"0011223344556677"));if(source_active){source_active=false;test_end("",test_context);}return true;}
esp_err_t flux_sd_record_begin(uint64_t budget){begin_calls++;if(sd_owned||free_space<budget+256*1024)return ESP_FAIL;sd_owned=1;return ESP_OK;}
void flux_sd_record_progress(uint32_t n){assert(sd_owned);}
void flux_sd_record_end(void){assert(sd_owned);sd_owned=0;}
'''
HARNESS=r'''
static const char *base_config="{\"action\":\"start\",\"name\":\"original recorder name\",\"source_id\":\"original-source\",\"fields\":[\"force\",\"speed\"],\"rx\":4,\"baud\":115200,\"max_seconds\":60,\"max_bytes\":262144,\"chunk_bytes\":65536}";
static int start_record(const char *body){httpd_req_t r={.body=body,.content_len=strlen(body)};flux_recording_control(&r);return r.status;}
static void stop_record(void){char body[160];snprintf(body,sizeof(body),"{\"action\":\"stop\",\"id\":\"%s\"}",status.id);assert(start_record(body)==200);}
static void finish(bool user){if(user)stop_record();if(source_active){source_active=false;test_end("",test_context);}scheduled_writer(scheduled_context);assert(!flux_recording_busy()&&!sd_owned);}
static void feed(uint32_t seq,const char *line){if(source_active&&!test_sink(seq,line,clock_value++,test_context)){source_active=false;test_end("",test_context);}}
static unsigned pumping,total_frames;
static void pump(void){if(!source_active)return;if(pumping>=total_frames){source_active=false;test_end("",test_context);return;}char raw[128];snprintf(raw,sizeof(raw),"%u,2.1234567890123457",pumping);feed(pumping++,raw);}
int main(void){
 const char *invalid="{\"action\":\"start\",\"name\":\"invalid\",\"source_id\":\"test\",\"fields\":[\"x\"],\"rx\":10,\"baud\":115200}";
 assert(start_record(invalid)==400&&begin_calls==0);
 fail_alloc=1;assert(start_record(base_config)==503&&!sd_owned);fail_alloc=0;
 free_space=0;assert(start_record(base_config)==409&&!sd_owned);free_space=1024ULL*1024*1024;
 task_failure=1;assert(start_record(base_config)==503&&!sd_owned&&!flux_recording_busy());task_failure=0;
 assert(start_record(base_config)==200&&sd_owned&&flux_recording_busy());assert(start_record(base_config)==409);
 assert(start_record("{\"action\":\"stop\",\"id\":\"old-id\"}")==409&&source_active);
 feed(0,"force,speed");feed(1,"1.2345678901234567,-2");feed(2,"3,4");finish(true);if(strcmp(status.state,"stopped")||status.committed!=2||status.chunks!=1)fprintf(stderr,"first recorder: state=%s reason=%s received=%u written=%u committed=%u chunks=%u bytes=%u\n",status.state,reason_name(status.reason),status.received,status.written,status.committed,status.chunks,status.bytes);assert(!strcmp(status.state,"stopped")&&status.committed==2&&status.chunks==1);
 const char *trigger="{\"action\":\"start\",\"name\":\"trigger-original\",\"source_id\":\"original-source\",\"fields\":[\"force\",\"speed\"],\"rx\":4,\"baud\":115200,\"max_seconds\":60,\"max_bytes\":65536,\"chunk_bytes\":65536,\"trigger\":{\"enabled\":true,\"field\":\"force\",\"direction\":\"above\",\"limit\":10,\"consecutive\":2,\"pre_samples\":3,\"post_samples\":2}}";
 assert(start_record(trigger)==200);const char *rows[]={"force,speed","1,2","2,3","11,4","12,5","13,6","14,7","99,8"};for(unsigned i=0;i<8;i++)feed(i,rows[i]);finish(false);assert(status.reason==R_WINDOW&&status.committed==6&&!strcmp(status.state,"completed"));
 assert(start_record(base_config)==200);for(unsigned i=0;i<129;i++)feed(i,"1,2");finish(false);assert(status.reason==R_QUEUE&&status.committed==128&&status.received==129&&!strcmp(status.state,"interrupted"));
 assert(start_record(base_config)==200);feed(0,"not,a,valid,frame");finish(false);assert(status.reason==R_FRAME&&status.committed==0&&!strcmp(status.state,"failed"));
 assert(start_record(base_config)==200);feed(0,"0x1p2,3");finish(false);assert(status.reason==R_FRAME&&status.committed==0);
 assert(start_record(base_config)==200);clock_value=((recording_t*)test_context)->started_us+61000000;finish(false);assert(status.reason==R_TIME&&!strcmp(status.state,"completed"));
 source_failure=1;assert(start_record(base_config)==503);scheduled_writer(scheduled_context);assert(!sd_owned&&!flux_recording_busy()&&status.reason==R_UART);source_failure=0;
 assert(start_record(base_config)==200);feed(0,"1,2");feed(1,"3,4");write_calls=0;fail_write_after=3;finish(true);assert(status.committed==0&&!strcmp(status.state,"interrupted"));fail_write_after=0;
 assert(start_record(base_config)==200);pumping=0;total_frames=2400;source_pump=pump;scheduled_writer(scheduled_context);source_pump=NULL;assert(!sd_owned&&!flux_recording_busy()&&status.chunks>=2&&status.committed==2400);
 httpd_req_t r={0};flux_recording_status(&r);assert(r.status==200&&!strstr(r.response,"\"active\":true"));
 puts("PASS actual recorder C: explicit start/stop, reserved GPIO/budget/alloc/task/source rejection, exact pre/post trigger, queue overflow, strict frames, time limit, partial writes, verified multi-chunk files and no observation restart");
 return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);headers=root/'include';headers.mkdir();common=COMMON+EXTRA
 if os.name=='nt':
  common=common.replace('#include <sys/stat.h>','#include <sys/stat.h>\n#include <direct.h>\n#include <io.h>\n#define mkdir(path,mode) _mkdir(path)').replace('flush_failure?-1:fsync(fd)','flush_failure?-1:_commit(fd)')
 (headers/'common.h').write_text(common,encoding='utf-8')
 for name in ('esp_http_server.h','freertos/FreeRTOS.h','freertos/task.h','freertos/queue.h','esp_heap_caps.h','esp_random.h','esp_timer.h'):
  p=headers/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('#include "common.h"\n')
 if os.name=='nt':
  cjson=Path(os.environ['FLUX_TEST_CJSON_SOURCE']);shutil.copy2(cjson.with_suffix('.h'),headers/'cJSON.h');libs=[str(cjson),'-lbcrypt']
 else:
  (headers/'cJSON.h').write_text('#include <cjson/cJSON.h>\n');libs=['-lcjson','-lmbedcrypto','-lm']
 p=headers/'mbedtls/sha256.h';p.parent.mkdir()
 p.write_text((ROOT/'tests/ota_windows_sha.h').read_text() if os.name=='nt' else '#include "/usr/include/mbedtls/sha256.h"\n#include <mbedtls/version.h>\n#if MBEDTLS_VERSION_MAJOR < 3\n#define mbedtls_sha256_starts mbedtls_sha256_starts_ret\n#define mbedtls_sha256_update mbedtls_sha256_update_ret\n#define mbedtls_sha256_finish mbedtls_sha256_finish_ret\n#endif\n')
 source=(ROOT/'firmware/main/recording.c').read_text(encoding='utf-8')
 source=source.replace('if(ferror(f)||bytes!=expected||mbedtls_sha256_finish(&hash,digest))good=false;', 'if(ferror(f)||bytes!=expected||mbedtls_sha256_finish(&hash,digest)){fprintf(stderr,"readback details bytes=%u expected=%u ferror=%d good=%d\\n",bytes,expected,ferror(f),good);good=false;}')
 source=source.replace('if(good&&(!hash_file(temp,c->part_bytes,actual)||strcmp(expected,actual)))good=false;', 'if(good&&(!hash_file(temp,c->part_bytes,actual)||strcmp(expected,actual))){fprintf(stderr,"chunk readback failed: expected=%s actual=%s bytes=%u errno=%d\\n",expected,actual,c->part_bytes,errno);good=false;}')
 source=source.replace('struct stat old;if(good&&(stat(path,&old)==0||rename(temp,path)))good=false;', 'struct stat old;if(good&&(stat(path,&old)==0||rename(temp,path))){fprintf(stderr,"chunk rename failed errno=%d\\n",errno);good=false;}')
 source=source.replace('/* Explicit autonomous UART', '#include "live_capture.h"\n#include "sd_resources.h"\n'+TRANSPORT+'\n/* Explicit autonomous UART',1)
 source='#define FLUX_RECORD_ROOT '+json.dumps((root/'recordings').as_posix())+'\n'+source+'\n'+HARNESS
 (root/'test.c').write_text(source,encoding='utf-8');exe=root/('test.exe' if os.name=='nt' else 'test');cc=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
 subprocess.run(cc+['-std=gnu11','-Wall','-Werror','-Wno-unused-function','-Wno-unused-variable','-Wno-misleading-indentation','-I'+str(headers),'-I'+str(ROOT/'firmware/main'),str(root/'test.c'),'-o',str(exe)]+libs,check=True,timeout=180)
 subprocess.run([str(exe)],check=True,timeout=30)
 manifests=list((root/'recordings').glob('*.json'));assert len(manifests)>=8
 trigger=next(json.loads(p.read_text()) for p in manifests if json.loads(p.read_text())['name']=='trigger-original')
 assert trigger['trigger']['seq']==4 and trigger['trigger']['first_matching_seq']==3
 samples=[]
 for index in manifests:
  manifest=json.loads(index.read_text());total=0;count=0
  for part in manifest['chunks']:
   raw=(root/'recordings'/('record-'+manifest['id']+'-'+str(part['index']).zfill(5)+'.jsonl')).read_bytes()
   assert hashlib.sha256(raw).hexdigest()==part['sha256'] and len(raw)==part['bytes']
   rows=[json.loads(line) for line in raw.splitlines()];assert len(rows)==part['samples'];total+=len(raw);count+=len(rows)
   if manifest['name']=='trigger-original':samples.extend(rows)
  assert total==manifest['committed_bytes'] and count==manifest['committed_samples']
 assert [p['seq'] for p in samples]==[1,2,3,4,5,6]
 assert [p['line'] for p in samples]==['1,2','2,3','11,4','12,5','13,6','14,7']
 print('PASS independent Python verification: exact trigger coordinates/raw lines, chunk counts, committed bytes and SHA256 of every committed file')
