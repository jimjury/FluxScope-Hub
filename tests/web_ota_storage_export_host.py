"""Production fixed-shape storage JSON with real cJSON; no board or credentials."""
import json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory)
    (work/'esp_err.h').write_text('#pragma once\ntypedef int esp_err_t;\n')
    (work/'esp_heap_caps.h').write_text('''#pragma once
#include <stddef.h>
#define MALLOC_CAP_SPIRAM 1
#define MALLOC_CAP_8BIT 2
void *heap_caps_malloc(size_t,int);
''')
    code=r'''
#include <assert.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include "web_ota_diag.h"
#include "esp_heap_caps.h"
#include "cJSON.h"
static int oom;
void *heap_caps_malloc(size_t n,int caps){assert(caps==(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT));return oom?NULL:malloc(n);}
void web_ota_get_diagnostics(web_ota_diag_t *s){memset(s,0,sizeof(*s));s->available=true;s->failed=true;s->error=-1;s->sys_errno=28;s->spiffs_error=-10001;s->slot='b';strcpy(s->stage,"write");strcpy(s->failed_stage,"write");strcpy(s->file,"fluxscope/index.html");strcpy(s->spiffs_operation,"write");s->quick_gc_reclaimed=18;s->failure_space=(web_ota_space_t){.valid=true,.free_pages=33,.deleted_pages=22220,.free_blocks=2,.internal_free=90000,.internal_largest=80000};}
const char *web_ota_spiffs_error_name(int e){return "SPIFFS_ERR_FULL";}
int main(void){cJSON *j=cJSON_CreateObject();web_ota_add_diagnostics(j);char *s=cJSON_PrintUnformatted(j);assert(s);puts(s);free(s);cJSON_Delete(j);oom=1;j=cJSON_CreateObject();web_ota_add_diagnostics(j);assert(cJSON_IsFalse(cJSON_GetObjectItem(cJSON_GetObjectItem(j,"web_storage"),"available")));cJSON_Delete(j);}
'''
    (work/'test.c').write_text(code)
    cjson=os.environ.get('FLUX_TEST_CJSON_SOURCE')
    cc=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
    exe=work/('test.exe' if os.name=='nt' else 'test')
    sources=['-I',str(Path(cjson).parent),cjson] if cjson else ['-I','/usr/include/cjson','-lcjson']
    subprocess.run(cc+['-std=gnu11','-UNDEBUG','-I',str(work),'-I',str(ROOT/'firmware/main'),str(work/'test.c'),str(ROOT/'firmware/main/web_ota_json.c'),*sources,'-o',str(exe)],check=True,timeout=180)
    raw=subprocess.check_output([str(exe)],text=True,timeout=30);r=json.loads(raw)['web_storage']
    assert r['schema']==1 and r['failed'] and r['sys_errno']==28 and r['spiffs_error']==-10001 and r['file']=='fluxscope/index.html'
    assert r['failure_space']['valid'] and r['failure_space']['free_pages']==33 and r['failure_space']['deleted_pages']==22220
    assert r['failure_space']['internal_largest']==80000 and r['quick_gc_reclaimed']==18
    assert all(r[k]==0 for k in ['legacy_files_removed','legacy_bytes_removed','legacy_files_kept'])
    assert len([k for k in r if k.endswith('_space') or k in ['before_clear','after_clear','before_gc','after_gc']])==6
    assert not any(k in raw for k in ['https://','password','Authorization','token','ssid'])
print('PASS storage JSON: native errno/SPIFFS codes, before/after/failure/final snapshots and bounded allocation failure')
