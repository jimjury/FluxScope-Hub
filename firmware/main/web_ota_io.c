/* Observe SDK return values without altering them or changing normal I/O behavior. */
#include "web_ota_diag.h"
#include "esp_partition.h"
#include "spiffs.h"
#include "spiffs_nucleus.h"

spiffs_file __real_SPIFFS_open(spiffs *, const char *, spiffs_flags, spiffs_mode);
s32_t __real_SPIFFS_write(spiffs *, spiffs_file, void *, s32_t);
s32_t __real_SPIFFS_read(spiffs *, spiffs_file, void *, s32_t);
s32_t __real_SPIFFS_close(spiffs *, spiffs_file);
s32_t __real_SPIFFS_fflush(spiffs *, spiffs_file);
s32_t __real_SPIFFS_remove(spiffs *, const char *);
s32_t __real_SPIFFS_gc(spiffs *, u32_t);
s32_t __real_SPIFFS_info(spiffs *, u32_t *, u32_t *);
esp_err_t __real_esp_partition_write(const esp_partition_t *, size_t, const void *, size_t);
esp_err_t __real_esp_partition_erase_range(const esp_partition_t *, size_t, size_t);

spiffs_file __wrap_SPIFFS_open(spiffs *fs,const char *path,spiffs_flags flags,spiffs_mode mode){
 spiffs_file r=__real_SPIFFS_open(fs,path,flags,mode);if(r<0)web_ota_note_spiffs_error("open",r);return r;
}
s32_t __wrap_SPIFFS_write(spiffs *fs,spiffs_file fd,void *data,s32_t size){
 s32_t r=__real_SPIFFS_write(fs,fd,data,size);if(r<0)web_ota_note_spiffs_error("write",r);return r;
}
s32_t __wrap_SPIFFS_read(spiffs *fs,spiffs_file fd,void *data,s32_t size){
 s32_t r=__real_SPIFFS_read(fs,fd,data,size);if(r<0&&r!=SPIFFS_ERR_END_OF_OBJECT)web_ota_note_spiffs_error("read",r);return r;
}
s32_t __wrap_SPIFFS_close(spiffs *fs,spiffs_file fd){
 s32_t r=__real_SPIFFS_close(fs,fd);if(r<0)web_ota_note_spiffs_error("close",r);return r;
}
s32_t __wrap_SPIFFS_fflush(spiffs *fs,spiffs_file fd){
 s32_t r=__real_SPIFFS_fflush(fs,fd);if(r<0)web_ota_note_spiffs_error("flush",r);return r;
}
s32_t __wrap_SPIFFS_remove(spiffs *fs,const char *path){
 s32_t r=__real_SPIFFS_remove(fs,path);if(r<0)web_ota_note_spiffs_error("remove",r);return r;
}
s32_t __wrap_SPIFFS_gc(spiffs *fs,u32_t bytes){
 if(web_ota_owns_io()){
  /* The old image has many fully deleted blocks. Age-weighted normal GC can
   * repeatedly relocate live blocks and exhaust its run budget without making
   * space. Quick GC touches only blocks containing no live pages. Both the
   * work per call and normal fallback remain bounded. */
  uint32_t goal=bytes<65536?65536:bytes;
  for(unsigned i=0;i<32;i++){
   int64_t free_pages=(int64_t)SPIFFS_OBJ_LOOKUP_MAX_ENTRIES(fs)*(fs->block_count-2)-fs->stats_p_allocated-fs->stats_p_deleted;
   if(free_pages*(int64_t)SPIFFS_DATA_PAGE_SIZE(fs)>=(int64_t)goal&&fs->free_blocks>3)break;
   s32_t quick=SPIFFS_gc_quick(fs,0);web_ota_note_quick_gc(quick);
   if(quick==SPIFFS_ERR_NO_DELETED_BLOCKS)break;
   if(quick<0){web_ota_note_spiffs_error("gc-quick",quick);return quick;}
  }
 }
 s32_t r=__real_SPIFFS_gc(fs,bytes);if(r<0)web_ota_note_spiffs_error("gc",r);return r;
}
s32_t __wrap_SPIFFS_info(spiffs *fs,u32_t *total,u32_t *used){
 s32_t r=__real_SPIFFS_info(fs,total,used);
 if(r==0&&web_ota_owns_io())web_ota_note_fs_space(SPIFFS_CFG_LOG_PAGE_SZ(fs),SPIFFS_CFG_LOG_BLOCK_SZ(fs),SPIFFS_OBJ_LOOKUP_MAX_ENTRIES(fs)*fs->block_count,fs->stats_p_allocated,fs->stats_p_deleted,fs->free_blocks);
 return r;
}
const char *web_ota_spiffs_error_name(int r){
 switch(r){
 case SPIFFS_OK:return "SPIFFS_OK";
 case SPIFFS_ERR_FULL:return "SPIFFS_ERR_FULL";
 case SPIFFS_ERR_OUT_OF_FILE_DESCS:return "SPIFFS_ERR_OUT_OF_FILE_DESCS";
 case SPIFFS_ERR_NOT_FOUND:return "SPIFFS_ERR_NOT_FOUND";
 case SPIFFS_ERR_ERASE_FAIL:return "SPIFFS_ERR_ERASE_FAIL";
 case SPIFFS_ERR_NO_DELETED_BLOCKS:return "SPIFFS_ERR_NO_DELETED_BLOCKS";
 case SPIFFS_ERR_NOT_A_FS:return "SPIFFS_ERR_NOT_A_FS";
 case SPIFFS_ERR_INDEX_REF_INVALID:return "SPIFFS_ERR_INDEX_REF_INVALID";
 case SPIFFS_ERR_NAME_TOO_LONG:return "SPIFFS_ERR_NAME_TOO_LONG";
 default:return "SPIFFS_ERROR";
 }
}
esp_err_t __wrap_esp_partition_write(const esp_partition_t *p,size_t off,const void *data,size_t len){
 esp_err_t r=__real_esp_partition_write(p,off,data,len);
 if(p&&p->type==ESP_PARTITION_TYPE_DATA&&p->subtype==ESP_PARTITION_SUBTYPE_DATA_SPIFFS)web_ota_note_flash_io("write",off,len,r);
 return r;
}
esp_err_t __wrap_esp_partition_erase_range(const esp_partition_t *p,size_t off,size_t len){
 esp_err_t r=__real_esp_partition_erase_range(p,off,len);
 if(p&&p->type==ESP_PARTITION_TYPE_DATA&&p->subtype==ESP_PARTITION_SUBTYPE_DATA_SPIFFS)web_ota_note_flash_io("erase",off,len,r);
 return r;
}
