#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Fixed-size, address-free history. Callers provide the lock; no allocations,
 * network operations, URLs, headers or credentials belong in these records. */
#define OTA_HTTP_HISTORY 16
typedef enum {OTA_FROM_MIRROR,OTA_FROM_RELEASE} ota_source_t;
typedef enum {OTA_FILE_OTHER,OTA_FILE_INDEX,OTA_FILE_MANIFEST,OTA_FILE_SIGNATURE,OTA_FILE_WEB,OTA_FILE_APP} ota_file_t;
typedef enum {OTA_HOST_MIRROR,OTA_HOST_GITHUB,OTA_HOST_RAW,OTA_HOST_CDN,OTA_HOST_OTHER} ota_host_t;
typedef enum {OTA_CAUSE_OK,OTA_CAUSE_DNS,OTA_CAUSE_TIMEOUT,OTA_CAUSE_TLS,OTA_CAUSE_CONNECT,OTA_CAUSE_HTTP,OTA_CAUSE_PAYLOAD,OTA_CAUSE_INCOMPLETE,OTA_CAUSE_MEMORY,OTA_CAUSE_VERIFY,OTA_CAUSE_STORAGE,OTA_CAUSE_OTHER} ota_cause_t;
typedef struct {
 uint32_t sequence,operation,elapsed_ms,internal_free,internal_largest;
 int result,http_status,socket_errno,tls_error,tls_code,tls_flags,post_error;
 int64_t content_length,started_ms;
 size_t received,expected;
 ota_source_t source;ota_file_t file;ota_host_t destination;ota_cause_t cause;
 unsigned attempt,redirects;bool reused,install,response_seen;
} ota_http_record_t;
typedef struct {
 ota_http_record_t records[OTA_HTTP_HISTORY];
 unsigned count,next;uint32_t sequence,operation;bool install;
} ota_http_history_t;

static inline void ota_history_begin(ota_http_history_t *history,bool install){
 if(++history->operation==0)history->operation=1;
 history->install=install;
}
static inline uint32_t ota_history_append(ota_http_history_t *history,ota_http_record_t record){
 if(++history->sequence==0)history->sequence=1;
 record.sequence=history->sequence;record.operation=history->operation;record.install=history->install;
 history->records[history->next]=record;history->next=(history->next+1)%OTA_HTTP_HISTORY;
 if(history->count<OTA_HTTP_HISTORY)history->count++;
 return record.sequence;
}
static inline const ota_http_record_t *ota_history_at(const ota_http_history_t *history,unsigned index){
 if(index>=history->count)return NULL;
 return &history->records[(history->next+OTA_HTTP_HISTORY-history->count+index)%OTA_HTTP_HISTORY];
}
static inline const char *ota_source_name(ota_source_t value){return value==OTA_FROM_RELEASE?"release":"mirror";}
static inline const char *ota_file_name(ota_file_t value){
 switch(value){case OTA_FILE_INDEX:return "index";case OTA_FILE_MANIFEST:return "manifest";case OTA_FILE_SIGNATURE:return "signature";case OTA_FILE_WEB:return "web";case OTA_FILE_APP:return "app";default:return "other";}
}
static inline const char *ota_host_name(ota_host_t value){
 switch(value){case OTA_HOST_MIRROR:return "mirror";case OTA_HOST_GITHUB:return "github";case OTA_HOST_RAW:return "github-raw";case OTA_HOST_CDN:return "github-cdn";default:return "other";}
}
static inline const char *ota_cause_name(ota_cause_t value){
 switch(value){case OTA_CAUSE_OK:return "ok";case OTA_CAUSE_DNS:return "dns";case OTA_CAUSE_TIMEOUT:return "timeout";case OTA_CAUSE_TLS:return "tls";case OTA_CAUSE_CONNECT:return "connect";case OTA_CAUSE_HTTP:return "http";case OTA_CAUSE_PAYLOAD:return "payload";case OTA_CAUSE_INCOMPLETE:return "incomplete";case OTA_CAUSE_MEMORY:return "memory";case OTA_CAUSE_VERIFY:return "verify";case OTA_CAUSE_STORAGE:return "storage";default:return "other";}
}
