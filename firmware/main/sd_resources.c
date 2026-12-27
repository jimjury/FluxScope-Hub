/* SPI SD resources and explicit result export. No execution of card-supplied code.
 * No auto-format; all input resources opened rb. Writes are confined to results/.
 * A single async worker owns mount, catalog, reads and writes under sd_lock.
 */
#include "sd_resources.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <math.h>
#include <errno.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <inttypes.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "driver/spi_master.h"
#include "driver/sdspi_host.h"
#include "esp_vfs_fat.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "mbedtls/sha256.h"
#include "cJSON.h"

#define ROOT "/sdcard/fluxscope"
#define MAX_MANIFEST (64*1024)
#define MAX_FILE (32*1024*1024)
#define MAX_CHUNK (256*1024)
#define BUFFER_SIZE (16*1024)
static SemaphoreHandle_t sd_lock;
static sdmmc_card_t *card;
static bool bus_ready;
static volatile bool mounted;
static volatile bool ejected;
static volatile esp_err_t last_error;
static uint32_t generation;
static volatile uint32_t progress_bytes,progress_total;
static volatile int phase; /* 0 idle, 1 mounting/catalog, 2 reading, 3 writing, 4 verifying, 5 ejecting */
static cJSON *catalog;
static const char *str(cJSON *j,const char *k){cJSON *v=cJSON_GetObjectItemCaseSensitive(j,k);return cJSON_IsString(v)?v->valuestring:NULL;}
static esp_err_t fail(httpd_req_t *r,const char *status,const char *code){
    httpd_resp_set_status(r,status);httpd_resp_set_type(r,"text/plain; charset=utf-8");
    httpd_resp_set_hdr(r,"Cache-Control","no-store");return httpd_resp_sendstr(r,code);
}
static esp_err_t json(httpd_req_t *r,cJSON *j){
    char *s=cJSON_PrintUnformatted(j);cJSON_Delete(j);
    if(!s)return fail(r,"500 Internal Server Error","SD_MEMORY");
    httpd_resp_set_type(r,"application/json");httpd_resp_set_hdr(r,"Cache-Control","no-store");
    esp_err_t e=httpd_resp_sendstr(r,s);free(s);return e;
}
static bool hex64(const char *s){if(!s||strlen(s)!=64)return false;for(int i=0;i<64;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return false;return true;}
static bool safe_id(const char *s){if(!s||!*s||strlen(s)>64)return false;for(;*s;s++)if(!((*s>='a'&&*s<='z')||(*s>='A'&&*s<='Z')||(*s>='0'&&*s<='9')||*s=='_'||*s=='-'))return false;return true;}
static bool safe_path(const char *s){
    if(!s||!*s||strlen(s)>160||s[0]=='/'||strstr(s,"..")||strstr(s,"//")||s[strlen(s)-1]=='/')return false;
    for(const char *p=s;*p;p++)if(!((*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||(*p>='0'&&*p<='9')||strchr("_-./",*p)))return false;
    return true;
}
static bool suffix(const char *s,const char *end){size_t a=strlen(s),b=strlen(end);return a>=b&&!strcasecmp(s+a-b,end);}
static void clear_catalog(void){cJSON_Delete(catalog);catalog=NULL;generation++;}
static esp_err_t unmount_card(void){
    esp_err_t result=ESP_OK;
    clear_catalog();mounted=false;
    if(card){result=esp_vfs_fat_sdcard_unmount("/sdcard",card);card=NULL;}
    if(bus_ready){esp_err_t e=spi_bus_free(SPI2_HOST);if(e!=ESP_OK)result=e;bus_ready=false;}
    return result;
}
static esp_err_t mount_card(void){
    if(mounted)return ESP_OK;
    if(card||bus_ready)unmount_card();
    /* Reject unsafe/reserved GPIO assignments even if overridden in sdkconfig. */
    const int pins[]={CONFIG_HUB_SD_SCK,CONFIG_HUB_SD_MOSI,CONFIG_HUB_SD_MISO,CONFIG_HUB_SD_CS};
    for(int i=0;i<4;i++){
        int p=pins[i];
        if(p==0||p==3||p==19||p==20||(p>=22&&p<=37)||p==45||p==46||p==48||p<0||p>48)return ESP_ERR_INVALID_ARG;
        for(int j=0;j<i;j++)if(p==pins[j])return ESP_ERR_INVALID_ARG;
    }
    spi_bus_config_t bus={.mosi_io_num=CONFIG_HUB_SD_MOSI,.miso_io_num=CONFIG_HUB_SD_MISO,
        .sclk_io_num=CONFIG_HUB_SD_SCK,.quadwp_io_num=-1,.quadhd_io_num=-1,.max_transfer_sz=BUFFER_SIZE};
    esp_err_t e=spi_bus_initialize(SPI2_HOST,&bus,SPI_DMA_CH_AUTO);if(e!=ESP_OK)return e;
    bus_ready=true;
    sdmmc_host_t host=SDSPI_HOST_DEFAULT();host.slot=SPI2_HOST;host.max_freq_khz=4000;
    sdspi_device_config_t slot=SDSPI_DEVICE_CONFIG_DEFAULT();slot.host_id=SPI2_HOST;slot.gpio_cs=CONFIG_HUB_SD_CS;
    esp_vfs_fat_sdmmc_mount_config_t cfg={.format_if_mount_failed=false,.max_files=3,.allocation_unit_size=16*1024,.disk_status_check_enable=true};
    e=esp_vfs_fat_sdspi_mount("/sdcard",&host,&slot,&cfg,&card);
    if(e!=ESP_OK){unmount_card();return e;}
    mounted=true;last_error=ESP_OK;generation++;return ESP_OK;
}
static bool validate_catalog(cJSON *j){
    const char *format=str(j,"format");cJSON *items=cJSON_GetObjectItemCaseSensitive(j,"resources");
    int count=cJSON_GetArraySize(items);
    if(!format||strcmp(format,"fluxscope.sd.v1")||!cJSON_IsArray(items)||count<1||count>128)return false;
    for(int i=0;i<count;i++){
        cJSON *v=cJSON_GetArrayItem(items,i);const char *id=str(v,"id"),*kind=str(v,"kind"),*path=str(v,"path"),*name=str(v,"name");
        cJSON *n=cJSON_GetObjectItemCaseSensitive(v,"bytes");
        if(!safe_id(id)||!kind||!safe_path(path)||!name||!*name||strlen(name)>192||!hex64(str(v,"sha256"))||
           !cJSON_IsNumber(n)||!isfinite(n->valuedouble)||n->valuedouble<1||n->valuedouble>MAX_FILE||floor(n->valuedouble)!=n->valuedouble)return false;
        if(!strcmp(kind,"dataset")){
            const char *role=str(v,"input_kind");
            if((!suffix(path,".csv")&&!suffix(path,".tsv")&&!(suffix(path,".json")&&str(cJSON_GetObjectItemCaseSensitive(v,"metadata"),"task_profile")&&!strcmp(str(cJSON_GetObjectItemCaseSensitive(v,"metadata"),"task_profile"),"soh")&&str(cJSON_GetObjectItemCaseSensitive(v,"metadata"),"role")&&!strcmp(str(cJSON_GetObjectItemCaseSensitive(v,"metadata"),"role"),"experiment")))||n->valuedouble>16*1024*1024||!role||(strcmp(role,"raw")&&strcmp(role,"normalized")))return false;
        }else if(!strcmp(kind,"model")){if(!suffix(path,".flux.json"))return false;}
        else if(!strcmp(kind,"scaler")){if(!suffix(path,".json")||n->valuedouble>1024*1024)return false;}
        else return false;
        for(int k=0;k<i;k++){cJSON *prev=cJSON_GetArrayItem(items,k);if(!strcmp(id,str(prev,"id"))||!strcasecmp(path,str(prev,"path")))return false;}
        /* Listing validates declarations only. Walking every referenced file on
         * FAT makes large catalogs quadratic in directory lookups. The selected
         * resource is opened and size-checked by send_blob; the browser verifies
         * its complete SHA256 before import. Never scan weights/data to browse. */
    }
    for(int i=0;i<count;i++){
        cJSON *v=cJSON_GetArrayItem(items,i);const char *sid=str(v,"scaler_id");
        if(!sid)continue;
        bool found=false;
        for(int k=0;k<count;k++){cJSON *s=cJSON_GetArrayItem(items,k);if(!strcmp(str(s,"id"),sid)&&!strcmp(str(s,"kind"),"scaler"))found=true;}
        if(!found||strcmp(str(v,"kind"),"model"))return false;
    }
    return true;
}
static bool shallow_json(const char *s,size_t n){
    int depth=0;bool quoted=false,escape=false;
    for(size_t i=0;i<n;i++){
        char c=s[i];if(!c)return false;
        if(quoted){if(escape)escape=false;else if(c=='\\')escape=true;else if(c=='"')quoted=false;}
        else if(c=='"')quoted=true;
        else if(c=='{'||c=='['){if(++depth>16)return false;}
        else if(c=='}'||c==']'){if(--depth<0)return false;}
    }
    return !quoted&&depth==0;
}
static bool validate_catalog_index(cJSON *j){
    cJSON *pages=cJSON_GetObjectItemCaseSensitive(j,"catalogs");
    if(!pages)return true; /* Original single-manifest cards remain supported. */
    if(!cJSON_IsArray(pages)||cJSON_GetArraySize(pages)<1||cJSON_GetArraySize(pages)>64)return false;
    cJSON *v;int i=0;
    cJSON_ArrayForEach(v,pages){
        const char *id=str(v,"id"),*path=str(v,"path"),*group=str(v,"group"),*kind=str(v,"kind");
        cJSON *n=cJSON_GetObjectItemCaseSensitive(v,"bytes");
        if(!safe_id(id)||!safe_path(path)||strncmp(path,"catalogs/",9)||!suffix(path,"/manifest.json")||
           !group||strlen(group)>192||!kind||(strcmp(kind,"model")&&strcmp(kind,"dataset"))||!hex64(str(v,"sha256"))||
           !cJSON_IsNumber(n)||!isfinite(n->valuedouble)||n->valuedouble<1||n->valuedouble>MAX_MANIFEST||floor(n->valuedouble)!=n->valuedouble)return false;
        for(int k=0;k<i;k++){cJSON *p=cJSON_GetArrayItem(pages,k);if(!strcmp(id,str(p,"id"))||!strcasecmp(path,str(p,"path")))return false;}
        i++;
    }
    return true;
}
static esp_err_t read_manifest(const char *path,cJSON *entry,cJSON **out){
    char full[192];snprintf(full,sizeof(full),ROOT "/%s",path);
    FILE *f=fopen(full,"rb");if(!f)return ESP_ERR_NOT_FOUND;
    struct stat st;if(fstat(fileno(f),&st)||st.st_size<1||st.st_size>MAX_MANIFEST){fclose(f);return ESP_ERR_INVALID_SIZE;}
    char *buf=malloc((size_t)st.st_size+1);if(!buf){fclose(f);return ESP_ERR_NO_MEM;}
    size_t n=fread(buf,1,(size_t)st.st_size,f);bool bad=ferror(f)||n!=(size_t)st.st_size;fclose(f);buf[n]=0;
    const char *end=NULL;cJSON *j=(bad||!shallow_json(buf,n))?NULL:cJSON_ParseWithLengthOpts(buf,n+1,&end,true);
    if(entry){
        unsigned char digest[32];char hex[65];mbedtls_sha256_context h;mbedtls_sha256_init(&h);
        bool good=mbedtls_sha256_starts(&h,0)==0&&mbedtls_sha256_update(&h,(const unsigned char*)buf,n)==0&&mbedtls_sha256_finish(&h,digest)==0;
        mbedtls_sha256_free(&h);
        if(good){for(int i=0;i<32;i++)snprintf(hex+i*2,3,"%02x",digest[i]);}
        if(!good||bad||(double)n!=cJSON_GetObjectItemCaseSensitive(entry,"bytes")->valuedouble||strcmp(hex,str(entry,"sha256"))){free(buf);cJSON_Delete(j);return ESP_ERR_INVALID_ARG;}
    }
    free(buf);if(!j){return ESP_ERR_INVALID_ARG;}
    *out=j;return ESP_OK;
}
static esp_err_t load_catalog(httpd_req_t *r){
    clear_catalog();cJSON *root=NULL;
    esp_err_t e=read_manifest("manifest.json",NULL,&root);if(e!=ESP_OK)return e;
    const char *format=str(root,"format");
    if(!format||strcmp(format,"fluxscope.sd.v1")||!validate_catalog_index(root)){cJSON_Delete(root);return ESP_ERR_INVALID_ARG;}
    char query[128],selected[65]="";
    if(httpd_req_get_url_query_str(r,query,sizeof(query))==ESP_OK&&
       (httpd_query_key_value(query,"catalog",selected,sizeof(selected))!=ESP_OK||!safe_id(selected))){cJSON_Delete(root);return ESP_ERR_INVALID_ARG;}
    cJSON *j=root;
    if(*selected){
        cJSON *entry=NULL,*v,*pages=cJSON_GetObjectItemCaseSensitive(root,"catalogs");
        cJSON_ArrayForEach(v,pages){if(!strcmp(selected,str(v,"id")))entry=v;}
        if(!entry){cJSON_Delete(root);return ESP_ERR_NOT_FOUND;}
        j=NULL;e=read_manifest(str(entry,"path"),entry,&j);
        if(e!=ESP_OK){cJSON_Delete(root);return e;}
        /* Pages cannot redirect to further manifests; only the root allowlist is used. */
        if(cJSON_GetObjectItemCaseSensitive(j,"catalogs")){cJSON_Delete(j);cJSON_Delete(root);return ESP_ERR_INVALID_ARG;}
        cJSON_Delete(root);
    }
    if(!validate_catalog(j)){cJSON_Delete(j);return ESP_ERR_INVALID_ARG;}
    catalog=j;return ESP_OK;
}
static cJSON *find_resource(const char *id){
    cJSON *items=cJSON_GetObjectItemCaseSensitive(catalog,"resources"),*v;
    cJSON_ArrayForEach(v,items){if(!strcmp(id,str(v,"id")))return v;}return NULL;
}
static esp_err_t send_blob(httpd_req_t *r){
    char query[160],id[65],gen[24],range[96];
    if(httpd_req_get_url_query_str(r,query,sizeof(query))!=ESP_OK||
       httpd_query_key_value(query,"id",id,sizeof(id))!=ESP_OK||
       httpd_query_key_value(query,"generation",gen,sizeof(gen))!=ESP_OK||!safe_id(id))return fail(r,"400 Bad Request","SD_REQUEST");
    char expected[24];snprintf(expected,sizeof(expected),"%" PRIu32,generation);
    if(!catalog||strcmp(gen,expected))return fail(r,"409 Conflict","SD_CHANGED");
    cJSON *v=find_resource(id);if(!v)return fail(r,"404 Not Found","SD_RESOURCE_MISSING");
    size_t size=(size_t)cJSON_GetObjectItemCaseSensitive(v,"bytes")->valuedouble,start=0,end=0;
    unsigned long a=0,b=0;int used=0;
    if(httpd_req_get_hdr_value_str(r,"Range",range,sizeof(range))!=ESP_OK||
       sscanf(range,"bytes=%lu-%lu%n",&a,&b,&used)!=2||range[used]||a>b||b>=size||b-a+1>MAX_CHUNK)
        return fail(r,"416 Range Not Satisfiable","SD_RANGE");
    start=a;end=b;
    char path[192];snprintf(path,sizeof(path),ROOT "/%s",str(v,"path"));FILE *f=fopen(path,"rb");
    if(!f){last_error=ESP_FAIL;clear_catalog();return fail(r,"503 Service Unavailable","SD_READ");}
    struct stat st;
    if(fstat(fileno(f),&st)||!S_ISREG(st.st_mode)||st.st_size!=(off_t)size||fseek(f,(long)start,SEEK_SET)){
        fclose(f);last_error=ESP_FAIL;clear_catalog();return fail(r,"409 Conflict","SD_CHANGED");
    }
    char *buf=malloc(BUFFER_SIZE);if(!buf){fclose(f);return fail(r,"503 Service Unavailable","SD_MEMORY");}
    httpd_resp_set_status(r,"206 Partial Content");httpd_resp_set_type(r,"application/octet-stream");
    httpd_resp_set_hdr(r,"Cache-Control","no-store");httpd_resp_set_hdr(r,"X-Content-Type-Options","nosniff");
    char cr[96];snprintf(cr,sizeof(cr),"bytes %u-%u/%u",(unsigned)start,(unsigned)end,(unsigned)size);
    httpd_resp_set_hdr(r,"Content-Range",cr);httpd_resp_set_hdr(r,"Accept-Ranges","bytes");
    size_t left=end-start+1;progress_total=left;progress_bytes=0;phase=2;esp_err_t e=ESP_OK;
    while(left){size_t want=left>BUFFER_SIZE?BUFFER_SIZE:left,n=fread(buf,1,want,f);
        if(n!=want){e=ESP_FAIL;last_error=ESP_FAIL;clear_catalog();break;}
        e=httpd_resp_send_chunk(r,buf,n);if(e!=ESP_OK)break;left-=n;progress_bytes+=n;
    }
    free(buf);fclose(f);if(e==ESP_OK)e=httpd_resp_send_chunk(r,NULL,0);return e;
}
static esp_err_t result_receipt(httpd_req_t *r,const char *provided,const char *expected){
 char id[65]={0},query[192]={0};
 if(provided)strlcpy(id,provided,sizeof(id));
 else if(httpd_req_get_url_query_str(r,query,sizeof(query))!=ESP_OK||httpd_query_key_value(query,"id",id,sizeof(id))!=ESP_OK)return fail(r,"400 Bad Request","SD_RESULT_ID");
 if(!hex64(id))return fail(r,"400 Bad Request","SD_RESULT_ID");
 char path[192];snprintf(path,sizeof(path),ROOT "/results/save-%s.zip",id);
 FILE *f=fopen(path,"rb");if(!f)return fail(r,"404 Not Found","SD_RESULT_NOT_FOUND");
 mbedtls_sha256_context h;mbedtls_sha256_init(&h);bool good=mbedtls_sha256_starts(&h,0)==0;
 unsigned char block[1024],digest[32];char hex[65];size_t total=0,n;
 while(good&&(n=fread(block,1,sizeof(block),f))>0){total+=n;if(total>MAX_FILE||mbedtls_sha256_update(&h,block,n))good=false;}
 if(ferror(f)||mbedtls_sha256_finish(&h,digest)){good=false;}
 mbedtls_sha256_free(&h);if(fclose(f)){good=false;}
 if(!good)return fail(r,"503 Service Unavailable","SD_VERIFY");
 for(int i=0;i<32;i++)snprintf(hex+i*2,3,"%02x",digest[i]);
 if(expected&&strcmp(hex,expected))return fail(r,"409 Conflict","SD_RESULT_ID_CONFLICT");
 cJSON *j=cJSON_CreateObject();cJSON_AddBoolToObject(j,"ok",true);cJSON_AddStringToObject(j,"save_id",id);cJSON_AddStringToObject(j,"path",path+strlen("/sdcard"));cJSON_AddStringToObject(j,"sha256",hex);cJSON_AddNumberToObject(j,"bytes",total);return json(r,j);
}
static esp_err_t save_result(httpd_req_t *r){
    httpd_resp_set_hdr(r,"Connection","close");
    char expected[65];if(r->content_len<1||r->content_len>MAX_FILE||
       httpd_req_get_hdr_value_str(r,"X-Content-SHA256",expected,sizeof(expected))!=ESP_OK||!hex64(expected))
        return fail(r,"400 Bad Request","SD_RESULT_SIZE_OR_HASH");
    char save_id[65]={0};bool identified=httpd_req_get_hdr_value_str(r,"X-Save-ID",save_id,sizeof(save_id))==ESP_OK;
    if(identified&&!hex64(save_id))return fail(r,"400 Bad Request","SD_RESULT_ID");
    if(identified){char previous[192];struct stat old;snprintf(previous,sizeof(previous),ROOT "/results/save-%s.zip",save_id);if(stat(previous,&old)==0)return result_receipt(r,save_id,expected);}
    uint64_t total=0,available=0;
    if(esp_vfs_fat_info("/sdcard",&total,&available)!=ESP_OK)return fail(r,"503 Service Unavailable","SD_WRITE");
    if(available<(uint64_t)r->content_len+64*1024)return fail(r,"507 Insufficient Storage","SD_WRITE");
    if(mkdir(ROOT,0775)&&errno!=EEXIST)return fail(r,"507 Insufficient Storage","SD_WRITE");
    if(mkdir(ROOT "/results",0775)&&errno!=EEXIST)return fail(r,"507 Insufficient Storage","SD_WRITE");
    char path[160],temp[168];
    snprintf(path,sizeof(path),ROOT "/results/run-%" PRId64 "-%08" PRIx32 ".zip",esp_timer_get_time(),esp_random());
    if(identified)snprintf(path,sizeof(path),ROOT "/results/save-%s.zip",save_id);
    snprintf(temp,sizeof(temp),"%s.part",path);
    if(identified)unlink(temp);
    struct stat existing;
    if(stat(path,&existing)==0)return fail(r,"409 Conflict","SD_RESULT_EXISTS");
    int fd=open(temp,O_WRONLY|O_CREAT|O_EXCL,0664);
    if(fd<0)return fail(r,"507 Insufficient Storage","SD_WRITE");
    FILE *f=fdopen(fd,"wb");
    if(!f){close(fd);unlink(temp);return fail(r,"503 Service Unavailable","SD_MEMORY");}
    char *buf=malloc(BUFFER_SIZE);if(!buf){fclose(f);unlink(temp);return fail(r,"503 Service Unavailable","SD_MEMORY");}
    mbedtls_sha256_context hash;mbedtls_sha256_init(&hash);bool good=mbedtls_sha256_starts(&hash,0)==0;
    size_t left=r->content_len;progress_total=left;progress_bytes=0;phase=3;
    while(good&&left){
        int n=httpd_req_recv(r,buf,left>BUFFER_SIZE?BUFFER_SIZE:left);
        if(n<=0){good=false;break;}
        if(fwrite(buf,1,(size_t)n,f)!=(size_t)n||mbedtls_sha256_update(&hash,(const unsigned char*)buf,(size_t)n))good=false;
        left-=(size_t)n;progress_bytes+=(size_t)n;
    }
    unsigned char digest[32]={0};char hex[65]={0};
    if(good&&mbedtls_sha256_finish(&hash,digest)==0){for(int i=0;i<32;i++)snprintf(hex+i*2,3,"%02x",digest[i]);}
    else good=false;
    mbedtls_sha256_free(&hash);free(buf);
    if(fflush(f)||fsync(fileno(f)))good=false;
    if(fclose(f))good=false;
    if(!good||strcmp(hex,expected)){unlink(temp);last_error=ESP_FAIL;return fail(r,"503 Service Unavailable","SD_SAVE_INCOMPLETE");}
    /* Read back actual file bytes before committing the final name. */
    phase=4;progress_bytes=0;
    f=fopen(temp,"rb");if(!f){unlink(temp);return fail(r,"503 Service Unavailable","SD_VERIFY");}
    unsigned char block[1024];mbedtls_sha256_init(&hash);good=mbedtls_sha256_starts(&hash,0)==0;
    size_t n;while(good&&(n=fread(block,1,sizeof(block),f))>0){if(mbedtls_sha256_update(&hash,block,n))good=false;progress_bytes+=n;}
    if(ferror(f))good=false;
    if(mbedtls_sha256_finish(&hash,digest))good=false;
    mbedtls_sha256_free(&hash);if(fclose(f))good=false;
    for(int i=0;i<32;i++)snprintf(hex+i*2,3,"%02x",digest[i]);
    if(!good||strcmp(hex,expected)||rename(temp,path)){unlink(temp);return fail(r,"503 Service Unavailable","SD_VERIFY");}
    if(identified){last_error=ESP_OK;return result_receipt(r,save_id,expected);}
    last_error=ESP_OK;cJSON *j=cJSON_CreateObject();cJSON_AddBoolToObject(j,"ok",true);
    cJSON_AddStringToObject(j,"path",path+strlen("/sdcard"));cJSON_AddStringToObject(j,"sha256",hex);
    cJSON_AddNumberToObject(j,"bytes",r->content_len);return json(r,j);
}
typedef struct{httpd_req_t *r;int op;} work_t;
static void worker(void *arg){
    work_t *w=arg;httpd_req_t *r=w->r;int op=w->op;free(w);
    esp_err_t e=ESP_OK,io=ESP_OK;
    if(op==4)ejected=true;
    if(op!=3&&op!=4&&(ejected||!mounted)){
        fail(r,"409 Conflict",ejected?"SD_EJECTED":"SD_NOT_MOUNTED");
    }else{
    if(op==3||op==4||op==5)e=unmount_card();
    if(e==ESP_OK&&(op==3||op==5))e=mount_card();
    if(op==3&&e==ESP_OK)ejected=false;
    last_error=e;
    if(e!=ESP_OK)fail(r,"503 Service Unavailable","SD_UNAVAILABLE");
    else if(op==1){
        e=load_catalog(r);last_error=e;
        if(e!=ESP_OK)fail(r,"422 Unprocessable Entity","SD_MANIFEST_INVALID_OR_MISSING");
        else{cJSON *j=cJSON_Duplicate(catalog,true);if(j){cJSON_AddNumberToObject(j,"generation",generation);json(r,j);}else fail(r,"503 Service Unavailable","SD_MEMORY");}
    }else if(op==2)io=send_blob(r);
    else if(op==5)io=save_result(r);
    else if(op==6)io=result_receipt(r,NULL,NULL);
    else{cJSON *j=cJSON_CreateObject();cJSON_AddBoolToObject(j,"mounted",mounted);json(r,j);}
    }
    phase=0;progress_bytes=progress_total=0;
    httpd_handle_t server=r->handle;int socket=httpd_req_to_sockfd(r);
    httpd_req_async_handler_complete(r);
    if(op==5||io!=ESP_OK)httpd_sess_trigger_close(server,socket);
    xSemaphoreGive(sd_lock);vTaskDelete(NULL);
}
static esp_err_t dispatch(httpd_req_t *r,int op){
    if(!sd_lock)return fail(r,"503 Service Unavailable","SD_MEMORY");
    if(xSemaphoreTake(sd_lock,0)!=pdTRUE)return fail(r,"409 Conflict","SD_BUSY");
    work_t *w=calloc(1,sizeof(*w));if(!w){xSemaphoreGive(sd_lock);return fail(r,"503 Service Unavailable","SD_MEMORY");}
    esp_err_t e=httpd_req_async_handler_begin(r,&w->r);
    if(e!=ESP_OK){free(w);xSemaphoreGive(sd_lock);return e;}
    w->op=op;phase=op==4?5:1;progress_bytes=progress_total=0;
    if(xTaskCreate(worker,"sd_resource",8192,w,4,NULL)!=pdPASS){
        phase=0;fail(w->r,"503 Service Unavailable","SD_MEMORY");
        httpd_handle_t server=w->r->handle;int socket=httpd_req_to_sockfd(w->r);
        httpd_req_async_handler_complete(w->r);httpd_sess_trigger_close(server,socket);
        free(w);xSemaphoreGive(sd_lock);
    }
    return ESP_OK;
}
void flux_sd_init(void){generation=esp_random();sd_lock=xSemaphoreCreateBinary();if(sd_lock)xSemaphoreGive(sd_lock);}
bool flux_sd_busy(void){return sd_lock&&uxSemaphoreGetCount(sd_lock)==0;}
esp_err_t flux_sd_status(httpd_req_t *r){
    cJSON *j=cJSON_CreateObject();cJSON_AddBoolToObject(j,"mounted",mounted);
    cJSON_AddBoolToObject(j,"ejected",ejected);
    cJSON_AddBoolToObject(j,"busy",flux_sd_busy());cJSON_AddStringToObject(j,"error",esp_err_to_name(last_error));
    cJSON_AddStringToObject(j,"filesystem","FAT16/FAT32");cJSON_AddNumberToObject(j,"phase",phase);cJSON_AddNumberToObject(j,"bytes",progress_bytes);cJSON_AddNumberToObject(j,"total",progress_total);return json(r,j);
}
esp_err_t flux_sd_catalog(httpd_req_t *r){return dispatch(r,1);}
esp_err_t flux_sd_blob(httpd_req_t *r){return dispatch(r,2);}
esp_err_t flux_sd_remount(httpd_req_t *r){return dispatch(r,3);}
esp_err_t flux_sd_eject(httpd_req_t *r){return dispatch(r,4);}
esp_err_t flux_sd_save(httpd_req_t *r){return dispatch(r,5);}

esp_err_t flux_sd_receipt(httpd_req_t *r){return dispatch(r,6);}
