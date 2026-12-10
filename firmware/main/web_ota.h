#pragma once
#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
esp_err_t web_ota_prepare(const char *version,const char *commit,const char *archive,size_t size);
esp_err_t web_ota_boot(void);
bool web_ota_path(const char *uri,char *out,size_t cap);
bool web_ota_ready(void);
