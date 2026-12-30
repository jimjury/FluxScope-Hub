#include "web_ota.h"
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include <dirent.h>
#include <unistd.h>
#include <ctype.h>
#include <errno.h>
#include <sys/stat.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "esp_ota_ops.h"
#include "esp_app_desc.h"
#include "esp_spiffs.h"
#include "nvs.h"
#include "mbedtls/sha256.h"
#include "esp_log.h"
#include "esp_timer.h"
#ifndef HUB_BUILD_SHA
#define HUB_BUILD_SHA "local-build"
#endif
static const char *TAG="web_ota";
static char root[16]="/www";
static bool ready;
static web_ota_diag_t diag;
static TaskHandle_t diag_owner;
static portMUX_TYPE diag_lock=portMUX_INITIALIZER_UNLOCKED;
static web_ota_space_t *space_sink;
#define DIAG_DO(code) do { taskENTER_CRITICAL(&diag_lock); code; taskEXIT_CRITICAL(&diag_lock); } while(0)
bool web_ota_owns_io(void){TaskHandle_t owner;DIAG_DO(owner=diag_owner);return owner&&owner==xTaskGetCurrentTaskHandle();}
void web_ota_get_diagnostics(web_ota_diag_t *out){if(out)DIAG_DO(*out=diag);}
void web_ota_note_spiffs_error(const char *op,int result){
 if(!web_ota_owns_io()||result>=0)return;
 DIAG_DO(if(!diag.failed&&!diag.spiffs_error){diag.spiffs_error=result;strlcpy(diag.spiffs_operation,op,sizeof(diag.spiffs_operation));});
}
void web_ota_note_flash_io(const char *op,uint32_t address,uint32_t length,int result){
 if(!web_ota_owns_io())return;
 DIAG_DO(if(!strcmp(op,"erase")){diag.erase_calls++;diag.erase_bytes+=length;}else diag.flash_write_calls++;
  if(!diag.failed&&result!=ESP_OK&&!diag.flash_error){diag.flash_error=result;diag.flash_address=address;diag.flash_length=length;strlcpy(diag.flash_operation,op,sizeof(diag.flash_operation));});
}
void web_ota_note_quick_gc(int result){if(web_ota_owns_io())DIAG_DO(diag.quick_gc_calls++;diag.quick_gc_result=result;if(result==0)diag.quick_gc_reclaimed++);}
void web_ota_note_fs_space(uint32_t page,uint32_t block,uint32_t pages,uint32_t allocated,uint32_t deleted,uint32_t blocks){
 if(!space_sink||!web_ota_owns_io())return;
 web_ota_space_t *v=space_sink;v->valid=true;v->page_size=page;v->block_size=block;v->data_pages=pages;v->allocated_pages=allocated;v->deleted_pages=deleted;v->free_blocks=blocks;
 v->free_pages=pages>=allocated+deleted?pages-allocated-deleted:0;
 uint32_t reserved=page?2*(block/page-1):0;
 v->usable_free_bytes=page>5&&v->free_pages>reserved?(v->free_pages-reserved)*(page-5):0;
}
static web_ota_space_t sample_space(void){
 web_ota_space_t v={0};size_t total=0,used=0;space_sink=&v;v.error=esp_spiffs_info("web",&total,&used);space_sink=NULL;
 v.logical_total=total;v.logical_used=used;
 v.internal_free=heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);v.internal_largest=heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
 v.psram_free=heap_caps_get_free_size(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);v.psram_largest=heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);return v;
}
static void operation(const char *stage,const char *file){
 DIAG_DO(if(!diag.failed){strlcpy(diag.stage,stage,sizeof(diag.stage));if(file)strlcpy(diag.file,file,sizeof(diag.file));diag.spiffs_error=0;diag.flash_error=0;diag.spiffs_operation[0]=0;diag.flash_operation[0]=0;});errno=0;
}
static bool io_error(void){bool bad;DIAG_DO(bad=diag.spiffs_error!=0||diag.flash_error!=ESP_OK);return bad;}
static esp_err_t failed(const char *stage,esp_err_t error,int sys_errno){
 bool first;DIAG_DO(first=!diag.failed;if(first){diag.failed=true;diag.error=error;diag.sys_errno=sys_errno;strlcpy(diag.failed_stage,stage,sizeof(diag.failed_stage));});
 if(first){web_ota_space_t v=sample_space();DIAG_DO(diag.failure_space=v);}return error;
}
static esp_err_t prepare_window(void){
 operation("gc",NULL);web_ota_space_t before=sample_space();int64_t started=esp_timer_get_time();esp_err_t e=esp_spiffs_gc("web",32768);int saved=errno;uint32_t elapsed=(esp_timer_get_time()-started)/1000;web_ota_space_t after=sample_space();
 DIAG_DO(diag.before_gc=before;diag.after_gc=after;diag.gc_calls++;diag.gc_result=e;diag.gc_elapsed_ms+=elapsed;if(elapsed>diag.max_gc_elapsed_ms)diag.max_gc_elapsed_ms=elapsed;if(e!=ESP_OK)diag.gc_failures++);
 return e==ESP_OK?ESP_OK:failed("gc",e,saved);
}
static const char *required[]={"/mobile.html","/mobile.js","/mobile.css","/mobile-history.js","/index.html","/portal.js","/portal.css","/network.html","/resources.html","/resources.js","/compute.html","/compute.js","/cloud-client.js","/fluxscope/index.html","/fluxscope/app.js","/fluxscope/style.css","/fluxscope/bridge.js","/fluxscope/gru-worker.js","/fluxscope/parquet-worker.js","/fluxscope/task-context.js","/fluxscope/task-profiles.js","/fluxscope/task-profiles.css","/fluxscope/experiment-contract.js","/fluxscope/sohuda-kernel.js","/fluxscope/experiment-tools.js","/fluxscope/experiment-tools.css","/resource-catalog.js","/fluxscope/resource-catalog.js"};
static char slot(const esp_partition_t *p){return p&&p->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_0?'a':p&&p->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_1?'b':0;}
static bool files_ok(const char *base){char path[128];for(size_t i=0;i<sizeof(required)/sizeof(*required);i++){snprintf(path,sizeof(path),"%s%s",base,required[i]);FILE *f=fopen(path,"rb");if(!f)return false;int ch=fgetc(f);int closed=fclose(f);if(ch==EOF||closed)return false;}return true;}
_Static_assert(sizeof(required)/sizeof(*required)<32,"required mask capacity");
static bool name_ok(const char *name,size_t n){if(!n||n>60||name[0]=='/'||name[n-1]=='/'||strstr(name,"..")||strstr(name,"//"))return false;for(size_t i=0;i<n;i++)if(!(isalnum((unsigned char)name[i])||strchr("_-./",name[i])))return false;return true;}
static bool clear_slot(char s){
 /* SPIFFS is flat; enumerate the mount root and remove matching virtual paths. */
 DIR *d=opendir("/www");if(!d)return false;
 struct dirent *e;char path[160];bool ok=true;
 while((e=readdir(d))){const char *n=e->d_name;while(*n=='/')n++;if(n[0]==s&&n[1]=='/'){int k=snprintf(path,sizeof(path),"/www/%s",n);if(k<0||(size_t)k>=sizeof(path)){errno=ENAMETOOLONG;ok=false;break;}if(unlink(path)!=0){int saved=errno;failed("clear-slot",ESP_FAIL,saved);ok=false;break;}}}
 closedir(d);if(!ok)return false;
 d=opendir("/www");if(!d)return false;
 while((e=readdir(d))){const char *n=e->d_name;while(*n=='/')n++;if(n[0]==s&&n[1]=='/'){ok=false;break;}}
 closedir(d);return ok;
}
typedef struct {FILE *file;const uint8_t *data;size_t size,pos;} archive_reader_t;
static bool read_full(archive_reader_t *f,void *p,size_t n){if(n>f->size-f->pos)return false;if(f->file){if(fread(p,1,n,f->file)!=n)return false;}else memcpy(p,f->data+f->pos,n);f->pos+=n;return true;}
static uint32_t be32(const uint8_t *p){return ((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];}
/* Inspect the bounded archive before touching the inactive slot. Duplicate
 * detection belongs to the archive, not to repeated SPIFFS fopen lookups. */
static bool skip_bytes(archive_reader_t *f,size_t n){
 if(n>f->size-f->pos)return false;
 if(f->file&&fseek(f->file,(long)n,SEEK_CUR)!=0)return false;
 f->pos+=n;return true;
}
static esp_err_t preflight(archive_reader_t *f){
 uint8_t head[12],meta[38];
 if(!read_full(f,head,sizeof(head))||memcmp(head,"FSWEB1\r\n",8))return ESP_FAIL;
 uint32_t count=be32(head+8);if(!count||count>512)return ESP_FAIL;
 char (*names)[61]=calloc(count,sizeof(*names));if(!names)return ESP_ERR_NO_MEM;
 bool ok=true;uint32_t required_seen=0;
 for(uint32_t i=0;i<count&&ok;i++){
  if(!read_full(f,meta,sizeof(meta))){ok=false;break;}
  unsigned n=((unsigned)meta[0]<<8)|meta[1];uint32_t bytes=be32(meta+2);
  if(!n||n>60||bytes>2*1024*1024||!read_full(f,names[i],n)){ok=false;break;}
  names[i][n]=0;if(strlen(names[i])!=n||!name_ok(names[i],n)){ok=false;break;}
  for(uint32_t j=0;j<i;j++)if(!strcmp(names[i],names[j])){ok=false;break;}
  for(size_t j=0;j<sizeof(required)/sizeof(*required);j++)if(!strcmp(names[i],required[j]+1)&&bytes)required_seen|=UINT32_C(1)<<j;
  if(!skip_bytes(f,bytes))ok=false;
 }
 ok=ok&&f->pos==f->size&&required_seen==((UINT32_C(1)<<(sizeof(required)/sizeof(*required)))-1);
 free(names);
 if(!ok)return ESP_FAIL;
 if(f->file&&fseek(f->file,0,SEEK_SET)!=0)return ESP_FAIL;
 f->pos=0;return ESP_OK;
}
/* Retire only duplicate signed-target assets in the inactive legacy USB root.
 * The confirmed managed b slot and unlisted/different legacy files survive. */
static esp_err_t file_digest(const char *path,uint8_t *buffer,uint8_t digest[32],const char *stage){
 FILE *file=fopen(path,"rb");if(!file)return failed(stage,ESP_FAIL,errno);
 mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);int rc=mbedtls_sha256_starts(&sha,0);size_t n;
 while(!rc&&(n=fread(buffer,1,4096,file))>0)rc=mbedtls_sha256_update(&sha,buffer,n);
 int saved=errno;bool bad=ferror(file)!=0;
 if(!rc&&!bad)rc=mbedtls_sha256_finish(&sha,digest);
 mbedtls_sha256_free(&sha);int closed=fclose(file);int close_errno=errno;
 if(rc||bad||closed||io_error())return failed(stage,ESP_FAIL,closed?close_errno:saved);
 return ESP_OK;
}
static esp_err_t legacy_digest(const char *path,uint8_t *buffer,uint8_t digest[32]){return file_digest(path,buffer,digest,"legacy-compare");}
/* Reuse only an exact, closed-file verified inactive inventory. A miss leaves
 * both slots untouched and takes the original writer; real I/O errors stop. */
