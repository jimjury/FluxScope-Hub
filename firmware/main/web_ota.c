#include "web_ota.h"
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include <dirent.h>
#include <unistd.h>
#include <ctype.h>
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
static const char *required[]={"/mobile.html","/mobile.js","/mobile.css","/mobile-history.js","/index.html","/portal.js","/portal.css","/network.html","/resources.html","/resources.js","/compute.html","/compute.js","/cloud-client.js","/fluxscope/index.html","/fluxscope/app.js","/fluxscope/style.css","/fluxscope/bridge.js","/fluxscope/gru-worker.js","/fluxscope/parquet-worker.js","/fluxscope/task-context.js","/fluxscope/task-profiles.js","/fluxscope/task-profiles.css","/fluxscope/experiment-contract.js","/fluxscope/sohuda-kernel.js","/fluxscope/experiment-tools.js","/fluxscope/experiment-tools.css","/resource-catalog.js","/fluxscope/resource-catalog.js"};
static char slot(const esp_partition_t *p){return p&&p->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_0?'a':p&&p->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_1?'b':0;}
static bool files_ok(const char *base){char path[128];for(size_t i=0;i<sizeof(required)/sizeof(*required);i++){snprintf(path,sizeof(path),"%s%s",base,required[i]);FILE *f=fopen(path,"rb");if(!f)return false;int ch=fgetc(f);fclose(f);if(ch==EOF)return false;}return true;}
_Static_assert(sizeof(required)/sizeof(*required)<32,"required mask capacity");
static bool name_ok(const char *name,size_t n){if(!n||n>60||name[0]=='/'||name[n-1]=='/'||strstr(name,"..")||strstr(name,"//"))return false;for(size_t i=0;i<n;i++)if(!(isalnum((unsigned char)name[i])||strchr("_-./",name[i])))return false;return true;}
static bool clear_slot(char s){
 /* SPIFFS is flat; enumerate the mount root and remove matching virtual paths. */
 DIR *d=opendir("/www");if(!d)return false;
 struct dirent *e;char path[160];bool ok=true;
 while((e=readdir(d))){const char *n=e->d_name;while(*n=='/')n++;if(n[0]==s&&n[1]=='/'){int k=snprintf(path,sizeof(path),"/www/%s",n);if(k<0||k>=sizeof(path)||unlink(path)!=0)ok=false;}}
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
static esp_err_t prepare(const char *version,const char *commit,archive_reader_t *f,size_t size,web_ota_progress_fn progress){
 char s=slot(esp_ota_get_next_update_partition(NULL));if(!s||size<12||size>4*1024*1024)return ESP_ERR_INVALID_SIZE;
 int64_t started=esp_timer_get_time(),preflight_started=started;
 esp_err_t inspected=preflight(f);if(inspected!=ESP_OK)return inspected;
 int64_t preflight_us=esp_timer_get_time()-preflight_started;
 /* A file-owned buffer avoids small libc default-buffer writes to SPIFFS.
  * Keep it off the OTA task stack and release it on every exit path. */
 uint8_t *write_buffer=malloc(4096);if(!write_buffer)return ESP_ERR_NO_MEM;
 nvs_handle_t nv;if(nvs_open("fluxweb",NVS_READWRITE,&nv)!=ESP_OK){free(write_buffer);return ESP_FAIL;}
 char key[8];snprintf(key,sizeof(key),"slot_%c",s);nvs_erase_key(nv,key);if(nvs_commit(nv)!=ESP_OK){nvs_close(nv);free(write_buffer);return ESP_FAIL;}
 int64_t clear_started=esp_timer_get_time();
 if(!clear_slot(s)){nvs_close(nv);free(write_buffer);return ESP_FAIL;}
 int64_t clear_us=esp_timer_get_time()-clear_started;
 size_t total=0,used=0;if(esp_spiffs_info("web",&total,&used)!=ESP_OK||used+size+65536>total*3/4){nvs_close(nv);free(write_buffer);return ESP_ERR_NO_MEM;}
 uint8_t head[12],meta[38],digest[32],buf[4096];char rel[61],path[128],base[16],identity[80];esp_err_t err=ESP_FAIL;
 uint32_t files_written=0,writes=0;int64_t write_us=0,close_us=0,max_write_us=0,open_us=0,hash_us=0,validate_us=0,commit_us=0;
 snprintf(base,sizeof(base),"/www/%c",s);
 if(!read_full(f,head,12)||memcmp(head,"FSWEB1\r\n",8))goto done;
 uint32_t count=be32(head+8);if(!count||count>512)goto done;
 for(uint32_t i=0;i<count;i++){
  if(!read_full(f,meta,38))goto done;
  unsigned n=((unsigned)meta[0]<<8)|meta[1];uint32_t bytes=be32(meta+2);
  if(!n||n>60||bytes>2*1024*1024||!read_full(f,rel,n))goto done;
  rel[n]=0;if(strlen(rel)!=n||!name_ok(rel,n))goto done;
  snprintf(path,sizeof(path),"%s/%s",base,rel);
  int64_t open_started=esp_timer_get_time();FILE *out=fopen(path,"wb");open_us+=esp_timer_get_time()-open_started;if(!out)goto done;
  if(setvbuf(out,(char*)write_buffer,_IOFBF,4096)!=0){fclose(out);goto done;}
  mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);int rc=mbedtls_sha256_starts(&sha,0);
  uint32_t remaining=bytes;
  while(!rc&&remaining){size_t take=remaining>sizeof(buf)?sizeof(buf):remaining;const uint8_t *chunk=buf;if(f->file){if(!read_full(f,buf,take)){rc=-1;break;}}else{if(take>f->size-f->pos){rc=-1;break;}chunk=f->data+f->pos;f->pos+=take;}int64_t write_started=esp_timer_get_time();size_t written=fwrite(chunk,1,take,out);int64_t elapsed=esp_timer_get_time()-write_started;write_us+=elapsed;if(elapsed>max_write_us)max_write_us=elapsed;writes++;if(written!=take){rc=-1;break;}int64_t hash_started=esp_timer_get_time();rc=mbedtls_sha256_update(&sha,chunk,take);hash_us+=esp_timer_get_time()-hash_started;remaining-=take;}
  if(!rc){rc=mbedtls_sha256_finish(&sha,digest);}
  mbedtls_sha256_free(&sha);
  int64_t close_started=esp_timer_get_time();int closed=fclose(out);close_us+=esp_timer_get_time()-close_started;
  if(closed!=0||rc||remaining||memcmp(digest,meta+6,32))goto done;
  files_written++;
  if(progress)progress(f->pos,size);
 }
 int64_t validate_started=esp_timer_get_time();bool valid=f->pos==f->size&&!(f->file&&ferror(f->file))&&files_ok(base);validate_us=esp_timer_get_time()-validate_started;if(!valid)goto done;
 snprintf(identity,sizeof(identity),"%s:%s",version,commit);
 int64_t commit_started=esp_timer_get_time();int committed=nvs_set_str(nv,key,identity);if(committed==ESP_OK)committed=nvs_commit(nv);commit_us=esp_timer_get_time()-commit_started;if(committed!=ESP_OK)goto done;
 err=ESP_OK;
done:
 nvs_close(nv);free(write_buffer);if(err!=ESP_OK)clear_slot(s);
 ESP_LOGI(TAG,"OTA_WEB result=%d bytes=%u files=%u writes=%u total_ms=%lld preflight_ms=%lld clear_ms=%lld write_ms=%lld close_ms=%lld max_write_ms=%lld",err,(unsigned)size,(unsigned)files_written,(unsigned)writes,(long long)((esp_timer_get_time()-started)/1000),(long long)(preflight_us/1000),(long long)(clear_us/1000),(long long)(write_us/1000),(long long)(close_us/1000),(long long)(max_write_us/1000));
 ESP_LOGI(TAG,"OTA_WEB_DETAIL open_ms=%lld hash_ms=%lld validate_ms=%lld commit_ms=%lld",(long long)(open_us/1000),(long long)(hash_us/1000),(long long)(validate_us/1000),(long long)(commit_us/1000));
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
