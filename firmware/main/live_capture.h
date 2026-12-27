#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "esp_http_server.h"
bool flux_live_busy(void);
esp_err_t flux_live_control(httpd_req_t *r);
esp_err_t flux_live_samples(httpd_req_t *r);
/* Optional service-owned read-only sink; no model execution or UART TX. */
typedef bool (*flux_live_sink_t)(uint32_t seq,const char *line,int64_t receive_us,void *context);
typedef void (*flux_live_end_t)(const char *error,void *context);
esp_err_t flux_live_start_sink(int rx,int baud,flux_live_sink_t sink,flux_live_end_t ended,void *context,char session_out[17]);
bool flux_live_stop_sink(const char *session_id);
