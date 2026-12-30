#pragma once
#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
#include "web_ota_diag.h"
esp_err_t web_ota_prepare(const char *version,const char *commit,const char *archive,size_t size);
typedef void (*web_ota_progress_fn)(size_t completed,size_t total);
esp_err_t web_ota_prepare_memory(const char *version,const char *commit,const void *archive,size_t size,web_ota_progress_fn progress);
esp_err_t web_ota_boot(void);
bool web_ota_path(const char *uri,char *out,size_t cap);
bool web_ota_ready(void);
