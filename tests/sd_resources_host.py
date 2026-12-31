"""Exercise actual SD C handlers with host HTTP/SPI stubs and real filesystem/hash I/O.
This verifies software error paths, not SD electrical behavior or card power loss.
Requires gcc, libcjson-dev and libmbedtls-dev in isolated Linux CI.
"""
import subprocess,tempfile,shutil,os,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
COMMON=r'''
#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <unistd.h>
#include <sys/stat.h>
static size_t host_strlcpy(char *d,const char *s,size_t n){size_t k=strlen(s);if(n){size_t copied=k<n-1?k:n-1;memcpy(d,s,copied);d[copied]=0;}return k;}
#define strlcpy host_strlcpy
static int resource_stat_calls=0;
static int host_stat(const char *path,struct stat *info){resource_stat_calls++;return stat(path,info);}
#define stat(path,info) host_stat(path,info)
static int flush_failure=0,write_failure=0,read_corruption=0,rename_failure=0,send_failure=0,task_failure=0,async_failure=0,closed_sessions=0;
static size_t host_fwrite(const void *p,size_t size,size_t count,FILE *stream){return write_failure?0:fwrite(p,size,count,stream);}
static size_t host_fread(void *p,size_t size,size_t count,FILE *stream){size_t n=fread(p,size,count,stream);if(read_corruption&&n&&size)((unsigned char*)p)[0]^=1;return n;}
static int host_rename(const char *a,const char *b){return rename_failure?-1:rename(a,b);}
#define fwrite host_fwrite
#define fread host_fread
#define rename host_rename
static int host_fsync(int fd){return flush_failure?-1:fsync(fd);}
#define fsync host_fsync
typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1
#define ESP_ERR_NOT_FOUND 2
#define ESP_ERR_INVALID_ARG 3
#define ESP_ERR_NO_MEM 4
#define ESP_ERR_INVALID_SIZE 5
#define ESP_ERR_INVALID_STATE 6
#define pdTRUE 1
#define pdPASS 1
#define SPI2_HOST 2
#define SPI_DMA_CH_AUTO 3
#define CONFIG_HUB_SD_SCK 12
#define CONFIG_HUB_SD_MOSI 11
#define CONFIG_HUB_SD_MISO 13
#define CONFIG_HUB_SD_CS 10
typedef struct {int value;}*SemaphoreHandle_t;
static SemaphoreHandle_t xSemaphoreCreateBinary(void){return calloc(1,sizeof(struct {int value;}));}
static int uxSemaphoreGetCount(SemaphoreHandle_t s){return s->value;}
static int xSemaphoreTake(SemaphoreHandle_t s,int t){if(!s->value)return 0;s->value--;return 1;}
static int xSemaphoreGive(SemaphoreHandle_t s){s->value++;return 1;}
static int xTaskCreate(void(*fn)(void*),const char*n,int stack,void*arg,int priority,void*out){if(task_failure)return 0;fn(arg);return pdPASS;}
static void vTaskDelete(void *p){}
typedef struct {int unused;}sdmmc_card_t;
typedef struct {int mosi_io_num,miso_io_num,sclk_io_num,quadwp_io_num,quadhd_io_num,max_transfer_sz;}spi_bus_config_t;
typedef struct {int slot,max_freq_khz;}sdmmc_host_t;
typedef struct {int host_id,gpio_cs;}sdspi_device_config_t;
#define SDSPI_HOST_DEFAULT() ((sdmmc_host_t){0})
#define SDSPI_DEVICE_CONFIG_DEFAULT() ((sdspi_device_config_t){0})
typedef struct {bool format_if_mount_failed;int max_files;size_t allocation_unit_size;bool disk_status_check_enable;}esp_vfs_fat_sdmmc_mount_config_t;
static int mount_failure=0,mount_count=0;
static uint64_t free_space=1024ULL*1024*1024;
static int spi_bus_initialize(int host,void*cfg,int dma){return 0;}
static int spi_bus_free(int host){return 0;}
static int esp_vfs_fat_sdspi_mount(const char*p,void*h,void*s,esp_vfs_fat_sdmmc_mount_config_t*c,sdmmc_card_t**out){assert(!c->format_if_mount_failed);if(mount_failure)return ESP_FAIL;mount_count++;*out=calloc(1,sizeof(sdmmc_card_t));return 0;}
static int esp_vfs_fat_sdcard_unmount(const char*p,sdmmc_card_t*c){free(c);return 0;}
static int esp_vfs_fat_info(const char*p,uint64_t*total,uint64_t*available){*total=2ULL*1024*1024*1024;*available=free_space;return 0;}
static uint32_t esp_random(void){return 12345;}
static int64_t clock_value=100;static bool clock_frozen=false;
static int64_t esp_timer_get_time(void){return clock_frozen?clock_value:clock_value++;}
static const char *esp_err_to_name(int e){return e?"ESP_FAIL":"ESP_OK";}
typedef void *httpd_handle_t;
typedef struct {httpd_handle_t handle;const char *query,*range,*body,*expected,*save_id;size_t content_len,read,response_len;int status,complete;char response[32768],content_range[100];}httpd_req_t;
static int httpd_resp_set_status(httpd_req_t*r,const char*s){r->status=atoi(s);return 0;}
static int httpd_resp_set_type(httpd_req_t*r,const char*s){return 0;}
static int httpd_resp_set_hdr(httpd_req_t*r,const char*k,const char*v){if(!strcmp(k,"Content-Range"))snprintf(r->content_range,sizeof(r->content_range),"%s",v);return 0;}
static int httpd_resp_sendstr(httpd_req_t*r,const char*s){if(!r->status)r->status=200;snprintf(r->response,sizeof(r->response),"%s",s);r->response_len=strlen(s);return 0;}
static int httpd_resp_send_chunk(httpd_req_t*r,const char*s,size_t n){if(!r->status)r->status=200;if(n){if(send_failure)return ESP_FAIL;assert(r->response_len+n<sizeof(r->response));memcpy(r->response+r->response_len,s,n);r->response_len+=n;r->response[r->response_len]=0;}return 0;}
static int httpd_req_get_hdr_value_str(httpd_req_t*r,const char*k,char*out,size_t n){const char*v=!strcmp(k,"Range")?r->range:!strcmp(k,"X-Content-SHA256")?r->expected:!strcmp(k,"X-Save-ID")?r->save_id:NULL;if(!v||strlen(v)>=n)return ESP_FAIL;strcpy(out,v);return 0;}
static size_t httpd_req_get_url_query_len(httpd_req_t*r){return r->query?strlen(r->query):0;}
static int httpd_req_get_url_query_str(httpd_req_t*r,char*out,size_t n){if(!r->query||strlen(r->query)>=n)return ESP_FAIL;strcpy(out,r->query);return 0;}
static int httpd_query_key_value(const char*q,const char*k,char*out,size_t n){size_t len=strlen(k);for(const char*p=q;*p;){if(!strncmp(p,k,len)&&p[len]=='='){p+=len+1;size_t v=strcspn(p,"&");if(v>=n)return ESP_FAIL;memcpy(out,p,v);out[v]=0;return 0;}const char*next=strchr(p,'&');if(!next)break;p=next+1;}return ESP_ERR_NOT_FOUND;}
static int httpd_req_recv(httpd_req_t*r,char*out,size_t n){if(r->read>=r->content_len||r->read>=strlen(r->body))return 0;if(n>r->content_len-r->read)n=r->content_len-r->read;if(n>strlen(r->body)-r->read)n=strlen(r->body)-r->read;memcpy(out,r->body+r->read,n);r->read+=n;return n;}
static int httpd_req_async_handler_begin(httpd_req_t*r,httpd_req_t**out){if(async_failure)return ESP_FAIL;r->handle=(void*)1;*out=r;return 0;}
static int httpd_req_to_sockfd(httpd_req_t*r){return 7;}
static int httpd_sess_trigger_close(httpd_handle_t handle,int fd){assert(handle==(void*)1&&fd==7);closed_sessions++;return 0;}
static int httpd_req_async_handler_complete(httpd_req_t*r){r->complete++;return 0;}
'''
HARNESS=r'''
static void hash_string(const char *s,char hex[65]){
 mbedtls_sha256_context h;unsigned char digest[32];
 mbedtls_sha256_init(&h);assert(!mbedtls_sha256_starts(&h,0));
 assert(!mbedtls_sha256_update(&h,(const unsigned char*)s,strlen(s)));
 assert(!mbedtls_sha256_finish(&h,digest));mbedtls_sha256_free(&h);
 for(int i=0;i<32;i++)sprintf(hex+i*2,"%02x",digest[i]);
}
int main(void){
 flux_sd_init();assert(!flux_sd_busy());mount_failure=1;
 httpd_req_t request={0};flux_sd_remount(&request);assert(request.status==503&&!flux_sd_busy()&&request.complete==1);
 mount_failure=0;request=(httpd_req_t){0};flux_sd_remount(&request);assert(request.status==200&&mounted);
 FILE*f=fopen(ROOT "/datasets/a.csv","wb");assert(f);assert(fwrite("a\n1\n2\n",1,6,f)==6);fclose(f);
 const char *valid="{\"format\":\"fluxscope.sd.v1\",\"resources\":[{\"id\":\"data\",\"kind\":\"dataset\",\"name\":\"a.csv\",\"path\":\"datasets/a.csv\",\"bytes\":6,\"sha256\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\",\"input_kind\":\"normalized\"}]}";
 cJSON *j=cJSON_Parse(valid);assert(validate_catalog(j));
 cJSON *v=cJSON_GetArrayItem(cJSON_GetObjectItemCaseSensitive(j,"resources"),0);
 cJSON_ReplaceItemInObjectCaseSensitive(v,"path",cJSON_CreateString("../secret.csv"));assert(!validate_catalog(j));cJSON_Delete(j);
 assert(!safe_path("x/../a.csv"));assert(!safe_path("x//a.csv"));assert(!safe_id("data&other=1"));
 assert(shallow_json(valid,strlen(valid)));assert(!shallow_json("[[[[[[[[[[[[[[[[[]]]]]]]]]]]]]]]]]",34));
 f=fopen(ROOT "/manifest.json","wb");assert(f);fputs(valid,f);fclose(f);
  resource_stat_calls=0;
  request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==200&&catalog&&!flux_sd_busy());
  assert(resource_stat_calls==0); /* Browsing must not walk the resource files. */
 /* Indexed catalogs: allowlist, exact page hash, stale generation, no nested redirects. */
 mkdir(ROOT "/catalogs",0775);mkdir(ROOT "/catalogs/p001",0775);
 f=fopen(ROOT "/catalogs/p001/manifest.json","wb");assert(f);fputs(valid,f);fclose(f);
 char page_hash[65];hash_string(valid,page_hash);
 cJSON *root_index=cJSON_Parse(valid),*pages=cJSON_AddArrayToObject(root_index,"catalogs"),*page=cJSON_CreateObject();
 cJSON_AddItemToArray(pages,page);cJSON_AddStringToObject(page,"id","p001");cJSON_AddStringToObject(page,"kind","model");
 cJSON_AddStringToObject(page,"group","LG");cJSON_AddStringToObject(page,"path","catalogs/p001/manifest.json");
 cJSON_AddStringToObject(page,"sha256",page_hash);cJSON_AddNumberToObject(page,"bytes",strlen(valid));
 assert(validate_catalog_index(root_index));
 cJSON_AddItemToArray(pages,cJSON_Duplicate(page,true));assert(!validate_catalog_index(root_index));cJSON_DeleteItemFromArray(pages,1);
 char *root_text=cJSON_PrintUnformatted(root_index);f=fopen(ROOT "/manifest.json","wb");assert(f);fputs(root_text,f);fclose(f);
 uint32_t old_generation=generation;
 request=(httpd_req_t){.query="catalog=p001"};flux_sd_catalog(&request);assert(request.status==200&&catalog&&generation!=old_generation);
 char old_query[100];snprintf(old_query,sizeof(old_query),"id=data&generation=%"PRIu32,old_generation);
 request=(httpd_req_t){.query=old_query,.range="bytes=0-1"};flux_sd_blob(&request);assert(request.status==409);
 request=(httpd_req_t){.query="catalog=unknown"};flux_sd_catalog(&request);assert(request.status==422&&!catalog);
 request=(httpd_req_t){.query="catalog=../secret"};flux_sd_catalog(&request);assert(request.status==422&&!catalog);
 f=fopen(ROOT "/catalogs/p001/manifest.json","wb");assert(f);fputs("{}",f);fclose(f);
 request=(httpd_req_t){.query="catalog=p001"};flux_sd_catalog(&request);assert(request.status==422&&!catalog);
 cJSON_ReplaceItemInObjectCaseSensitive(page,"path",cJSON_CreateString("datasets/a.csv"));assert(!validate_catalog_index(root_index));
 cJSON_ReplaceItemInObjectCaseSensitive(page,"path",cJSON_CreateString("catalogs/../manifest.json"));assert(!validate_catalog_index(root_index));
 free(root_text);cJSON_Delete(root_index);
 f=fopen(ROOT "/manifest.json","wb");assert(f);fputs(valid,f);fclose(f);
 request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==200&&catalog);
 char query[80];snprintf(query,sizeof(query),"id=data&generation=%"PRIu32,generation);
 request=(httpd_req_t){.query=query,.range="bytes=2-3"};flux_sd_blob(&request);assert(request.status==206&&!strcmp(request.response,"1\n"));
  /* A missing/changed resource remains rejected at the actual selection boundary. */
  f=fopen(ROOT "/datasets/a.csv","wb");assert(f);fputs("short",f);fclose(f);
  request=(httpd_req_t){.query=query,.range="bytes=0-1"};flux_sd_blob(&request);assert(request.status==409&&!catalog&&!flux_sd_busy());
  f=fopen(ROOT "/datasets/a.csv","wb");assert(f);fputs("a\n1\n2\n",f);fclose(f);
  request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==200);
  snprintf(query,sizeof(query),"id=data&generation=%"PRIu32,generation);
  assert(!unlink(ROOT "/datasets/a.csv"));
  request=(httpd_req_t){.query=query,.range="bytes=0-1"};flux_sd_blob(&request);assert(request.status==503&&!catalog&&!flux_sd_busy());
  request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==200); /* Metadata is still readable. */
  f=fopen(ROOT "/datasets/a.csv","wb");assert(f);fputs("a\n1\n2\n",f);fclose(f);
  snprintf(query,sizeof(query),"id=data&generation=%"PRIu32,generation);
 send_failure=1;int closed_before=closed_sessions;
 request=(httpd_req_t){.query=query,.range="bytes=0-1"};flux_sd_blob(&request);assert(closed_sessions==closed_before+1&&!flux_sd_busy());send_failure=0;
 for(int i=0;i<100;i++){request=(httpd_req_t){.query=query,.range="bytes=0-1"};flux_sd_blob(&request);assert(request.status==206&&!flux_sd_busy());}
 task_failure=1;closed_before=closed_sessions;request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==503&&request.complete==1&&closed_sessions==closed_before+1&&!flux_sd_busy());task_failure=0;
 async_failure=1;request=(httpd_req_t){0};assert(flux_sd_catalog(&request)==ESP_FAIL&&!flux_sd_busy());async_failure=0;
 request=(httpd_req_t){.query=query,.range="bytes=0-9"};flux_sd_blob(&request);assert(request.status==416);
 request=(httpd_req_t){.query="id=data&generation=0",.range="bytes=0-1"};flux_sd_blob(&request);assert(request.status==409);
 xSemaphoreTake(sd_lock,0);request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==409);xSemaphoreGive(sd_lock);
 const char *body="{\"format\":\"fluxscope.result.v1\",\"points\":[1,2]}";char expected[65];hash_string(body,expected);
 int before_mount=mount_count;
 request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==200&&!flux_sd_busy()&&mount_count==before_mount+1);
 j=cJSON_Parse(request.response);assert(cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(j,"ok")));cJSON_Delete(j);
 request=(httpd_req_t){.body=body,.expected="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==503);
 flush_failure=1;request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==503&&!flux_sd_busy());flush_failure=0;
 request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)+10};flux_sd_save(&request);assert(request.status==503&&!flux_sd_busy());
 write_failure=1;request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==503&&!flux_sd_busy());write_failure=0;
 read_corruption=1;request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==503&&!flux_sd_busy());read_corruption=0;
 rename_failure=1;request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==503&&!flux_sd_busy());rename_failure=0;
 request=(httpd_req_t){.body="",.expected=expected,.content_len=0};flux_sd_save(&request);assert(request.status==400&&!flux_sd_busy());
 request=(httpd_req_t){.body=body,.expected=expected,.content_len=MAX_FILE+1};flux_sd_save(&request);assert(request.status==400&&!flux_sd_busy());
   /* Commit succeeded but the reply was lost: query and retry must return
     the same durable file without receiving/writing another payload. */
  request=(httpd_req_t){.body=body,.expected=expected,.save_id=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==200);
  char receipt_query[80];snprintf(receipt_query,sizeof(receipt_query),"id=%s",expected);
  request=(httpd_req_t){.query=receipt_query};flux_sd_receipt(&request);assert(request.status==200);j=cJSON_Parse(request.response);assert(!strcmp(cJSON_GetObjectItemCaseSensitive(j,"sha256")->valuestring,expected));cJSON_Delete(j);
  request=(httpd_req_t){.body="",.expected=expected,.save_id=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==200&&request.read==0);
  request=(httpd_req_t){.body=body,.expected="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",.save_id=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==409);
  read_corruption=1;request=(httpd_req_t){.body=body,.expected=expected,.save_id=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==409);read_corruption=0;
  char identified_path[256];snprintf(identified_path,sizeof(identified_path),ROOT "/results/save-%s.zip",expected);unlink(identified_path);
  clock_value=999;clock_frozen=true;
 FILE*sentinel=fopen(ROOT "/results/run-999-00003039.zip","wb");assert(sentinel);fputs("keep",sentinel);fclose(sentinel);
 request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==409&&!flux_sd_busy());
 char saved[8]={0};sentinel=fopen(ROOT "/results/run-999-00003039.zip","rb");assert(fread(saved,1,4,sentinel)==4&&!strcmp(saved,"keep"));fclose(sentinel);unlink(ROOT "/results/run-999-00003039.zip");
 sentinel=fopen(ROOT "/results/run-999-00003039.zip.part","wb");assert(sentinel);fputs("keep",sentinel);fclose(sentinel);
 request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==507&&!flux_sd_busy());
 memset(saved,0,sizeof(saved));sentinel=fopen(ROOT "/results/run-999-00003039.zip.part","rb");assert(fread(saved,1,4,sentinel)==4&&!strcmp(saved,"keep"));fclose(sentinel);unlink(ROOT "/results/run-999-00003039.zip.part");
 clock_frozen=false;
 free_space=0;request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==507&&!flux_sd_busy());free_space=1024ULL*1024*1024;
 request=(httpd_req_t){0};flux_sd_eject(&request);assert(request.status==200&&!mounted&&!card&&!flux_sd_busy());
 int after_eject_mounts=mount_count;assert(ejected);
 request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==409&&!strcmp(request.response,"SD_EJECTED")&&!mounted&&mount_count==after_eject_mounts);
 request=(httpd_req_t){.query=query,.range="bytes=0-1"};flux_sd_blob(&request);assert(request.status==409&&!mounted&&mount_count==after_eject_mounts);
 request=(httpd_req_t){.body=body,.expected=expected,.content_len=strlen(body)};flux_sd_save(&request);assert(request.status==409&&!mounted&&mount_count==after_eject_mounts);
 request=(httpd_req_t){0};flux_sd_status(&request);j=cJSON_Parse(request.response);assert(cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(j,"ejected")));cJSON_Delete(j);
 request=(httpd_req_t){0};flux_sd_remount(&request);assert(request.status==200&&mounted&&!ejected&&mount_count==after_eject_mounts+1);
 int before_refresh=mount_count;request=(httpd_req_t){0};flux_sd_catalog(&request);assert(request.status==200&&mount_count==before_refresh);
  /* Explicit archive lifecycle, safe IDs, stable pages and generated-file cleanup. */
  assert(flux_sd_record_begin(65536)==ESP_OK&&flux_sd_busy());
  request=(httpd_req_t){.query="kind=results"};flux_sd_archive(&request);assert(request.status==409);
  flux_sd_record_end();assert(!flux_sd_busy());
  mkdir(ROOT "/recordings",0775);
  FILE *item=fopen(ROOT "/recordings/record-11111111111111111111111111111111.json","wb");assert(item);
  fputs("{\"format\":\"fluxscope.recording.v1\",\"id\":\"11111111111111111111111111111111\",\"name\":\"original recording name\",\"state\":\"recording\",\"created_at\":null,\"committed_bytes\":4,\"chunks\":[{\"index\":0,\"bytes\":4}]}",item);fclose(item);
  item=fopen(ROOT "/recordings/record-11111111111111111111111111111111-00000.jsonl","wb");assert(item);fwrite("1,2\n",1,4,item);fclose(item);
  request=(httpd_req_t){.query="kind=recordings"};flux_sd_archive(&request);assert(request.status==200);
  j=cJSON_Parse(request.response);assert(j);cJSON *records=cJSON_GetObjectItemCaseSensitive(j,"items");assert(cJSON_GetArraySize(records)==1);assert(!strcmp(cJSON_GetObjectItemCaseSensitive(cJSON_GetArrayItem(records,0),"state")->valuestring,"interrupted"));uint32_t archive_generation=cJSON_GetObjectItemCaseSensitive(j,"generation")->valuedouble;cJSON_Delete(j);
  assert(rename(ROOT "/recordings/record-11111111111111111111111111111111.json",ROOT "/recordings/record-11111111111111111111111111111111.json.bak")==0);
  item=fopen(ROOT "/recordings/record-11111111111111111111111111111111.json","wb");assert(item);fputs("{torn",item);fclose(item);
  request=(httpd_req_t){.query="kind=recordings"};flux_sd_archive(&request);assert(request.status==200);cJSON *recovery=cJSON_Parse(request.response);assert(cJSON_GetArraySize(cJSON_GetObjectItem(recovery,"items"))==1);assert(cJSON_IsTrue(cJSON_GetObjectItem(cJSON_GetArrayItem(cJSON_GetObjectItem(recovery,"items"),0),"recovered_index")));cJSON_Delete(recovery);
  request=(httpd_req_t){.query="kind=recordings&id=11111111111111111111111111111111"};flux_sd_archive_blob(&request);assert(request.status==200);recovery=cJSON_Parse(request.response);assert(recovery&&cJSON_GetArraySize(cJSON_GetObjectItem(recovery,"chunks"))==1);cJSON_Delete(recovery);
  request=(httpd_req_t){.query="kind=recordings&id=11111111111111111111111111111111&chunk=0"};flux_sd_archive_blob(&request);assert(request.status==200&&request.response_len==4&&!memcmp(request.response,"1,2\n",4));
  request=(httpd_req_t){.query="kind=results&id=../../datasets/a"};flux_sd_archive_blob(&request);assert(request.status==400);
  char deletion[256];snprintf(deletion,sizeof(deletion),"{\"kind\":\"recordings\",\"id\":\"11111111111111111111111111111111\",\"confirm\":true,\"generation\":%" PRIu32 "}",archive_generation);
  request=(httpd_req_t){.body=deletion,.content_len=strlen(deletion)};flux_sd_archive_remove(&request);assert(request.status==200&&!flux_sd_busy());
  struct stat protected_file;assert(stat(ROOT "/datasets/a.csv",&protected_file)==0&&protected_file.st_size==6);
  assert(stat(ROOT "/recordings/record-11111111111111111111111111111111.json",&protected_file)!=0);
  char stale_archive[96];snprintf(stale_archive,sizeof(stale_archive),"kind=results&cursor=1&generation=%" PRIu32,archive_generation);
  request=(httpd_req_t){.query=stale_archive};flux_sd_archive(&request);assert(request.status==409);
  for(int i=0;i<28;i++){char item_path[200];snprintf(item_path,sizeof(item_path),ROOT "/results/run-%d-abcdef01.zip",90000+i);item=fopen(item_path,"wb");assert(item);fputs("zip fixture",item);fclose(item);}
  request=(httpd_req_t){.query="kind=results"};flux_sd_archive(&request);assert(request.status==200);j=cJSON_Parse(request.response);assert(j&&cJSON_GetArraySize(cJSON_GetObjectItemCaseSensitive(j,"items"))==24&&cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(j,"more")));uint32_t archive_cursor=cJSON_GetObjectItemCaseSensitive(j,"cursor")->valuedouble;archive_generation=cJSON_GetObjectItemCaseSensitive(j,"generation")->valuedouble;cJSON_Delete(j);
  snprintf(stale_archive,sizeof(stale_archive),"kind=results&cursor=%" PRIu32 "&generation=%" PRIu32,archive_cursor,archive_generation);request=(httpd_req_t){.query=stale_archive};flux_sd_archive(&request);assert(request.status==200);j=cJSON_Parse(request.response);assert(j&&cJSON_GetArraySize(cJSON_GetObjectItemCaseSensitive(j,"items"))>0);cJSON_Delete(j);
  for(int i=0;i<28;i++){char item_path[200];snprintf(item_path,sizeof(item_path),ROOT "/results/run-%d-abcdef01.zip",90000+i);assert(unlink(item_path)==0);}
 request=(httpd_req_t){0};flux_sd_eject(&request);assert(request.status==200&&!mounted&&ejected);
  request=(httpd_req_t){.query="kind=results"};flux_sd_archive(&request);assert(request.status==409&&!mounted);
  assert(flux_sd_record_begin(65536)!=ESP_OK&&!mounted&&!flux_sd_busy());
 free(sd_lock);puts("PASS actual C: mount error/retry; no autoformat; path/catalog/depth validation; ranges/stale/busy; real write/hash/readback; full-card/short-write/readback/rename/size rejection; session close; task failures; 100-request reuse; eject");
 return 0;
}
'''
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);headers=root/'include';headers.mkdir()
 common=COMMON
 if os.name=='nt':
  common=common.replace('#include <sys/stat.h>','#include <sys/stat.h>\n#include <direct.h>\n#include <io.h>\n#define mkdir(path,mode) _mkdir(path)').replace('flush_failure?-1:fsync(fd)','flush_failure?-1:_commit(fd)')
 (headers/'common.h').write_text(common)
 for name in ['esp_http_server.h','freertos/FreeRTOS.h','freertos/task.h','freertos/semphr.h','driver/spi_master.h','driver/sdspi_host.h','esp_vfs_fat.h','esp_random.h','esp_timer.h']:
  p=headers/name;p.parent.mkdir(exist_ok=True,parents=True);p.write_text('#include "common.h"\n')
 if os.name=='nt':
  cjson=Path(os.environ['FLUX_TEST_CJSON_SOURCE']);shutil.copy2(cjson.with_suffix('.h'),headers/'cJSON.h')
 else:(headers/'cJSON.h').write_text('#include <cjson/cJSON.h>\n')
 if os.name=='nt':
  p=headers/'mbedtls/sha256.h';p.parent.mkdir();p.write_text((ROOT/'tests/ota_windows_sha.h').read_text())
 else:
  p=headers/'mbedtls/sha256.h';p.parent.mkdir();p.write_text('#include "/usr/include/mbedtls/sha256.h"\n#include <mbedtls/version.h>\n#if MBEDTLS_VERSION_MAJOR < 3\n#define mbedtls_sha256_starts mbedtls_sha256_starts_ret\n#define mbedtls_sha256_update mbedtls_sha256_update_ret\n#define mbedtls_sha256_finish mbedtls_sha256_finish_ret\n#endif\n')
 source=(ROOT/'firmware/main/sd_resources.c').read_text()
 mount=root/'card';(mount/'fluxscope/datasets').mkdir(parents=True)
 source=source.replace('/sdcard',mount.as_posix())
 (root/'sd_resources.h').write_text((ROOT/'firmware/main/sd_resources.h').read_text())
 (root/'test.c').write_text(source+'\n'+HARNESS)
 executable=root/'test'
 if os.name=='nt':
  compiler=json.loads(os.environ['FLUX_TEST_CC']);cmd=compiler+['-std=gnu11','-Wall','-Werror','-Wno-unused-function','-Wno-unused-variable','-Wno-deprecated-declarations','-I'+str(headers),str(root/'test.c'),str(cjson),'-o',str(executable.with_suffix('.exe')),'-lbcrypt'];executable=executable.with_suffix('.exe')
 else:cmd=['gcc','-std=gnu11','-Wall','-Werror=misleading-indentation','-g','-fsanitize=address,undefined','-I'+str(headers),str(root/'test.c'),'-o',str(executable),'-lcjson','-lmbedcrypto','-lm']
 subprocess.run(cmd,check=True)
 subprocess.run([str(executable)],check=True,timeout=30)
 assert not list((mount/"fluxscope/results").glob("*.part")),"failed writes left temporary files"
 assert len(list((mount/"fluxscope/results").glob("*.zip")))==1,"failed writes committed result files"
