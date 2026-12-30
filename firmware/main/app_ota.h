#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_ota_ops.h"

typedef bool (*app_ota_cancel_fn)(void);
typedef void (*app_ota_progress_fn)(size_t completed,size_t total);
typedef struct {
 bool available, active, verified;
 int error;
 uint32_t bytes, written, buffer_bytes, write_calls, prepare_ms, write_ms, max_write_ms, hash_ms;
} app_ota_diag_t;
void app_ota_get_diagnostics(app_ota_diag_t *out);
void app_ota_reset_diagnostics(void);
/* Input must already match the signed manifest. Recheck before erasing and
 * while writing. Success transfers the open handle to the caller for SDK end. */
esp_err_t app_ota_prepare_memory(const esp_partition_t *target,const uint8_t *data,size_t size,
 const uint8_t expected[32],app_ota_cancel_fn cancelled,app_ota_progress_fn progress,esp_ota_handle_t *out);
