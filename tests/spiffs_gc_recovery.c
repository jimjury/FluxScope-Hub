/* Real pinned SPIFFS on a RAM NOR emulator. No device access or image output. */
#include "spiffs.h"
#include "spiffs_nucleus.h"
#include "web_ota_diag.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>

static unsigned char *image;
static const size_t capacity=0x900000;
static unsigned erases,quick_reclaimed;
static bool owned=true,erase_fault,write_fault;
static int low_error,flash_error;
bool web_ota_owns_io(void){return owned;}
void web_ota_note_spiffs_error(const char *op,int result){if(owned&&!low_error)low_error=result;}
void web_ota_note_flash_io(const char *op,uint32_t a,uint32_t n,int result){if(owned&&result&&!flash_error)flash_error=result;}
void web_ota_note_quick_gc(int result){if(!result)quick_reclaimed++;}
void web_ota_note_fs_space(uint32_t p,uint32_t b,uint32_t d,uint32_t a,uint32_t x,uint32_t f){}
/* Use the production adapter unchanged; GNU real-symbol aliases for this TU. */
#define __real_SPIFFS_open SPIFFS_open
#define __real_SPIFFS_write SPIFFS_write
#define __real_SPIFFS_read SPIFFS_read
#define __real_SPIFFS_close SPIFFS_close
#define __real_SPIFFS_fflush SPIFFS_fflush
#define __real_SPIFFS_remove SPIFFS_remove
#define __real_SPIFFS_gc SPIFFS_gc
#define __real_SPIFFS_info SPIFFS_info
#define __real_esp_partition_write host_partition_write
#define __real_esp_partition_erase_range host_partition_erase
#include "esp_partition.h"
esp_err_t host_partition_write(const esp_partition_t *p,size_t a,const void *data,size_t n){
 if(write_fault)return -20002;
 if(a+n>capacity)return -20002;const unsigned char *s=data;for(size_t i=0;i<n;i++)image[a+i]&=s[i];return 0;
}
esp_err_t host_partition_erase(const esp_partition_t *p,size_t a,size_t n){
 if(erase_fault)return -20004;
 if(a+n>capacity||a%4096||n%4096)return -20005;memset(image+a,255,n);erases++;return 0;
}
#include "web_ota_io.c"
static esp_partition_t partition={.type=ESP_PARTITION_TYPE_DATA,.subtype=ESP_PARTITION_SUBTYPE_DATA_SPIFFS};
static s32_t rd(u32_t a,u32_t n,u8_t *out){if((size_t)a+n>capacity)return -20001;memcpy(out,image+a,n);return 0;}
static s32_t wr(u32_t a,u32_t n,u8_t *data){return __wrap_esp_partition_write(&partition,a,data,n);}
static s32_t er(u32_t a,u32_t n){return __wrap_esp_partition_erase_range(&partition,a,n);}
static spiffs fs;
static u8_t work[512],fds[8*sizeof(spiffs_fd)],cache[8*(256+sizeof(spiffs_cache_page))+sizeof(spiffs_cache)];
static spiffs_config config={.phys_size=0x900000,.phys_addr=0,.phys_erase_block=4096,.log_block_size=4096,.log_page_size=256,.hal_read_f=rd,.hal_write_f=wr,.hal_erase_f=er};
static void mount_fs(void){memset(&fs,0,sizeof(fs));int r=SPIFFS_mount(&fs,&config,work,fds,sizeof(fds),cache,sizeof(cache),NULL);assert(r==0);}
typedef struct {char name[64];size_t size;unsigned char *bytes;} saved_file;
static saved_file saved[4096];static unsigned saved_count;
static void snapshot(void){
 spiffs_DIR dir;struct spiffs_dirent entry;spiffs_DIR *d=SPIFFS_opendir(&fs,"/",&dir);assert(d);
 while(SPIFFS_readdir(d,&entry)){assert(saved_count<4096);saved_file *s=&saved[saved_count++];memcpy(s->name,entry.name,64);s->size=entry.size;s->bytes=malloc(s->size?s->size:1);assert(s->bytes);
  spiffs_file f=SPIFFS_open(&fs,s->name,SPIFFS_RDONLY,0);assert(f>=0);s32_t n=SPIFFS_read(&fs,f,s->bytes,s->size);assert(n==(s32_t)s->size);int c=SPIFFS_close(&fs,f);assert(c==0);
 }SPIFFS_closedir(d);
}
static void unchanged(void){
 for(unsigned i=0;i<saved_count;i++){saved_file *s=&saved[i];spiffs_stat st;int r=SPIFFS_stat(&fs,s->name,&st);assert(!r&&st.size==s->size);
  spiffs_file f=SPIFFS_open(&fs,s->name,SPIFFS_RDONLY,0);assert(f>=0);unsigned char buf[4096];size_t pos=0;
  while(pos<s->size){size_t take=s->size-pos;if(take>sizeof(buf))take=sizeof(buf);s32_t n=SPIFFS_read(&fs,f,buf,take);assert(n==(s32_t)take&&!memcmp(buf,s->bytes+pos,take));pos+=take;}
  r=SPIFFS_close(&fs,f);assert(r==0);
 }
}
static void generated_fixture(void){
 memset(image,255,capacity);memset(&fs,0,sizeof(fs));SPIFFS_mount(&fs,&config,work,fds,sizeof(fds),cache,sizeof(cache),NULL);int r=SPIFFS_format(&fs);assert(r==0);mount_fs();
 unsigned count=0;u8_t buf[4096];memset(buf,0x5a,sizeof(buf));
 for(;count<2000;count++){
  int64_t free_pages=(int64_t)15*fs.block_count-fs.stats_p_allocated-fs.stats_p_deleted;
  if(free_pages<100)break;
  char name[64];snprintf(name,sizeof(name),"/b/generated-%04u.bin",count);
  spiffs_file f=SPIFFS_open(&fs,name,SPIFFS_CREAT|SPIFFS_TRUNC|SPIFFS_RDWR,0);assert(f>=0);
  for(unsigned j=0;j<2;j++){r=SPIFFS_write(&fs,f,buf,sizeof(buf));assert(r==sizeof(buf));}r=SPIFFS_close(&fs,f);assert(!r);
 }
 assert(count>100&&count<2000);
 for(unsigned i=0;i<count*2/3;i++){char name[64];snprintf(name,sizeof(name),"/b/generated-%04u.bin",i);r=SPIFFS_remove(&fs,name);assert(!r);}
 /* Represent a valid age skew after repeated updates: deleted blocks were
  * erased more recently than live blocks. Only the generated fixture changes. */
 for(unsigned b=0;b<fs.block_count;b++){
  bool live=false;for(unsigned i=0;i<15;i++){spiffs_obj_id id;memcpy(&id,image+b*4096+i*sizeof(id),sizeof(id));if(id!=SPIFFS_OBJ_ID_FREE&&id!=SPIFFS_OBJ_ID_DELETED)live=true;}
  spiffs_obj_id age=live?0:32;memcpy(image+SPIFFS_ERASE_COUNT_PADDR(&fs,b),&age,sizeof(age));
 }SPIFFS_unmount(&fs);mount_fs();
}
int main(int argc,char **argv){
 image=malloc(capacity);assert(image);
 if(argc>2){FILE *f=fopen(argv[2],"rb");assert(f);fseek(f,0,SEEK_END);long n=ftell(f);assert(n==0x1000000||n==0x900000);fseek(f,n==0x1000000?0x620000:0,SEEK_SET);size_t got=fread(image,1,capacity,f);assert(got==capacity);fclose(f);mount_fs();}
 else generated_fixture();
 printf("before free_blocks=%u allocated=%u deleted=%u\n",fs.free_blocks,fs.stats_p_allocated,fs.stats_p_deleted);
 snapshot();erases=0;low_error=0;flash_error=0;quick_reclaimed=0;
 bool baseline=!strcmp(argv[1],"baseline"),fault=!strcmp(argv[1],"erase-fault"),write_bad=!strcmp(argv[1],"write-fault"),foreign=!strcmp(argv[1],"foreign");
 if(foreign)owned=false;
 if(fault)erase_fault=true;
 if(write_bad)write_fault=true;
 int result=baseline?SPIFFS_gc(&fs,32768):__wrap_SPIFFS_gc(&fs,32768);
 if(baseline||foreign){assert(result==SPIFFS_ERR_FULL);assert(!quick_reclaimed);unchanged();printf("PASS baseline FULL; %u existing files unchanged\n",saved_count);}
 else if(fault){printf("fault result=%d flash=%d low=%d quick=%u\n",result,flash_error,low_error,quick_reclaimed);fflush(stdout);assert(result<0&&flash_error==-20004&&low_error==result);assert(quick_reclaimed==0);erase_fault=false;unchanged();puts("PASS exact erase error and bounded failure; existing files unchanged");}
 else if(write_bad){assert(result==-20002&&flash_error==-20002&&low_error==result);assert(quick_reclaimed==0);write_fault=false;unchanged();puts("PASS exact metadata-write error and bounded failure; existing files unchanged");}
 else{
  assert(result==0&&quick_reclaimed>0);
  unsigned char buf[4096];for(unsigned i=0;i<sizeof(buf);i++)buf[i]=(u8_t)(i*17+31);
  for(unsigned file=0;file<3;file++){
  char name[64];snprintf(name,sizeof(name),"/a/space-probe-%u.bin",file);spiffs_file out=SPIFFS_open(&fs,name,SPIFFS_CREAT|SPIFFS_TRUNC|SPIFFS_RDWR,0);assert(out>=0);
  for(unsigned i=0;i<256;i++){if(i%4==0){result=__wrap_SPIFFS_gc(&fs,32768);assert(result==0);}result=__wrap_SPIFFS_write(&fs,out,buf,sizeof(buf));assert(result==sizeof(buf));}
  result=__wrap_SPIFFS_fflush(&fs,out);assert(result==0);result=__wrap_SPIFFS_close(&fs,out);assert(result==0);
  out=SPIFFS_open(&fs,name,SPIFFS_RDONLY,0);assert(out>=0);unsigned char read_buf[4096];
  for(unsigned i=0;i<256;i++){result=__wrap_SPIFFS_read(&fs,out,read_buf,sizeof(read_buf));assert(result==sizeof(read_buf)&&!memcmp(buf,read_buf,sizeof(buf)));}
  result=SPIFFS_close(&fs,out);assert(!result);
  }unchanged();printf("PASS production GC adapter: 3145728 bytes in 3 files read back; %u existing files unchanged; quick=%u erases=%u\n",saved_count,quick_reclaimed,erases);
 }
 SPIFFS_unmount(&fs);for(unsigned i=0;i<saved_count;i++)free(saved[i].bytes);free(image);return 0;
}