static esp_err_t try_reuse_slot(char target,archive_reader_t *f,uint8_t *buffer,bool *match){
 *match=false;
 const esp_partition_t *running=esp_ota_get_running_partition();esp_ota_img_states_t state=ESP_OTA_IMG_UNDEFINED;
 char active=slot(running),base[16];snprintf(base,sizeof(base),"/www/%c",active);
 if(!ready||!active||active==target||strcmp(root,base)||esp_ota_get_state_partition(running,&state)!=ESP_OK||state!=ESP_OTA_IMG_VALID)return ESP_OK;
 int64_t started=esp_timer_get_time();DIAG_DO(diag.reuse_attempted=true);operation("reuse-inventory","");
 uint8_t head[12],meta[38],digest[32];char rel[61],path[128];esp_err_t err=ESP_OK;bool equal=true;
 if(!read_full(f,head,sizeof(head))){err=failed("reuse-archive",ESP_FAIL,errno);goto done;}
 uint32_t count=be32(head+8),found=0;
 DIR *dir=opendir("/www");if(!dir){err=failed("reuse-inventory",ESP_FAIL,errno);goto done;}
 struct dirent *entry;
 for(;;){errno=0;entry=readdir(dir);if(!entry){if(errno)err=failed("reuse-inventory",ESP_FAIL,errno);break;}
  const char *name=entry->d_name;while(*name=='/')name++;if(name[0]==target&&name[1]=='/')found++;
 }
 if(closedir(dir)!=0&&err==ESP_OK)err=failed("reuse-inventory",ESP_FAIL,errno);
 if(err!=ESP_OK)goto done;
 if(found!=count)goto done;
 for(uint32_t i=0;i<count;i++){
  operation("reuse-verify","");
  if(!read_full(f,meta,sizeof(meta))){err=failed("reuse-archive",ESP_FAIL,errno);goto done;}
  unsigned n=((unsigned)meta[0]<<8)|meta[1];uint32_t bytes=be32(meta+2);
  if(!n||n>60||!read_full(f,rel,n)){err=failed("reuse-archive",ESP_FAIL,errno);goto done;}rel[n]=0;operation("reuse-verify",rel);
  /* Hash the input body as well: metadata alone must never bless corruption. */
  mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);int rc=mbedtls_sha256_starts(&sha,0);size_t remaining=bytes;
  while(!rc&&remaining){size_t take=remaining>4096?4096:remaining;if(!read_full(f,buffer,take)){rc=-1;break;}rc=mbedtls_sha256_update(&sha,buffer,take);remaining-=take;}
  if(!rc)rc=mbedtls_sha256_finish(&sha,digest);
  mbedtls_sha256_free(&sha);
  if(rc||memcmp(digest,meta+6,32)){err=failed("reuse-input-hash",ESP_FAIL,errno);goto done;}
  snprintf(path,sizeof(path),"/www/%c/%s",target,rel);struct stat st;
  if(stat(path,&st)!=0){if(errno!=ENOENT){err=failed("reuse-stat",ESP_FAIL,errno);goto done;}equal=false;break;}
  if(!S_ISREG(st.st_mode)||st.st_size!=(off_t)bytes){equal=false;break;}
  err=file_digest(path,buffer,digest,"reuse-readback");if(err!=ESP_OK)goto done;
  DIAG_DO(diag.reuse_files_checked++;diag.reuse_bytes_checked+=bytes);
  if(memcmp(digest,meta+6,32)){equal=false;break;}
 }
 if(equal&&f->pos==f->size){*match=true;}
