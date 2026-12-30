#include "web_ota_diag.h"
#include "cJSON.h"
#include <stdlib.h>
#include "esp_heap_caps.h"

static void add_space(cJSON *parent,const char *name,const web_ota_space_t *s){
 cJSON *v=cJSON_AddObjectToObject(parent,name);if(!v)return;
 cJSON_AddBoolToObject(v,"valid",s->valid);
#define NUMBER(key) cJSON_AddNumberToObject(v,#key,s->key)
 NUMBER(error);NUMBER(page_size);NUMBER(block_size);NUMBER(data_pages);NUMBER(allocated_pages);NUMBER(deleted_pages);NUMBER(free_pages);NUMBER(free_blocks);NUMBER(usable_free_bytes);NUMBER(logical_total);NUMBER(logical_used);NUMBER(internal_free);NUMBER(internal_largest);NUMBER(psram_free);NUMBER(psram_largest);
#undef NUMBER
}
void web_ota_add_diagnostics(cJSON *json){
 cJSON *v=cJSON_AddObjectToObject(json,"web_storage");if(!v)return;
 cJSON_AddNumberToObject(v,"schema",1);
 /* HTTP server stack stays small; never allocate from scarce internal RAM. */
 web_ota_diag_t *s=heap_caps_malloc(sizeof(*s),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
 if(!s){cJSON_AddBoolToObject(v,"available",false);return;}
 web_ota_get_diagnostics(s);
 cJSON_AddBoolToObject(v,"available",s->available);cJSON_AddBoolToObject(v,"active",s->active);cJSON_AddBoolToObject(v,"failed",s->failed);
 cJSON_AddBoolToObject(v,"reuse_attempted",s->reuse_attempted);cJSON_AddBoolToObject(v,"slot_reused",s->slot_reused);
 char slot[2]={s->slot,0};cJSON_AddStringToObject(v,"slot",slot);
#define NUMBER(key) cJSON_AddNumberToObject(v,#key,s->key)
#define STRING(key) cJSON_AddStringToObject(v,#key,s->key)
 STRING(stage);STRING(failed_stage);STRING(file);STRING(spiffs_operation);STRING(flash_operation);
 STRING(target_version);STRING(target_commit);NUMBER(started_ms);NUMBER(elapsed_ms);NUMBER(gc_elapsed_ms);NUMBER(max_gc_elapsed_ms);
 cJSON_AddStringToObject(v,"spiffs_error_name",web_ota_spiffs_error_name(s->spiffs_error));
 NUMBER(error);NUMBER(sys_errno);NUMBER(close_errno);NUMBER(close_result);NUMBER(spiffs_error);NUMBER(flash_error);NUMBER(flash_address);NUMBER(flash_length);NUMBER(erase_calls);NUMBER(erase_bytes);NUMBER(flash_write_calls);NUMBER(gc_calls);NUMBER(gc_failures);NUMBER(gc_result);NUMBER(quick_gc_calls);NUMBER(quick_gc_reclaimed);NUMBER(quick_gc_result);NUMBER(write_calls);NUMBER(files_written);NUMBER(file_size);NUMBER(file_written);NUMBER(cleanup_error);NUMBER(legacy_files_removed);NUMBER(legacy_bytes_removed);NUMBER(legacy_files_kept);NUMBER(reuse_files_checked);NUMBER(reuse_bytes_checked);NUMBER(reused_files);NUMBER(reused_bytes);NUMBER(reuse_check_ms);
#undef NUMBER
#undef STRING
 add_space(v,"before_clear",&s->before_clear);add_space(v,"after_clear",&s->after_clear);add_space(v,"before_gc",&s->before_gc);add_space(v,"after_gc",&s->after_gc);add_space(v,"failure_space",&s->failure_space);add_space(v,"final_space",&s->final_space);
 free(s);
}
