/* Explicit autonomous UART -> bounded queue -> one SD writer. Never executes models. */
#include "recording.h"
#include "live_capture.h"
#include "sd_resources.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdatomic.h>
#include <inttypes.h>
#include <math.h>
#include <errno.h>
#include <time.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "cJSON.h"
#include "mbedtls/sha256.h"
#ifndef O_BINARY
#define O_BINARY 0
#endif

#ifndef FLUX_RECORD_ROOT
#define FLUX_RECORD_ROOT "/sdcard/fluxscope/recordings"
#endif
#define RECORD_QUEUE 128
#define RECORD_PRE 128
#define RECORD_CHUNKS 512
#define RECORD_FIELDS 16
#define RECORD_LINE 512
typedef enum {R_NONE,R_USER,R_TIME,R_BYTES,R_WINDOW,R_QUEUE,R_FRAME,R_UART,R_WRITE,R_INDEX,R_CHUNKS,R_SOURCE} reason_t;
static const char *reason_name(reason_t r){static const char *names[]={"","user_stop","limit_seconds","limit_bytes","trigger_window","queue_overflow","invalid_frame","uart_error","sd_write","sd_index","chunk_limit","source_ended"};return names[r];}
static const char *end_state(reason_t r){return r==R_USER?"stopped":r==R_TIME||r==R_BYTES||r==R_WINDOW||r==R_CHUNKS?"completed":r==R_FRAME?"failed":"interrupted";}
typedef struct {uint32_t seq;int64_t receive_us;char line[RECORD_LINE];} frame_t;
typedef struct {uint32_t bytes,samples,first,last;char sha256[65];} chunk_t;
typedef struct {
 char id[33],name[161],source_id[129],live_session[17],clock_domain[65];
 char fields[RECORD_FIELDS][65],header[RECORD_LINE];
 char units[RECORD_FIELDS][33],calibrations[RECORD_FIELDS][81],profile_id[129];uint32_t profile_revision;
 unsigned fields_count,pre_count,pre_at,pre_used,consecutive,matched,post_samples,post_seen,chunk_count;
 int time_field,trigger_field,trigger_direction,rx,baud;
 double trigger_limit;uint32_t max_seconds,max_bytes,chunk_bytes;
 uint32_t observed,written,committed,bytes,committed_bytes,part_bytes,part_samples,part_first,part_last,trigger_seq,trigger_first;
 int64_t started_us;time_t started_at;
 atomic_bool producer_done,source_ready;bool triggered,stop_sent,header_seen,data_seen;
 atomic_uint received;
 _Atomic(reason_t) reason;
 QueueHandle_t queue;uint8_t *queue_storage;frame_t *pre;chunk_t *chunks;
 FILE *file;mbedtls_sha256_context hash;
} recording_t;
typedef struct {bool active;char id[33],name[161],state[16];reason_t reason;uint32_t received,observed,written,committed,bytes,committed_bytes,chunks,queued,max_seconds,max_bytes;int64_t started_us;} status_t;
static status_t status;
static atomic_bool stop_requested;
static portMUX_TYPE status_lock=portMUX_INITIALIZER_UNLOCKED;
static StaticQueue_t queue_control;

