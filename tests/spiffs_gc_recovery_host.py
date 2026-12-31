"""Actual IDF-pinned SPIFFS + production GC adapter; RAM images only.

Default fixture is generated, public and credential-free. Optional
FLUX_SPIFFS_PRIVATE_IMAGE is read-only and must never be committed.
"""
import json,os,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
VENDOR=ROOT/'tests/vendor/spiffs'
with tempfile.TemporaryDirectory(prefix='flux-spiffs-') as folder:
    build=Path(folder)
    config='''#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8_t;typedef int8_t s8_t;typedef uint16_t u16_t;typedef int16_t s16_t;typedef uint32_t u32_t;typedef int32_t s32_t;
#define SPIFFS_OBJ_NAME_LEN 64
#define SPIFFS_OBJ_META_LEN 4
#define SPIFFS_USE_MAGIC 1
#define SPIFFS_USE_MAGIC_LENGTH 1
#define SPIFFS_GC_MAX_RUNS 10
#define SPIFFS_BUFFER_HELP 1
#define SPIFFS_TEST_VISUALISATION 0
#define SPIFFS_IX_MAP 0
#include "spiffs_config_upstream.h"
'''
    (build/'spiffs_config.h').write_text(config)
    (build/'params_test.h').write_text('/* Explicit host configuration. */\n')
    (build/'esp_err.h').write_text('#pragma once\ntypedef int esp_err_t;\n')
    (build/'esp_partition.h').write_text('''#pragma once
#include <stddef.h>
#include "esp_err.h"
#define ESP_PARTITION_TYPE_DATA 1
#define ESP_PARTITION_SUBTYPE_DATA_SPIFFS 2
typedef struct {int type,subtype;} esp_partition_t;
''')
    cc=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
    sources=[VENDOR/n for n in ['spiffs_nucleus.c','spiffs_hydrogen.c','spiffs_gc.c','spiffs_cache.c','spiffs_check.c']]
    original=sources[0].read_text()
    before='    SPIFFS_HAL_ERASE(fs, addr, SPIFFS_CFG_PHYS_ERASE_SZ(fs));'
    after='    res = SPIFFS_HAL_ERASE(fs, addr, SPIFFS_CFG_PHYS_ERASE_SZ(fs));\n    SPIFFS_CHECK_RES(res);'
    assert original.count(before)==1
    (build/'spiffs_nucleus_checked.c').write_text(original.replace(before,after))
    sources[0]=build/'spiffs_nucleus_checked.c'
    exe=build/('test.exe' if os.name=='nt' else 'test')
    subprocess.run(cc+['-std=gnu11','-O1','-UNDEBUG','-I'+str(build),'-I'+str(VENDOR),'-I'+str(ROOT/'firmware/main'),str(ROOT/'tests/spiffs_gc_recovery.c'),*map(str,sources),'-o',str(exe)],check=True,timeout=180)
    for image in [None]+([os.environ['FLUX_SPIFFS_PRIVATE_IMAGE']] if os.environ.get('FLUX_SPIFFS_PRIVATE_IMAGE') else []):
        print('Fixture: '+('private read-only RAM copy' if image else 'generated age-skewed fragmented NOR'),flush=True)
        for mode in ['baseline','fixed','erase-fault','write-fault','foreign']:
            result=subprocess.run([str(exe),mode]+([image] if image else []),capture_output=True,text=True,timeout=180)
            print(result.stdout,flush=True)
            if result.returncode:raise RuntimeError(mode+' failed: '+result.stderr)
