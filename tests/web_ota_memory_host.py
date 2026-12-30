"""Execute the actual web archive parser against files and PSRAM-shaped memory.
Linux CI: gcc and libmbedtls-dev; generated archives only, no device/assets.
"""
from pathlib import Path
import hashlib,re,struct,subprocess,tempfile,os,json,sys
ROOT=Path(__file__).resolve().parents[1]
COMMON=r'''
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <assert.h>
#include <sys/stat.h>
#include <dirent.h>
#include <unistd.h>
#include <time.h>
#include <errno.h>
void web_ota_note_spiffs_error(const char *,int);
static int64_t esp_timer_get_time(void){return (int64_t)clock()*1000000/CLOCKS_PER_SEC;}
#define ESP_LOGI(...) ((void)0)
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_INVALID_SIZE 2
#define ESP_ERR_NO_MEM 3
#define ESP_ERR_INVALID_ARG 4
#define ESP_ERR_INVALID_STATE 5
#define ESP_ERR_NVS_NOT_FOUND 6
#define MALLOC_CAP_INTERNAL 1
#define MALLOC_CAP_SPIRAM 2
#define MALLOC_CAP_8BIT 4
typedef void *TaskHandle_t;
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define taskENTER_CRITICAL(x) ((void)0)
#define taskEXIT_CRITICAL(x) ((void)0)
static TaskHandle_t xTaskGetCurrentTaskHandle(void){return (void*)1;}
static size_t heap_caps_get_free_size(int caps){return 100000;}
static size_t heap_caps_get_largest_free_block(int caps){return 90000;}
static int fail_gc;
static int esp_spiffs_gc(const char *label,size_t bytes){return fail_gc?-77:0;}
#define ESP_PARTITION_SUBTYPE_APP_OTA_0 0
#define ESP_PARTITION_SUBTYPE_APP_OTA_1 1
#define ESP_OTA_IMG_UNDEFINED 0
#define ESP_OTA_IMG_PENDING_VERIFY 1
#define ESP_OTA_IMG_VALID 2
#define ESP_LOGE(...) ((void)0)
typedef struct {int subtype;} esp_partition_t;
typedef int esp_ota_img_states_t;
typedef struct {char version[32];} esp_app_desc_t;
static esp_partition_t running={0},target={1};
static esp_app_desc_t app={"1.2.20"};
static const esp_partition_t *esp_ota_get_running_partition(void){return &running;}
static const esp_partition_t *esp_ota_get_next_update_partition(void *p){return &target;}
static const esp_app_desc_t *esp_app_get_description(void){return &app;}
static int esp_ota_get_state_partition(const esp_partition_t *p,int *s){*s=0;return 0;}
static int esp_ota_mark_app_invalid_rollback_and_reboot(void){assert(!"unexpected rollback");return -1;}
static int low_space;
static int esp_spiffs_info(const char *label,size_t *total,size_t *used){*total=0x900000;*used=low_space?0x800000:0;return 0;}
static size_t host_strlcpy(char *d,const char *s,size_t cap){size_t n=strlen(s);if(cap){size_t k=n<cap-1?n:cap-1;memcpy(d,s,k);d[k]=0;}return n;}
#define strlcpy host_strlcpy
typedef int nvs_handle_t;
#define NVS_READWRITE 1
#define NVS_READONLY 0
static char identity[80];static int fail_commit,fail_write,fail_close,fail_buffer,fail_alloc,read_opens,fail_flush,hidden_close,corrupt_readback,fail_read_close;
static FILE *read_handle;
static int nvs_open(const char *ns,int mode,nvs_handle_t *h){*h=1;return 0;}
static int nvs_erase_key(nvs_handle_t h,const char *key){identity[0]=0;return 0;}
static int nvs_commit(nvs_handle_t h){return fail_commit?-1:0;}
static void nvs_close(nvs_handle_t h){}
static int nvs_set_str(nvs_handle_t h,const char *k,const char *v){strlcpy(identity,v,sizeof(identity));return 0;}
static int nvs_get_str(nvs_handle_t h,const char *k,char *v,size_t *n){strlcpy(v,identity,*n);return 0;}
static size_t host_write(const void *p,size_t n,size_t c,FILE *f){if(fail_write){errno=ENOSPC;web_ota_note_spiffs_error("write",-10001);return 0;}return fwrite(p,n,c,f);}
#define fwrite host_write
static FILE *host_open(const char *path,const char *mode){if(!strcmp(mode,"rb")&&strstr(path,"/b/"))read_opens++;FILE *f=fopen(path,mode);if(!strcmp(mode,"rb"))read_handle=f;return f;}
#define fopen host_open
static int host_close(FILE *f){bool read=f==read_handle;if(read)read_handle=NULL;int rc=fclose(f);if(fail_close||hidden_close||(fail_read_close&&read)){errno=EIO;web_ota_note_spiffs_error("close",-20009);return hidden_close?0:EOF;}return rc;}
#define fclose host_close
static int host_flush(FILE *f){if(fail_flush){errno=EIO;web_ota_note_spiffs_error("flush",-20008);return EOF;}return fflush(f);}
#define fflush host_flush
static size_t host_read(void *p,size_t n,size_t c,FILE *f){size_t got=fread(p,n,c,f);if(corrupt_readback&&got)((unsigned char*)p)[0]^=1;return got;}
#define fread host_read
static int host_buffer(FILE *f,char *buffer,int mode,size_t n){return fail_buffer?1:setvbuf(f,buffer,mode,n);}
#define setvbuf host_buffer
static void *host_malloc(size_t n){return fail_alloc?NULL:malloc(n);}
static void *host_calloc(size_t n,size_t size){return fail_alloc?NULL:calloc(n,size);}
#define malloc host_malloc
#define calloc host_calloc
'''
HARNESS=r'''
static size_t previous;static int callbacks;
static void progress(size_t completed,size_t total){assert(completed>=previous&&completed<=total);previous=completed;callbacks++;}
int main(int argc,char **argv){
 FILE *f=fopen(argv[1],"rb");assert(f);fseek(f,0,SEEK_END);size_t n=ftell(f);rewind(f);uint8_t *data=malloc(n);assert(fread(data,1,n,f)==n);fclose(f);
 assert(web_ota_prepare_memory("1.2.20","tested",data,n,progress)==ESP_OK);
 assert(read_opens==85+sizeof(required)/sizeof(*required));
 assert(callbacks==85&&previous==n&&!strcmp(identity,"1.2.20:tested"));
 assert(web_ota_prepare("1.2.20","tested",argv[1],n)==ESP_OK);
 assert(web_ota_prepare("1.2.20","tested",argv[1],n-1)!=ESP_OK);
 assert(web_ota_prepare_memory("1.2.20","tested",NULL,n,NULL)!=ESP_OK);
 assert(web_ota_prepare_memory("1.2.20","tested",data,11,NULL)!=ESP_OK);
 assert(web_ota_prepare_memory("1.2.20","bad-structure",data,n-1,NULL)!=ESP_OK);assert(!strcmp(identity,"1.2.20:tested"));assert(files_ok(WWW "/b"));
 fail_alloc=1;assert(web_ota_prepare_memory("1.2.20","allocation-failure",data,n,NULL)!=ESP_OK);fail_alloc=0;assert(!strcmp(identity,"1.2.20:tested"));
 FILE *duplicate=fopen(argv[2],"rb");assert(duplicate);fseek(duplicate,0,SEEK_END);size_t duplicate_size=ftell(duplicate);rewind(duplicate);uint8_t *duplicate_data=malloc(duplicate_size);assert(fread(duplicate_data,1,duplicate_size,duplicate)==duplicate_size);fclose(duplicate);
 assert(web_ota_prepare_memory("1.2.20","duplicate",duplicate_data,duplicate_size,NULL)!=ESP_OK);assert(!strcmp(identity,"1.2.20:tested"));free(duplicate_data);
 data[n-1]^=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);assert(!identity[0]);data[n-1]^=1;
 assert(web_ota_prepare_memory("1.2.20","tested",data,n-1,NULL)!=ESP_OK);assert(!identity[0]);
 uint8_t *extra=malloc(n+1);memcpy(extra,data,n);extra[n]=0;assert(web_ota_prepare_memory("1.2.20","tested",extra,n+1,NULL)!=ESP_OK);free(extra);
 uint8_t saved=data[50];data[50]='/';assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);data[50]=saved;
 fail_write=1;fail_close=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);assert(!identity[0]);fail_write=0;fail_close=0;
 web_ota_diag_t d;web_ota_get_diagnostics(&d);assert(d.failed&&!d.active&&!strcmp(d.failed_stage,"write")&&d.spiffs_error==-10001&&d.sys_errno==ENOSPC&&d.close_result==EOF&&d.close_errno==EIO&&d.failure_space.internal_largest==90000);
 fail_close=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);fail_close=0;assert(!identity[0]);
 web_ota_get_diagnostics(&d);assert(!strcmp(d.failed_stage,"close")&&d.spiffs_error==-20009&&d.close_result==EOF);
 hidden_close=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);hidden_close=0;web_ota_get_diagnostics(&d);assert(!strcmp(d.failed_stage,"close")&&d.spiffs_error==-20009&&d.close_result==0);
 fail_flush=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);fail_flush=0;web_ota_get_diagnostics(&d);assert(!strcmp(d.failed_stage,"flush")&&d.spiffs_error==-20008);
 corrupt_readback=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);corrupt_readback=0;web_ota_get_diagnostics(&d);assert(!strcmp(d.failed_stage,"readback-verify")&&!identity[0]);
 fail_read_close=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);fail_read_close=0;web_ota_get_diagnostics(&d);assert(!strcmp(d.failed_stage,"readback-close")&&d.sys_errno==EIO&&d.close_errno==EIO&&d.close_result==EOF&&d.spiffs_error==-20009&&!identity[0]);
 fail_gc=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)==-77);fail_gc=0;web_ota_get_diagnostics(&d);assert(!strcmp(d.failed_stage,"gc")&&d.gc_result==-77&&d.gc_failures==1);
 fail_buffer=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);fail_buffer=0;assert(!identity[0]);
 low_space=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);low_space=0;assert(!identity[0]);
 fail_commit=1;assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)!=ESP_OK);fail_commit=0;
 assert(web_ota_prepare_memory("1.2.20","tested",data,n,NULL)==ESP_OK);assert(files_ok(WWW "/b"));
 f=fopen(WWW "/a/keep","rb");assert(f);char keep[5]={0};assert(fread(keep,1,4,f)==4&&!strcmp(keep,"safe"));fclose(f);
 free(data);puts("PASS actual C web OTA: 85 closed-file SHA readbacks + 28 required assets; first write error survives failed close/cleanup; hidden VFS close error, flush, corrupt readback, GC, NVS/space/preflight rejection, retry and active-slot preservation");return 0;
}
'''
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);inc=root/'include';inc.mkdir();(inc/'common.h').write_text(COMMON)
    for name in ('esp_err.h','esp_ota_ops.h','esp_app_desc.h','esp_spiffs.h','nvs.h','esp_log.h','esp_timer.h','esp_heap_caps.h'):(inc/name).write_text('#include "common.h"\n')
    (inc/'freertos').mkdir();[(inc/'freertos'/n).write_text('#include \"common.h\"\n') for n in ['FreeRTOS.h','task.h']]
    (inc/'web_ota_diag.h').write_bytes((ROOT/'firmware/main/web_ota_diag.h').read_bytes())
    (inc/'mbedtls').mkdir();(inc/'mbedtls/sha256.h').write_text('#include "/usr/include/mbedtls/sha256.h"\n#include <mbedtls/version.h>\n#if MBEDTLS_VERSION_MAJOR < 3\n#define mbedtls_sha256_starts mbedtls_sha256_starts_ret\n#define mbedtls_sha256_update mbedtls_sha256_update_ret\n#define mbedtls_sha256_finish mbedtls_sha256_finish_ret\n#endif\n')
    if os.name=='nt':(inc/'mbedtls/sha256.h').write_bytes((ROOT/'tests/ota_windows_sha.h').read_bytes())
    source=(ROOT/'firmware/main/web_ota.c').read_text();names=re.findall(r'"/([^"]+)"',re.search(r'required\[\].*?\{(.*?)\};',source,re.S)[1])
    names+=['fluxscope/generated-%02d.js'%i for i in range(85-len(names))]
    www=root/'www';(www/'a').mkdir(parents=True);(www/'b/fluxscope').mkdir(parents=True);(www/'a/keep').write_text('safe')
    package=bytearray(b'FSWEB1\r\n'+struct.pack('>I',len(names)))
    for name in names:
        data=(('generated payload '+name)*300).encode();encoded=name.encode();package+=struct.pack('>HI',len(encoded),len(data))+hashlib.sha256(data).digest()+encoded+data
    (root/'archive.bin').write_bytes(package)
    n0,z0=struct.unpack_from('>HI',package,12);first=package[12:12+38+n0+z0];duplicate=bytearray(package);struct.pack_into('>I',duplicate,8,len(names)+1);duplicate+=first;(root/'duplicate.bin').write_bytes(duplicate)
    source=source.replace('"/www', '"'+www.as_posix())
    # The host mount prefix is longer than the device's fixed /www mount.
    source=source.replace('root[16]','root[512]').replace('base[16]','base[512]').replace('path[128]','path[512]').replace('path[160]','path[512]')
    (inc/'web_ota.h').write_bytes((ROOT/'firmware/main/web_ota.h').read_bytes())
    listing='static const char *host_files[]={'+','.join('"b/'+name+'"' for name in names)+'};\n'
    listing+=r'''
typedef struct {size_t i;struct dirent entry;} host_dir_t;
static DIR *host_opendir(const char *path){return (DIR*)calloc(1,sizeof(host_dir_t));}
static struct dirent *host_readdir(DIR *d){host_dir_t *dir=(host_dir_t*)d;while(dir->i<sizeof(host_files)/sizeof(*host_files)){const char *name=host_files[dir->i++];char full[512];snprintf(full,sizeof(full),"%s/%s",WWW,name);if(access(full,F_OK)==0){strcpy(dir->entry.d_name,name);return &dir->entry;}}errno=0;return NULL;}
static int host_closedir(DIR *d){free(d);return 0;}
#define opendir host_opendir
#define readdir host_readdir
#define closedir host_closedir
'''
    (root/'test.c').write_text('#define WWW "'+www.as_posix()+'"\n#include "common.h"\n'+listing+source+'\n'+HARNESS)
    exe=root/'test';subprocess.run(json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))+['-std=gnu11','-g','-UNDEBUG']+([] if os.name=='nt' else ['-fsanitize=address,undefined'])+['-I'+str(inc),str(root/'test.c'),'-o',str(exe)]+(['-lbcrypt'] if os.name=='nt' else ['-lmbedcrypto']),check=True)
    subprocess.run([str(exe),str(root/'archive.bin'),str(root/'duplicate.bin')],check=True,timeout=30)
