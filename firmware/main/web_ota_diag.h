#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_err.h"

/* Fixed-size diagnostic data: never includes credentials, URLs or file contents. */
typedef struct {
 bool valid;
 int error;
 uint32_t page_size, block_size, data_pages, allocated_pages, deleted_pages, free_pages;
 uint32_t free_blocks, usable_free_bytes, logical_total, logical_used;
 uint32_t internal_free, internal_largest, psram_free, psram_largest;
} web_ota_space_t;

typedef struct {
 bool available, active, failed;
 char slot, stage[24], failed_stage[24], file[64];
 char target_version[32], target_commit[41];
 uint32_t started_ms, elapsed_ms, gc_elapsed_ms, max_gc_elapsed_ms;
 int error, sys_errno, close_errno, close_result, spiffs_error, flash_error;
 char spiffs_operation[20], flash_operation[20];
 uint32_t flash_address, flash_length, erase_calls, erase_bytes, flash_write_calls;
 uint32_t gc_calls, gc_failures, quick_gc_calls, quick_gc_reclaimed, write_calls, files_written, file_size, file_written;
 uint32_t legacy_files_removed, legacy_bytes_removed, legacy_files_kept;
 bool reuse_attempted, slot_reused;
 uint32_t reuse_files_checked, reuse_bytes_checked, reused_files, reused_bytes, reuse_check_ms;
 int gc_result, quick_gc_result, cleanup_error;
 web_ota_space_t before_clear, after_clear, before_gc, after_gc, failure_space, final_space;
} web_ota_diag_t;

void web_ota_get_diagnostics(web_ota_diag_t *out);
/* Link wrappers report only while the calling task owns a web OTA operation. */
void web_ota_note_spiffs_error(const char *operation, int result);
void web_ota_note_flash_io(const char *operation, uint32_t address, uint32_t length, int result);
bool web_ota_owns_io(void);
void web_ota_note_quick_gc(int result);
void web_ota_note_fs_space(uint32_t page_size, uint32_t block_size, uint32_t data_pages,
                         uint32_t allocated, uint32_t deleted, uint32_t free_blocks);
const char *web_ota_spiffs_error_name(int result);
struct cJSON;
void web_ota_add_diagnostics(struct cJSON *json);
