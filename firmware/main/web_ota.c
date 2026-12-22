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
#ifndef HUB_BUILD_SHA
#define HUB_BUILD_SHA "local-build"
#endif
static const char *TAG="web_ota";
static char root[16]="/www";
static bool ready;
static const char *required[]={"/mobile.html","/mobile.js","/mobile.css","/mobile-history.js","/index.html","/portal.js","/portal.css","/network.html","/resources.html","/resources.js","/compute.html","/compute.js","/cloud-client.js","/fluxscope/index.html","/fluxscope/app.js","/fluxscope/style.css","/fluxscope/bridge.js","/fluxscope/gru-worker.js","/fluxscope/parquet-worker.js","/fluxscope/task-context.js","/fluxscope/task-profiles.js","/fluxscope/task-profiles.css","/fluxscope/experiment-contract.js","/fluxscope/sohuda-kernel.js","/fluxscope/experiment-tools.js","/fluxscope/experiment-tools.css","/resource-catalog.js","/fluxscope/resource-catalog.js"};
static char slot(const esp_partition_t *p){return p&&p->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_0?'a':p&&p->subtype==ESP_PARTITION_SUBTYPE_APP_OTA_1?'b':0;}
static bool files_ok(const char *base){char path[128];for(size_t i=0;i<sizeof(required)/sizeof(*required);i++){snprintf(path,sizeof(path),"%s%s",base,required[i]);FILE *f=fopen(path,"rb");if(!f)return false;int ch=fgetc(f);fclose(f);if(ch==EOF)return false;}return true;}
static bool name_ok(const char *name,size_t n){if(!n||n>60||name[0]=='/'||name[n-1]=='/'||strstr(name,"..")||strstr(name,"//"))return false;for(size_t i=0;i<n;i++)if(!(isalnum((unsigned char)name[i])||strchr("_-./",name[i])))return false;return true;}
static bool clear_slot(char s){
 /* SPIFFS is flat; enumerate the mount root and remove matching virtual paths. */
 DIR *d=opendir("/www");if(!d)return false;
 struct dirent *e;char path[160];bool ok=true;
 while((e=readdir(d))){const char *n=e->d_name;while(*n=='/')n++;if(n[0]==s&&n[1]=='/'){int k=snprintf(path,sizeof(path),"/www/%s",n);if(k<0||k>=sizeof(path)||unlink(path)!=0)ok=false;}}
 closedir(d);return ok;
}
typedef struct {FILE *file;const uint8_t *data;size_t size,pos;} archive_reader_t;
static bool read_full(archive_reader_t *f,void *p,size_t n){if(n>f->size-f->pos)return false;if(f->file){if(fread(p,1,n,f->file)!=n)return false;}else memcpy(p,f->data+f->pos,n);f->pos+=n;return true;}
static uint32_t be32(const uint8_t *p){return ((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];}
static esp_err_t prepare(const char *version,const char *commit,archive_reader_t *f,size_t size,web_ota_progress_fn progress){
 char s=slot(esp_ota_get_next_update_partition(NULL));if(!s||size<12||size>4*1024*1024)return ESP_ERR_INVALID_SIZE;
 nvs_handle_t nv;if(nvs_open("fluxweb",NVS_READWRITE,&nv)!=ESP_OK)return ESP_FAIL;
 char key[8];snprintf(key,sizeof(key),"slot_%c",s);nvs_erase_key(nv,key);if(nvs_commit(nv)!=ESP_OK){nvs_close(nv);return ESP_FAIL;}
 if(!clear_slot(s)){nvs_close(nv);return ESP_FAIL;}
 size_t total=0,used=0;if(esp_spiffs_info("web",&total,&used)!=ESP_OK||used+size+65536>total*3/4){nvs_close(nv);return ESP_ERR_NO_MEM;}
 uint8_t head[12],meta[38],digest[32],buf[4096];char rel[61],path[128],base[16],identity[80];esp_err_t err=ESP_FAIL;
 snprintf(base,sizeof(base),"/www/%c",s);
 if(!read_full(f,head,12)||memcmp(head,"FSWEB1\r\n",8))goto done;
 uint32_t count=be32(head+8);if(!count||count>512)goto done;
 for(uint32_t i=0;i<count;i++){
  if(!read_full(f,meta,38))goto done;
  unsigned n=((unsigned)meta[0]<<8)|meta[1];uint32_t bytes=be32(meta+2);
  if(!n||n>60||bytes>2*1024*1024||!read_full(f,rel,n))goto done;
  rel[n]=0;if(strlen(rel)!=n||!name_ok(rel,n))goto done;
  snprintf(path,sizeof(path),"%s/%s",base,rel);
  FILE *exists=fopen(path,"rb");if(exists){fclose(exists);goto done;}
  FILE *out=fopen(path,"wb");if(!out)goto done;
  mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);int rc=mbedtls_sha256_starts(&sha,0);
  uint32_t remaining=bytes;
  while(!rc&&remaining){size_t take=remaining>sizeof(buf)?sizeof(buf):remaining;if(!read_full(f,buf,take)||fwrite(buf,1,take,out)!=take){rc=-1;break;}rc=mbedtls_sha256_update(&sha,buf,take);remaining-=take;}
  if(!rc){rc=mbedtls_sha256_finish(&sha,digest);}
  mbedtls_sha256_free(&sha);
  if(fclose(out)!=0||rc||remaining||memcmp(digest,meta+6,32))goto done;
  if(progress)progress(f->pos,size);
 }
 if(f->pos!=f->size||(f->file&&ferror(f->file))||!files_ok(base))goto done;
 snprintf(identity,sizeof(identity),"%s:%s",version,commit);
 if(nvs_set_str(nv,key,identity)!=ESP_OK||nvs_commit(nv)!=ESP_OK)goto done;
 err=ESP_OK;
done:
 nvs_close(nv);if(err!=ESP_OK)clear_slot(s);return err;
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