done:
 DIAG_DO(diag.reuse_check_ms=(esp_timer_get_time()-started)/1000);
 if(f->file&&fseek(f->file,0,SEEK_SET)!=0&&err==ESP_OK)err=failed("reuse-rewind",ESP_FAIL,errno);
 f->pos=0;return err;
}
static esp_err_t commit_identity(nvs_handle_t nv,char s,const char *version,const char *commit){
 char key[8],identity[80];snprintf(key,sizeof(key),"slot_%c",s);snprintf(identity,sizeof(identity),"%s:%s",version,commit);
 operation("commit",NULL);esp_err_t err=nvs_set_str(nv,key,identity);if(err==ESP_OK)err=nvs_commit(nv);
 return err==ESP_OK?ESP_OK:failed("commit",err,errno);
}
static esp_err_t retire_legacy_duplicates(char target,archive_reader_t *f,uint8_t *buffer){
 if(target!='a'||!ready||strcmp(root,"/www/b"))return ESP_OK;
 const esp_partition_t *running=esp_ota_get_running_partition();esp_ota_img_states_t state=ESP_OTA_IMG_UNDEFINED;
 if(slot(running)!='b'||esp_ota_get_state_partition(running,&state)!=ESP_OK||state!=ESP_OTA_IMG_VALID)return ESP_OK;
 uint8_t head[12],meta[38],old_hash[32],active_hash[32];char rel[61],old_path[128],active_path[128];
 if(!read_full(f,head,sizeof(head)))return failed("retire-legacy",ESP_FAIL,errno);
 uint32_t count=be32(head+8);
 for(uint32_t i=0;i<count;i++){
  if(!read_full(f,meta,sizeof(meta)))return failed("retire-legacy",ESP_FAIL,errno);
  unsigned length=((unsigned)meta[0]<<8)|meta[1];uint32_t bytes=be32(meta+2);
  if(!length||length>60||!read_full(f,rel,length))return failed("retire-legacy",ESP_FAIL,errno);
  rel[length]=0;
  operation("retire-legacy",rel);
  /* A signed future bundle may itself contain a/b subdirectories. In the
   * legacy root those prefixes belong to managed slots, never old assets. */
  if(rel[0]=='.'||!strcmp(rel,"a")||!strcmp(rel,"b")||!strncmp(rel,"a/",2)||!strncmp(rel,"b/",2)){
   if(!skip_bytes(f,bytes))return failed("retire-legacy",ESP_FAIL,errno);
   continue;
  }
  snprintf(old_path,sizeof(old_path),"/www/%s",rel);snprintf(active_path,sizeof(active_path),"/www/b/%s",rel);
  struct stat old_stat,active_stat;
  if(stat(old_path,&old_stat)==0){
   bool candidate=S_ISREG(old_stat.st_mode)&&old_stat.st_size==(off_t)bytes;
   if(candidate){
    int exists=stat(active_path,&active_stat);
    if(exists&&errno!=ENOENT)return failed("legacy-compare",ESP_FAIL,errno);
    candidate=!exists&&S_ISREG(active_stat.st_mode)&&active_stat.st_size==(off_t)bytes;
   }
   if(candidate){
    esp_err_t err=legacy_digest(old_path,buffer,old_hash);if(err!=ESP_OK)return err;
    err=legacy_digest(active_path,buffer,active_hash);if(err!=ESP_OK)return err;
    candidate=!memcmp(old_hash,meta+6,32)&&!memcmp(active_hash,meta+6,32);
   }
   if(candidate){
    if(unlink(old_path)!=0||io_error())return failed("retire-legacy",ESP_FAIL,errno);
    DIAG_DO(diag.legacy_files_removed++;diag.legacy_bytes_removed+=bytes);
   }else DIAG_DO(diag.legacy_files_kept++);
  }else if(errno!=ENOENT)return failed("retire-legacy",ESP_FAIL,errno);
  if(!skip_bytes(f,bytes))return failed("retire-legacy",ESP_FAIL,errno);
 }
 if(f->file&&fseek(f->file,0,SEEK_SET)!=0)return failed("retire-legacy",ESP_FAIL,errno);
 f->pos=0;return ESP_OK;
}
static esp_err_t prepare(const char *version,const char *commit,archive_reader_t *f,size_t size,web_ota_progress_fn progress){
 char s=slot(esp_ota_get_next_update_partition(NULL));
 TaskHandle_t self=xTaskGetCurrentTaskHandle();bool busy;
 DIAG_DO(busy=diag_owner!=NULL;if(!busy){memset(&diag,0,sizeof(diag));diag.available=true;diag.active=true;diag.slot=s;diag_owner=self;});
 if(busy)return ESP_ERR_INVALID_STATE;
 esp_err_t err=ESP_FAIL;bool nv_open=false,invalidated=false;uint8_t *write_buffer=NULL;nvs_handle_t nv=0;
 int64_t started=esp_timer_get_time();
 DIAG_DO(diag.started_ms=started/1000;strlcpy(diag.target_version,version?version:"",sizeof(diag.target_version));strlcpy(diag.target_commit,commit?commit:"",sizeof(diag.target_commit)));
 operation("preflight","");
 if(!s||!version||!commit||size<12||size>4*1024*1024){err=failed("preflight",ESP_ERR_INVALID_SIZE,0);goto done;}
 const esp_partition_t *running=esp_ota_get_running_partition();esp_ota_img_states_t running_state=ESP_OTA_IMG_UNDEFINED;
 if(slot(running)==s){err=failed("preflight",ESP_ERR_INVALID_STATE,0);goto done;}
 if(running&&esp_ota_get_state_partition(running,&running_state)==ESP_OK&&running_state==ESP_OTA_IMG_PENDING_VERIFY){err=failed("preflight",ESP_ERR_INVALID_STATE,0);goto done;}
 err=preflight(f);if(err!=ESP_OK){failed("preflight",err,errno);goto done;}
 operation("allocate",NULL);write_buffer=malloc(4096);
 if(!write_buffer){err=failed("allocate",ESP_ERR_NO_MEM,ENOMEM);goto done;}
 operation("nvs-open",NULL);err=nvs_open("fluxweb",NVS_READWRITE,&nv);
 if(err!=ESP_OK){failed("nvs-open",err,errno);goto done;}nv_open=true;
 web_ota_space_t v=sample_space();DIAG_DO(diag.before_clear=v);
 bool reused=false;err=try_reuse_slot(s,f,write_buffer,&reused);if(err!=ESP_OK)goto done;
 if(reused){
  /* No new webpage bytes are allocated, but retain the occupancy safety gate. */
  if(v.error!=ESP_OK){err=failed("space-info",v.error,errno);goto done;}
  if((uint64_t)v.logical_used+65536>(uint64_t)v.logical_total*3/4){err=failed("capacity",ESP_ERR_NO_MEM,0);goto done;}
  err=commit_identity(nv,s,version,commit);if(err!=ESP_OK)goto done;
  DIAG_DO(diag.slot_reused=true;diag.reused_files=diag.reuse_files_checked;diag.reused_bytes=diag.reuse_bytes_checked;diag.after_clear=v);if(progress)progress(size,size);operation("complete","");goto done;
 }
 /* Deletion needs metadata writes too. Never format the shared partition. */
 err=prepare_window();if(err!=ESP_OK)goto done;
 char key[8];snprintf(key,sizeof(key),"slot_%c",s);
 operation("invalidate",NULL);err=nvs_erase_key(nv,key);
 if(err!=ESP_OK&&err!=ESP_ERR_NVS_NOT_FOUND){failed("invalidate",err,errno);goto done;}
 err=nvs_commit(nv);if(err!=ESP_OK){failed("invalidate",err,errno);goto done;}invalidated=true;
 operation("clear-slot",NULL);
 if(!clear_slot(s)){err=failed("clear-slot",ESP_FAIL,errno);goto done;}
 err=retire_legacy_duplicates(s,f,write_buffer);if(err!=ESP_OK)goto done;
 v=sample_space();DIAG_DO(diag.after_clear=v);
 if(v.error!=ESP_OK){err=failed("space-info",v.error,errno);goto done;}
 if((uint64_t)v.logical_used+size+65536>(uint64_t)v.logical_total*3/4){err=failed("capacity",ESP_ERR_NO_MEM,0);goto done;}
 uint8_t head[12],meta[38],digest[32],buf[4096];char rel[61],path[128],base[16];
 snprintf(base,sizeof(base),"/www/%c",s);
 operation("archive","");
 if(!read_full(f,head,12)){err=failed("archive",ESP_FAIL,errno);goto done;}
 uint32_t count=be32(head+8);
 for(uint32_t i=0;i<count;i++){
  operation("archive","");
  if(!read_full(f,meta,38)){err=failed("archive",ESP_FAIL,errno);goto done;}
  unsigned n=((unsigned)meta[0]<<8)|meta[1];uint32_t bytes=be32(meta+2);
  if(!n||n>60||!read_full(f,rel,n)){err=failed("archive",ESP_FAIL,errno);goto done;}rel[n]=0;
  operation("gc",rel);DIAG_DO(diag.file_size=bytes;diag.file_written=0);
  err=prepare_window();if(err!=ESP_OK)goto done;
  snprintf(path,sizeof(path),"%s/%s",base,rel);
  operation("open",rel);FILE *out=fopen(path,"wb");int saved=errno;
  if(!out){err=failed("open",ESP_FAIL,saved);goto done;}
  err=ESP_OK;operation("buffer",NULL);
  if(setvbuf(out,(char*)write_buffer,_IOFBF,4096)!=0)err=failed("buffer",ESP_FAIL,errno);
  mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);
  int rc=mbedtls_sha256_starts(&sha,0);uint32_t remaining=bytes,since_gc=0;
  if(rc&&err==ESP_OK)err=failed("hash",ESP_FAIL,0);
  while(err==ESP_OK&&remaining){
   if(since_gc>=16384){err=prepare_window();since_gc=0;if(err!=ESP_OK)break;}
   size_t take=remaining>sizeof(buf)?sizeof(buf):remaining;const uint8_t *chunk=buf;
   operation("archive",NULL);
   if(f->file){if(!read_full(f,buf,take)){err=failed("archive",ESP_FAIL,errno);break;}}
   else{if(take>f->size-f->pos){err=failed("archive",ESP_FAIL,0);break;}chunk=f->data+f->pos;f->pos+=take;}
   operation("write",NULL);size_t written=fwrite(chunk,1,take,out);saved=errno;
   DIAG_DO(diag.write_calls++;diag.file_written+=written);
   if(written!=take||ferror(out)||io_error()){err=failed("write",ESP_FAIL,saved);break;}
   operation("hash",NULL);rc=mbedtls_sha256_update(&sha,chunk,take);
   if(rc){err=failed("hash",ESP_FAIL,0);break;}remaining-=take;since_gc+=take;
  }
  if(err==ESP_OK){operation("hash",NULL);rc=mbedtls_sha256_finish(&sha,digest);if(rc||memcmp(digest,meta+6,32))err=failed("input-hash",ESP_FAIL,0);}
  mbedtls_sha256_free(&sha);
  if(err==ESP_OK){operation("flush",NULL);int flushed=fflush(out);saved=errno;if(flushed||io_error())err=failed("flush",ESP_FAIL,saved);}
  operation("close",NULL);int closed=fclose(out);saved=errno;
  DIAG_DO(diag.close_result=closed;diag.close_errno=saved);
  if((closed||io_error())&&err==ESP_OK)err=failed("close",ESP_FAIL,saved);
  if(err!=ESP_OK)goto done;
  /* Verify actual closed-file bytes before reporting progress or committing. */
  operation("readback",NULL);FILE *in=fopen(path,"rb");saved=errno;
  if(!in){err=failed("readback-open",ESP_FAIL,saved);goto done;}
  mbedtls_sha256_init(&sha);rc=mbedtls_sha256_starts(&sha,0);remaining=bytes;
  while(!rc&&remaining){size_t take=remaining>sizeof(buf)?sizeof(buf):remaining;size_t got=fread(buf,1,take,in);saved=errno;
   if(got!=take){err=failed("readback",ESP_FAIL,saved);break;}rc=mbedtls_sha256_update(&sha,buf,take);remaining-=take;}
  int trailing=fgetc(in);bool read_error=ferror(in);saved=errno;
  if(!rc&&err==ESP_OK)rc=mbedtls_sha256_finish(&sha,digest);
  mbedtls_sha256_free(&sha);
  if(err==ESP_OK&&(rc||remaining||trailing!=EOF||read_error||io_error()||memcmp(digest,meta+6,32)))err=failed("readback-verify",ESP_FAIL,saved);
  operation("readback-close",NULL);closed=fclose(in);saved=errno;
  if(closed||io_error()){DIAG_DO(diag.close_result=closed;diag.close_errno=saved);if(err==ESP_OK)err=failed("readback-close",ESP_FAIL,saved);}
  if(err!=ESP_OK)goto done;
  DIAG_DO(diag.files_written++);if(progress)progress(f->pos,size);
 }
 operation("validate","");
 if(f->pos!=f->size||(f->file&&ferror(f->file))||!files_ok(base)||io_error()){err=failed("validate",ESP_FAIL,errno);goto done;}
 err=commit_identity(nv,s,version,commit);if(err!=ESP_OK)goto done;
 operation("complete","");
