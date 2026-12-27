#pragma once
#include <stdbool.h>
#include <stdint.h>
/* Pure policies: a caller owns timing, storage, and a single request budget. */
static inline unsigned flux_retry_delay_ms(unsigned failure){return failure<=1?2000:5000;}
static inline bool flux_retry_http_status(int status){return status==408||status==429||status==500||status==502||status==503||status==504;}
/* Only bounded delta-seconds are accepted; malformed/date values use backoff. */
static inline unsigned flux_retry_after_ms(const char *value){if(!value||!*value)return 0;unsigned seconds=0;for(const char *p=value;*p;p++){if(*p<'0'||*p>'9')return 0;if(seconds<60)seconds=seconds*10+(unsigned)(*p-'0');if(seconds>60)seconds=60;}return seconds*1000;}
typedef struct{unsigned failures;int64_t next_ms,started_ms;bool credentials_required;} flux_wifi_recovery_t;
static inline void flux_wifi_reset(flux_wifi_recovery_t *s){*s=(flux_wifi_recovery_t){0};}
static inline void flux_wifi_failed(flux_wifi_recovery_t *s,int64_t now,bool authentication){
 if(s->failures<32){s->failures++;}
 s->credentials_required=authentication;
 unsigned shift=s->failures>5?5:s->failures-1;
 s->next_ms=now+(int64_t)(2000u<<shift);
}
static inline bool flux_wifi_due(const flux_wifi_recovery_t *s,int64_t now,bool wanted,bool online,bool connecting){return wanted&&!online&&!connecting&&!s->credentials_required&&now>=s->next_ms;}
typedef struct{bool cancelled,committing;} flux_ota_gate_t;
/* The caller serializes these two transitions with one lock. */
static inline bool flux_ota_cancel(flux_ota_gate_t *s){if(s->committing)return false;s->cancelled=true;return true;}
static inline bool flux_ota_commit(flux_ota_gate_t *s){if(s->cancelled)return false;s->committing=true;return true;}