static esp_err_t reply(httpd_req_t *r,cJSON *j,const char *code){char *text=cJSON_PrintUnformatted(j);cJSON_Delete(j);if(!text)return ESP_ERR_NO_MEM;httpd_resp_set_type(r,"application/json");httpd_resp_set_hdr(r,"Cache-Control","no-store");httpd_resp_set_status(r,code);esp_err_t e=httpd_resp_sendstr(r,text);free(text);return e;}
static esp_err_t error(httpd_req_t *r,const char *message,const char *code){cJSON *j=cJSON_CreateObject();cJSON_AddStringToObject(j,"error",message);return reply(r,j,code);}
static const char *text(cJSON *j,const char *key){cJSON *v=cJSON_GetObjectItemCaseSensitive(j,key);return cJSON_IsString(v)?v->valuestring:NULL;}
static bool integer(cJSON *j,const char *key,int64_t fallback,int64_t lo,int64_t hi,int64_t *value){cJSON *v=cJSON_GetObjectItemCaseSensitive(j,key);if(!v){*value=fallback;return true;}if(!cJSON_IsNumber(v)||!isfinite(v->valuedouble)||v->valuedouble<lo||v->valuedouble>hi||floor(v->valuedouble)!=v->valuedouble)return false;*value=(int64_t)v->valuedouble;return true;}
static bool valid_utf8(const char *line);
static bool valid_text(const char *s,size_t limit){if(!s||!*s||strlen(s)>limit)return false;for(const unsigned char *p=(const unsigned char*)s;*p;p++)if(*p<32)return false;return valid_utf8(s);}
static bool valid_utf8(const char *line){
 const unsigned char *s=(const unsigned char*)line;
 while(*s){unsigned n;uint32_t code;if(*s<128){s++;continue;}if(*s>=0xc2&&*s<=0xdf){n=1;code=*s&31;}else if(*s>=0xe0&&*s<=0xef){n=2;code=*s&15;}else if(*s>=0xf0&&*s<=0xf4){n=3;code=*s&7;}else return false;s++;for(unsigned i=0;i<n;i++){if((*s&0xc0)!=0x80)return false;code=(code<<6)|(*s++&63);}if((n==2&&code<0x800)||(n==3&&code<0x10000)||(code>=0xd800&&code<=0xdfff)||code>0x10ffff)return false;}
 return true;
}
static bool shallow_record_json(const char *raw,size_t length){
 unsigned depth=0;bool quoted=false,escape=false;
 for(size_t i=0;i<length;i++){unsigned char c=raw[i];if(!c)return false;if(quoted){if(escape)escape=false;else if(c=='\\')escape=true;else if(c=='"')quoted=false;continue;}if(c=='"')quoted=true;else if(c=='{'||c=='['){if(++depth>12)return false;}else if(c=='}'||c==']'){if(!depth)return false;depth--;}}
 return !depth&&!quoted&&!escape;
}
bool flux_recording_busy(void){taskENTER_CRITICAL(&status_lock);bool busy=status.active;taskEXIT_CRITICAL(&status_lock);return busy;}
static void publish(recording_t *c,const char *state){uint32_t queued=c->queue?uxQueueMessagesWaiting(c->queue):0;taskENTER_CRITICAL(&status_lock);status.active=true;strlcpy(status.id,c->id,sizeof(status.id));strlcpy(status.name,c->name,sizeof(status.name));strlcpy(status.state,state,sizeof(status.state));status.reason=c->reason;status.received=c->received;status.observed=c->observed;status.written=c->written;status.committed=c->committed;status.bytes=c->bytes;status.committed_bytes=c->committed_bytes;status.chunks=c->chunk_count;status.queued=queued;status.max_seconds=c->max_seconds;status.max_bytes=c->max_bytes;status.started_us=c->started_us;taskEXIT_CRITICAL(&status_lock);}
static void stop_for(recording_t *c,reason_t why){reason_t expected=R_NONE;atomic_compare_exchange_strong(&c->reason,&expected,why);if(why==R_WRITE||why==R_INDEX)c->reason=why;stop_requested=true;}
esp_err_t flux_recording_status(httpd_req_t *r){
 status_t s;taskENTER_CRITICAL(&status_lock);s=status;taskEXIT_CRITICAL(&status_lock);
 cJSON *j=cJSON_CreateObject();cJSON_AddStringToObject(j,"format","fluxscope.record-status.v1");cJSON_AddBoolToObject(j,"active",s.active);cJSON_AddStringToObject(j,"id",s.id);cJSON_AddStringToObject(j,"name",s.name);cJSON_AddStringToObject(j,"state",s.state[0]?s.state:"idle");cJSON_AddStringToObject(j,"reason",reason_name(s.reason));
 cJSON_AddNumberToObject(j,"received_frames",s.received);cJSON_AddNumberToObject(j,"observed_frames",s.observed);cJSON_AddNumberToObject(j,"written_samples",s.written);cJSON_AddNumberToObject(j,"committed_samples",s.committed);cJSON_AddNumberToObject(j,"bytes_written",s.bytes);cJSON_AddNumberToObject(j,"committed_bytes",s.committed_bytes);cJSON_AddNumberToObject(j,"chunks",s.chunks);cJSON_AddNumberToObject(j,"queued_frames",s.queued);cJSON_AddNumberToObject(j,"max_bytes",s.max_bytes);cJSON_AddNumberToObject(j,"max_seconds",s.max_seconds);
 if(s.active){double seconds=(esp_timer_get_time()-s.started_us)/1000000.;cJSON_AddNumberToObject(j,"elapsed_seconds",seconds);cJSON_AddNumberToObject(j,"remaining_seconds",fmax(0,s.max_seconds-seconds));}
 return reply(r,j,"200 OK");
}
static bool queue_line(uint32_t seq,const char *line,int64_t received,void *context){
 recording_t *c=context;if(stop_requested)return false;
 atomic_fetch_add(&c->received,1);
 frame_t frame={.seq=seq,.receive_us=received};strlcpy(frame.line,line,sizeof(frame.line));
 if(xQueueSend(c->queue,&frame,0)!=pdTRUE){stop_for(c,R_QUEUE);return false;}
 return true;
}
static void source_ended(const char *message,void *context){recording_t *c=context;if(message&&*message)stop_for(c,R_UART);c->producer_done=true;}
static bool hash_file(const char *path,uint32_t expected,char out[65]){
 FILE *f=fopen(path,"rb");if(!f)return false;mbedtls_sha256_context hash;mbedtls_sha256_init(&hash);bool good=mbedtls_sha256_starts(&hash,0)==0;unsigned char buf[1024],digest[32];uint32_t bytes=0;size_t n;
 while(good&&(n=fread(buf,1,sizeof(buf),f))){bytes+=n;if(bytes>expected||mbedtls_sha256_update(&hash,buf,n))good=false;}
 if(ferror(f)||bytes!=expected||mbedtls_sha256_finish(&hash,digest)){good=false;}
 mbedtls_sha256_free(&hash);if(fclose(f))good=false;
 if(good){for(unsigned i=0;i<32;i++)snprintf(out+i*2,3,"%02x",digest[i]);}
 return good;
}
static bool write_index(recording_t *c,const char *state){
 cJSON *j=cJSON_CreateObject();if(!j)return false;
 cJSON_AddStringToObject(j,"format","fluxscope.recording.v1");cJSON_AddStringToObject(j,"id",c->id);cJSON_AddStringToObject(j,"name",c->name);cJSON_AddStringToObject(j,"source_id",c->source_id);cJSON_AddStringToObject(j,"state",state);cJSON_AddStringToObject(j,"reason",reason_name(c->reason));
 cJSON_AddStringToObject(j,"receive_clock","esp32.boot.monotonic_us");cJSON_AddNumberToObject(j,"started_us",(double)c->started_us);if(c->started_at>=1577836800)cJSON_AddNumberToObject(j,"created_at",(double)c->started_at);else cJSON_AddNullToObject(j,"created_at");
 cJSON_AddNumberToObject(j,"max_seconds",c->max_seconds);cJSON_AddNumberToObject(j,"max_bytes",c->max_bytes);cJSON_AddNumberToObject(j,"received_frames",c->received);cJSON_AddNumberToObject(j,"observed_frames",c->observed);cJSON_AddNumberToObject(j,"written_samples",c->written);cJSON_AddNumberToObject(j,"committed_samples",c->committed);cJSON_AddNumberToObject(j,"committed_bytes",c->committed_bytes);cJSON_AddNumberToObject(j,"rx",c->rx);cJSON_AddNumberToObject(j,"baud",c->baud);
 cJSON *fields=cJSON_AddArrayToObject(j,"fields");for(unsigned i=0;i<c->fields_count;i++)cJSON_AddItemToArray(fields,cJSON_CreateString(c->fields[i]));
 cJSON *units=cJSON_AddObjectToObject(j,"field_units"),*calibrations=cJSON_AddObjectToObject(j,"calibration_versions");for(unsigned i=0;i<c->fields_count;i++){if(c->units[i][0])cJSON_AddStringToObject(units,c->fields[i],c->units[i]);if(c->calibrations[i][0])cJSON_AddStringToObject(calibrations,c->fields[i],c->calibrations[i]);}if(c->profile_id[0]){cJSON_AddStringToObject(j,"profile_id",c->profile_id);cJSON_AddNumberToObject(j,"profile_revision",c->profile_revision);}
 cJSON_AddBoolToObject(j,"calibration_applied",false);
 if(c->header_seen)cJSON_AddStringToObject(j,"header_line",c->header);
 if(c->clock_domain[0])cJSON_AddStringToObject(j,"clock_domain",c->clock_domain);
 cJSON *trigger=cJSON_AddObjectToObject(j,"trigger");cJSON_AddBoolToObject(trigger,"enabled",c->trigger_field>=0);cJSON_AddBoolToObject(trigger,"fired",c->triggered&&c->trigger_field>=0);
 if(c->trigger_field>=0){cJSON_AddStringToObject(trigger,"field",c->fields[c->trigger_field]);cJSON_AddStringToObject(trigger,"direction",c->trigger_direction>0?"above":"below");cJSON_AddNumberToObject(trigger,"limit",c->trigger_limit);cJSON_AddNumberToObject(trigger,"consecutive",c->consecutive);cJSON_AddNumberToObject(trigger,"pre_samples",c->pre_count);cJSON_AddNumberToObject(trigger,"post_samples",c->post_samples);if(c->triggered){cJSON_AddNumberToObject(trigger,"seq",c->trigger_seq);cJSON_AddNumberToObject(trigger,"first_matching_seq",c->trigger_first);}}
 cJSON *chunks=cJSON_AddArrayToObject(j,"chunks");for(unsigned i=0;i<c->chunk_count;i++){chunk_t *part=&c->chunks[i];cJSON *row=cJSON_CreateObject();cJSON_AddNumberToObject(row,"index",i);cJSON_AddNumberToObject(row,"bytes",part->bytes);cJSON_AddNumberToObject(row,"samples",part->samples);cJSON_AddNumberToObject(row,"first_seq",part->first);cJSON_AddNumberToObject(row,"last_seq",part->last);cJSON_AddStringToObject(row,"sha256",part->sha256);cJSON_AddItemToArray(chunks,row);}
 if(!trigger||!units||!calibrations||cJSON_GetArraySize(fields)!=(int)c->fields_count||cJSON_GetArraySize(chunks)!=(int)c->chunk_count){cJSON_Delete(j);return false;}
 char *raw=cJSON_PrintUnformatted(j);cJSON_Delete(j);if(!raw)return false;
 char path[192],temp[200],backup[200];snprintf(path,sizeof(path),FLUX_RECORD_ROOT "/record-%s.json",c->id);snprintf(temp,sizeof(temp),"%s.part",path);snprintf(backup,sizeof(backup),"%s.bak",path);
 FILE *f=fopen(temp,"wb");bool good=f&&fwrite(raw,1,strlen(raw),f)==strlen(raw);free(raw);if(f){if(fflush(f)||fsync(fileno(f)))good=false;if(fclose(f))good=false;}
 if(good){struct stat old;if(stat(path,&old)==0){if(unlink(backup)&&errno!=ENOENT)good=false;if(good&&rename(path,backup))good=false;}if(good&&rename(temp,path)){rename(backup,path);good=false;}}
 return good;
}
static bool close_chunk(recording_t *c){
 if(!c->file)return true;
 bool good=fflush(c->file)==0&&fsync(fileno(c->file))==0;if(fclose(c->file))good=false;c->file=NULL;
 unsigned char digest[32]={0};char expected[65]={0},actual[65]={0};if(mbedtls_sha256_finish(&c->hash,digest))good=false;
 for(unsigned i=0;i<32;i++)snprintf(expected+i*2,3,"%02x",digest[i]);
 char path[192],temp[200];snprintf(path,sizeof(path),FLUX_RECORD_ROOT "/record-%s-%05u.jsonl",c->id,c->chunk_count);snprintf(temp,sizeof(temp),"%s.part",path);
 if(good&&(!hash_file(temp,c->part_bytes,actual)||strcmp(expected,actual)))good=false;
 struct stat old;if(good&&(stat(path,&old)==0||rename(temp,path)))good=false;
 if(!good){stop_for(c,R_WRITE);return false;}
 chunk_t *part=&c->chunks[c->chunk_count++];part->bytes=c->part_bytes;part->samples=c->part_samples;part->first=c->part_first;part->last=c->part_last;strlcpy(part->sha256,actual,sizeof(part->sha256));c->committed_bytes+=part->bytes;c->committed+=part->samples;c->part_bytes=c->part_samples=0;
 if(!write_index(c,c->triggered?"recording":"armed")){stop_for(c,R_INDEX);return false;}
 return true;
}
/* Return 1 for numeric data, 0 for its exact initial CSV header, -1 otherwise. */
static int parse_frame(recording_t *c,const frame_t *frame,double values[RECORD_FIELDS],double *sample_time,char domain[65]){
 *sample_time=NAN;domain[0]=0;const char *line=frame->line;while(*line==' '||*line=='\t')line++;
 if(!valid_utf8(line))return -1;
 if(*line=='{'){
  if(!shallow_record_json(line,strlen(line))){return -1;}
  cJSON *j=cJSON_ParseWithOpts(line,NULL,true);if(!j)return -1;cJSON *v=cJSON_GetObjectItemCaseSensitive(j,"values");if(!v)v=j;
  bool good=cJSON_IsObject(v);for(unsigned i=0;good&&i<c->fields_count;i++){cJSON *n=cJSON_GetObjectItemCaseSensitive(v,c->fields[i]);if(!cJSON_IsNumber(n)||!isfinite(n->valuedouble))good=false;else values[i]=n->valuedouble;}
  cJSON *t=cJSON_GetObjectItemCaseSensitive(j,"sample_time");const char *clock=text(j,"clock_domain");if(cJSON_IsNumber(t)&&isfinite(t->valuedouble)&&valid_text(clock,64)){*sample_time=t->valuedouble;strlcpy(domain,clock,65);}cJSON_Delete(j);if(!good)return -1;
 }else{
  char copy[RECORD_LINE];strlcpy(copy,line,sizeof(copy));char *at=copy;bool header=true,numeric=true;
  for(unsigned i=0;i<c->fields_count;i++){
   char *end=strchr(at,',');if((i+1<c->fields_count&&!end)||(i+1==c->fields_count&&end))return -1;if(end)*end=0;
   while(*at==' '||*at=='\t'){at++;}
   size_t n=strlen(at);while(n&&(at[n-1]==' '||at[n-1]=='\t'))at[--n]=0;
   if(strcmp(at,c->fields[i])){header=false;}
   errno=0;char *tail;double value=strtod(at,&tail);if(strspn(at,"0123456789+-.eE")!=strlen(at)||errno||tail==at||*tail||!isfinite(value))numeric=false;values[i]=value;at=end?end+1:at+n;
  }
  if(header&&!c->data_seen&&!c->header_seen){strlcpy(c->header,frame->line,sizeof(c->header));c->header_seen=true;return 0;}if(!numeric)return -1;
 }
 if(c->time_field>=0&&c->clock_domain[0]){*sample_time=values[c->time_field];strlcpy(domain,c->clock_domain,65);}return 1;
}
static bool append_frame(recording_t *c,const frame_t *frame){
 double values[RECORD_FIELDS],sample_time;char domain[65];if(parse_frame(c,frame,values,&sample_time,domain)!=1){stop_for(c,R_FRAME);return false;}
 cJSON *j=cJSON_CreateObject();if(!j){stop_for(c,R_WRITE);return false;}cJSON_AddNumberToObject(j,"seq",frame->seq);cJSON_AddNumberToObject(j,"receive_us",(double)frame->receive_us);cJSON_AddStringToObject(j,"line",frame->line);if(isfinite(sample_time)){cJSON_AddNumberToObject(j,"sample_time",sample_time);cJSON_AddStringToObject(j,"clock_domain",domain);}
 char *raw=cJSON_PrintUnformatted(j);cJSON_Delete(j);if(!raw){stop_for(c,R_WRITE);return false;}size_t length=strlen(raw)+1;
 if(c->bytes+length>c->max_bytes){free(raw);stop_for(c,R_BYTES);return false;}
 if(c->file&&c->part_bytes+length>c->chunk_bytes&&!close_chunk(c)){free(raw);return false;}
 if(!c->file){
  if(c->chunk_count>=RECORD_CHUNKS){free(raw);stop_for(c,R_CHUNKS);return false;}
  char path[200];snprintf(path,sizeof(path),FLUX_RECORD_ROOT "/record-%s-%05u.jsonl.part",c->id,c->chunk_count);int fd=open(path,O_WRONLY|O_CREAT|O_EXCL|O_BINARY,0664);if(fd<0){free(raw);stop_for(c,R_WRITE);return false;}c->file=fdopen(fd,"wb");if(!c->file){close(fd);free(raw);stop_for(c,R_WRITE);return false;}
  mbedtls_sha256_free(&c->hash);mbedtls_sha256_init(&c->hash);
  if(mbedtls_sha256_starts(&c->hash,0)){fclose(c->file);c->file=NULL;free(raw);stop_for(c,R_WRITE);return false;}c->part_first=frame->seq;
 }
 size_t n=length-1;bool good=fwrite(raw,1,n,c->file)==n&&fputc('\n',c->file)!=EOF&&mbedtls_sha256_update(&c->hash,(const unsigned char*)raw,n)==0&&mbedtls_sha256_update(&c->hash,(const unsigned char*)"\n",1)==0;free(raw);
 if(!good){stop_for(c,R_WRITE);return false;}
 uint32_t previous=c->part_bytes;c->part_bytes+=length;c->bytes+=length;c->part_samples++;c->written++;c->part_last=frame->seq;flux_sd_record_progress(c->bytes);
 if(previous/16384!=c->part_bytes/16384&&(fflush(c->file)||fsync(fileno(c->file)))){stop_for(c,R_WRITE);return false;}
 return true;
}
static void process_frame(recording_t *c,const frame_t *frame){
 double values[RECORD_FIELDS],sample_time;char domain[65];int parsed=parse_frame(c,frame,values,&sample_time,domain);if(parsed==0)return;if(parsed<0){stop_for(c,R_FRAME);return;}
 c->data_seen=true;c->observed++;
 if(!c->triggered){
  bool match=c->trigger_direction>0?values[c->trigger_field]>c->trigger_limit:values[c->trigger_field]<c->trigger_limit;
  if(match){if(c->matched==0)c->trigger_first=frame->seq;c->matched++;}else c->matched=0;
  if(c->matched>=c->consecutive){
   c->triggered=true;c->trigger_seq=frame->seq;
   for(unsigned i=0;i<c->pre_used;i++){unsigned at=(c->pre_at+c->pre_count-c->pre_used+i)%c->pre_count;if(!append_frame(c,&c->pre[at]))return;}
   c->pre_used=0;append_frame(c,frame);
  }else if(c->pre_count){c->pre[c->pre_at]=*frame;c->pre_at=(c->pre_at+1)%c->pre_count;if(c->pre_used<c->pre_count)c->pre_used++;}
 }else{
  if(!append_frame(c,frame))return;
  if(c->trigger_field>=0&&++c->post_seen>=c->post_samples)stop_for(c,R_WINDOW);
 }
}
static void writer(void *context){
 recording_t *c=context;bool index=write_index(c,c->triggered?"recording":"armed");if(!index)stop_for(c,R_INDEX);
 frame_t frame;
 for(;;){
  if(!c->source_ready){vTaskDelay(pdMS_TO_TICKS(1));continue;}
  if(esp_timer_get_time()-c->started_us>=(int64_t)c->max_seconds*1000000&&c->reason==R_NONE)stop_for(c,R_TIME);
  if(stop_requested&&!c->stop_sent&&c->live_session[0]){if(c->reason==R_NONE)c->reason=R_USER;flux_live_stop_sink(c->live_session);c->stop_sent=true;}
  if(xQueueReceive(c->queue,&frame,pdMS_TO_TICKS(25))==pdTRUE){if(c->reason==R_NONE||c->reason==R_USER||c->reason==R_TIME||c->reason==R_QUEUE)process_frame(c,&frame);}
  if(c->producer_done&&uxQueueMessagesWaiting(c->queue)==0)break;
  publish(c,c->triggered?"recording":"armed");
 }
 if(c->reason==R_NONE)c->reason=stop_requested?R_USER:R_SOURCE;
 if(c->file&&c->reason!=R_WRITE)close_chunk(c);
 if(c->file){fclose(c->file);c->file=NULL;}
 if(!write_index(c,end_state(c->reason)))c->reason=R_INDEX;
 publish(c,end_state(c->reason));
 mbedtls_sha256_free(&c->hash);vQueueDelete(c->queue);free(c->queue_storage);free(c->pre);free(c->chunks);free(c);flux_sd_record_end();
 taskENTER_CRITICAL(&status_lock);status.active=false;status.queued=0;taskEXIT_CRITICAL(&status_lock);vTaskDelete(NULL);
}
esp_err_t flux_recording_control(httpd_req_t *r){
 if(r->content_len<2||r->content_len>4096)return error(r,"RECORD_CONFIG","400 Bad Request");
 char *body=malloc(r->content_len+1);if(!body)return error(r,"RECORD_MEMORY","503 Service Unavailable");size_t got=0;while(got<(size_t)r->content_len){int n=httpd_req_recv(r,body+got,r->content_len-got);if(n<=0){free(body);return ESP_FAIL;}got+=n;}body[got]=0;cJSON *j=shallow_record_json(body,got)?cJSON_ParseWithOpts(body,NULL,true):NULL;free(body);if(!j)return error(r,"RECORD_CONFIG","400 Bad Request");
 const char *action=text(j,"action");if(action&&!strcmp(action,"stop")){
  const char *id=text(j,"id");taskENTER_CRITICAL(&status_lock);bool match=status.active&&id&&!strcmp(id,status.id);if(match)stop_requested=true;taskEXIT_CRITICAL(&status_lock);cJSON_Delete(j);if(!match)return error(r,"RECORD_SESSION_CHANGED","409 Conflict");return flux_recording_status(r);
 }
 if(!action||strcmp(action,"start")){cJSON_Delete(j);return error(r,"RECORD_ACTION","400 Bad Request");}
 if(flux_recording_busy()||flux_live_busy()){cJSON_Delete(j);return error(r,"RECORD_BUSY","409 Conflict");}
 int64_t rx=-1,baud=0,seconds=0,bytes=0,chunk=0,pre=0,consecutive=0,post=0,profile_revision=0;
 cJSON *fields=cJSON_GetObjectItemCaseSensitive(j,"fields"),*trigger=cJSON_GetObjectItemCaseSensitive(j,"trigger");unsigned count=cJSON_GetArraySize(fields);
 const char *name=text(j,"name"),*source=text(j,"source_id"),*clock=text(j,"clock_domain"),*time_field=text(j,"sample_time_field");
 const char *profile_id=text(j,"profile_id");cJSON *units=cJSON_GetObjectItemCaseSensitive(j,"field_units"),*calibrations=cJSON_GetObjectItemCaseSensitive(j,"calibration_versions");
 bool good=cJSON_IsArray(fields)&&count>0&&count<=RECORD_FIELDS&&valid_text(name,160)&&valid_text(source,128)&&(!clock||valid_text(clock,64))&&integer(j,"rx",-1,4,18,&rx)&&integer(j,"baud",115200,9600,230400,&baud)&&integer(j,"max_seconds",3600,1,86400,&seconds)&&integer(j,"max_bytes",64*1024*1024,65536,512*1024*1024,&bytes)&&integer(j,"chunk_bytes",1024*1024,65536,1024*1024,&chunk)&&integer(trigger,"pre_samples",32,0,RECORD_PRE,&pre)&&integer(trigger,"consecutive",1,1,10000,&consecutive)&&integer(trigger,"post_samples",1000,1,100000,&post);
 for(unsigned i=0;good&&i<count;i++){cJSON *f=cJSON_GetArrayItem(fields,i);if(!cJSON_IsString(f)||!valid_text(f->valuestring,64)||strchr(f->valuestring,',')||strchr(f->valuestring,'\t'))good=false;for(unsigned k=0;good&&k<i;k++)if(!strcmp(f->valuestring,cJSON_GetArrayItem(fields,k)->valuestring))good=false;}
 bool enabled=cJSON_IsObject(trigger)&&!cJSON_IsFalse(cJSON_GetObjectItemCaseSensitive(trigger,"enabled"));const char *trigger_field=text(trigger,"field"),*direction=text(trigger,"direction");cJSON *limit=cJSON_GetObjectItemCaseSensitive(trigger,"limit");int trigger_at=-1,time_at=-1;
 if(good)for(unsigned i=0;i<count;i++){const char *field=cJSON_GetArrayItem(fields,i)->valuestring;if(trigger_field&&!strcmp(field,trigger_field))trigger_at=i;if(time_field&&!strcmp(field,time_field))time_at=i;}
 if(enabled&&(!direction||(strcmp(direction,"above")&&strcmp(direction,"below"))||trigger_at<0||!cJSON_IsNumber(limit)||!isfinite(limit->valuedouble)))good=false;
 if(time_field&&(time_at<0||!clock))good=false;
 if((trigger&&!cJSON_IsObject(trigger))||(units&&!cJSON_IsObject(units))||(calibrations&&!cJSON_IsObject(calibrations))||!integer(j,"profile_revision",0,1,1000000,&profile_revision)||(profile_id&&(!valid_text(profile_id,128)||profile_revision<1)))good=false;
 for(unsigned i=0;good&&i<count;i++){const char *f=cJSON_GetArrayItem(fields,i)->valuestring;const char *u=text(units,f),*v=text(calibrations,f);if((cJSON_GetObjectItemCaseSensitive(units,f)&&!valid_text(u,32))||(cJSON_GetObjectItemCaseSensitive(calibrations,f)&&!valid_text(v,80)))good=false;}
 if(!((rx>=4&&rx<=9)||(rx>=14&&rx<=18))||(baud!=9600&&baud!=19200&&baud!=38400&&baud!=57600&&baud!=115200&&baud!=230400))good=false;
 if(!good){cJSON_Delete(j);return error(r,"RECORD_CONFIG","400 Bad Request");}
 recording_t *c=calloc(1,sizeof(*c));if(!c){cJSON_Delete(j);return error(r,"RECORD_MEMORY","503 Service Unavailable");}
 atomic_init(&c->producer_done,false);atomic_init(&c->source_ready,false);atomic_init(&c->received,0);atomic_init(&c->reason,R_NONE);
 c->queue_storage=heap_caps_calloc(RECORD_QUEUE,sizeof(frame_t),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);c->pre=heap_caps_calloc(RECORD_PRE,sizeof(frame_t),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);c->chunks=heap_caps_calloc(RECORD_CHUNKS,sizeof(chunk_t),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
 if(!c->queue_storage||!c->pre||!c->chunks){free(c->queue_storage);free(c->pre);free(c->chunks);free(c);cJSON_Delete(j);return error(r,"RECORD_MEMORY","503 Service Unavailable");}
 c->queue=xQueueCreateStatic(RECORD_QUEUE,sizeof(frame_t),c->queue_storage,&queue_control);if(!c->queue){free(c->queue_storage);free(c->pre);free(c->chunks);free(c);cJSON_Delete(j);return error(r,"RECORD_MEMORY","503 Service Unavailable");}
 c->rx=rx;c->baud=baud;c->max_seconds=seconds;c->max_bytes=bytes;c->chunk_bytes=chunk;c->pre_count=pre;c->consecutive=consecutive;c->post_samples=post;c->trigger_field=enabled?trigger_at:-1;c->trigger_direction=direction&&!strcmp(direction,"below")?-1:1;c->trigger_limit=enabled?limit->valuedouble:0;c->time_field=time_at;c->triggered=!enabled;c->fields_count=count;c->started_us=esp_timer_get_time();c->started_at=time(NULL);
 strlcpy(c->name,name,sizeof(c->name));strlcpy(c->source_id,source,sizeof(c->source_id));if(clock)strlcpy(c->clock_domain,clock,sizeof(c->clock_domain));
 if(profile_id){strlcpy(c->profile_id,profile_id,sizeof(c->profile_id));c->profile_revision=profile_revision;}
 for(unsigned i=0;i<count;i++){strlcpy(c->fields[i],cJSON_GetArrayItem(fields,i)->valuestring,sizeof(c->fields[i]));const char *u=text(units,c->fields[i]),*v=text(calibrations,c->fields[i]);if(u)strlcpy(c->units[i],u,sizeof(c->units[i]));if(v)strlcpy(c->calibrations[i],v,sizeof(c->calibrations[i]));}cJSON_Delete(j);
 snprintf(c->id,sizeof(c->id),"%08" PRIx32 "%08" PRIx32 "%08" PRIx32 "%08" PRIx32,esp_random(),esp_random(),esp_random(),esp_random());
 esp_err_t e=flux_sd_record_begin(c->max_bytes);if(e!=ESP_OK){vQueueDelete(c->queue);free(c->queue_storage);free(c->pre);free(c->chunks);free(c);return error(r,"RECORD_SD_NOT_READY_OR_BUDGET","409 Conflict");}
 if(mkdir(FLUX_RECORD_ROOT,0775)&&errno!=EEXIST){flux_sd_record_end();vQueueDelete(c->queue);free(c->queue_storage);free(c->pre);free(c->chunks);free(c);return error(r,"RECORD_SD_WRITE","503 Service Unavailable");}
 mbedtls_sha256_init(&c->hash);stop_requested=false;publish(c,c->triggered?"recording":"armed");
 if(xTaskCreate(writer,"record_sd",8192,c,3,NULL)!=pdPASS){mbedtls_sha256_free(&c->hash);flux_sd_record_end();vQueueDelete(c->queue);free(c->queue_storage);free(c->pre);free(c->chunks);free(c);taskENTER_CRITICAL(&status_lock);status.active=false;strlcpy(status.state,"failed",sizeof(status.state));status.reason=R_WRITE;taskEXIT_CRITICAL(&status_lock);return error(r,"RECORD_MEMORY","503 Service Unavailable");}
 e=flux_live_start_sink(c->rx,c->baud,queue_line,source_ended,c,c->live_session);
 if(e!=ESP_OK){c->reason=R_UART;c->producer_done=true;stop_requested=true;c->source_ready=true;return error(r,"RECORD_UART_START","503 Service Unavailable");}
 c->source_ready=true;
 return flux_recording_status(r);
}