done:
 if(err!=ESP_OK&&invalidated){int cleanup=clear_slot(s)?ESP_OK:ESP_FAIL;DIAG_DO(diag.cleanup_error=cleanup);}
 if(nv_open)nvs_close(nv);
 free(write_buffer);
 {web_ota_space_t final=sample_space();uint32_t elapsed=(esp_timer_get_time()-started)/1000;DIAG_DO(diag.final_space=final;diag.elapsed_ms=elapsed;diag.error=err;diag.active=false;diag_owner=NULL);}
 ESP_LOGI(TAG,"OTA_WEB result=%d bytes=%u total_ms=%lld",err,(unsigned)size,(long long)((esp_timer_get_time()-started)/1000));
 return err;
}

esp_err_t web_ota_prepare(const char *version,const char *commit,const char *archive,size_t size){
 FILE *file=fopen(archive,"rb");if(!file)return ESP_FAIL;
 /* Reject trailing bytes just as the memory path does. */
 if(fseek(file,0,SEEK_END)||ftell(file)!=(long)size||fseek(file,0,SEEK_SET)){fclose(file);return ESP_FAIL;}
 archive_reader_t reader={.file=file,.size=size};esp_err_t e=prepare(version,commit,&reader,size,NULL);fclose(file);return e;
}
esp_err_t web_ota_prepare_memory(const char *version,const char *commit,const void *archive,size_t size,web_ota_progress_fn progress){
 if(!archive)return ESP_ERR_INVALID_ARG;
 archive_reader_t reader={.data=archive,.size=size};return prepare(version,commit,&reader,size,progress);
}
esp_err_t web_ota_boot(void){
 const esp_partition_t *p=esp_ota_get_running_partition();char s=slot(p);esp_ota_img_states_t state=ESP_OTA_IMG_UNDEFINED;if(p)esp_ota_get_state_partition(p,&state);
 char identity[80],saved[80]={0},key[8],base[16];size_t n=sizeof(saved);nvs_handle_t nv;
 snprintf(identity,sizeof(identity),"%s:%s",esp_app_get_description()->version,HUB_BUILD_SHA);
 bool match=false;if(s&&nvs_open("fluxweb",NVS_READONLY,&nv)==ESP_OK){snprintf(key,sizeof(key),"slot_%c",s);match=nvs_get_str(nv,key,saved,&n)==ESP_OK&&!strcmp(saved,identity);nvs_close(nv);}
 snprintf(base,sizeof(base),"/www/%c",s?s:'a');
 if(match&&files_ok(base)){strlcpy(root,base,sizeof(root));ready=true;return ESP_OK;}
 if(state==ESP_OTA_IMG_PENDING_VERIFY){ESP_LOGE(TAG,"Pending app has no matching web slot");return esp_ota_mark_app_invalid_rollback_and_reboot();}
 /* A full USB installation uses the legacy root. */
 ready=files_ok("/www");return ready?ESP_OK:ESP_FAIL;
}
bool web_ota_ready(void){return ready;}
bool web_ota_path(const char *uri,char *out,size_t cap){if(!uri||uri[0]!='/'||strstr(uri,"..")||(!strcmp(root,"/www")&&(!strncmp(uri,"/a/",3)||!strncmp(uri,"/b/",3)||!strncmp(uri,"/.ota",5))))return false;int n=snprintf(out,cap,"%s%s",root,uri);return n>=0&&(size_t)n<cap;}
