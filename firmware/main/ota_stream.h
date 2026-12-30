#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_http_client.h"

/* The existing event handler owns bounded payload storage. This helper owns
 * synchronous request progress; event-handler return values do not stop IDF. */
typedef struct {
    void *context;
    bool (*cancelled)(void *context);
    esp_err_t (*error)(void *context);
    size_t (*received)(void *context);
    size_t expected;
    int64_t deadline_us;
} ota_stream_policy_t;

esp_err_t ota_stream_receive(esp_http_client_handle_t client,
                             const ota_stream_policy_t *policy);
