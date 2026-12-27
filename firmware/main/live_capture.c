/* Read-only 3.3V UART source, explicitly started by an authorized device page. */
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <inttypes.h>
#include <errno.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "driver/uart.h"
#include "cJSON.h"
#include "live_capture.h"
#define LIVE_LINES 128
#define LIVE_LINE 512
typedef struct{uint32_t seq;int64_t receive_us;char text[LIVE_LINE];} live_line_t;
static live_line_t *ring;
static volatile bool active,stopping;
static uint32_t next_seq,first_seq;
static char session[17],failure[80];
static int64_t last_read;
static flux_live_sink_t sink_callback;
static flux_live_end_t end_callback;
static void *sink_context;
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static esp_err_t reply(httpd_req_t *r,cJSON *j,const char *status){char *raw=cJSON_PrintUnformatted(j);cJSON_Delete(j);if(!raw)return ESP_ERR_NO_MEM;httpd_resp_set_type(r,"application/json");httpd_resp_set_hdr(r,"Cache-Control","no-store");httpd_resp_set_status(r,status);esp_err_t e=httpd_resp_sendstr(r,raw);free(raw);return e;}
static esp_err_t error(httpd_req_t *r,const char *text,const char *status){cJSON *j=cJSON_CreateObject();cJSON_AddStringToObject(j,"error",text);return reply(r,j,status);}
bool flux_live_busy(void){return active;}
static void capture_fail(const char *message){taskENTER_CRITICAL(&lock);strlcpy(failure,message,sizeof(failure));stopping=true;taskEXIT_CRITICAL(&lock);}
static void read_uart(void *arg){
 char line[LIVE_LINE];size_t used=0;uint8_t bytes[128];
 while(!stopping){
  taskENTER_CRITICAL(&lock);int64_t recent=last_read;taskEXIT_CRITICAL(&lock);
  if(!sink_callback&&esp_timer_get_time()-recent>30000000){capture_fail("采集客户端已断开，请重新开始");break;}
  int n=uart_read_bytes(UART_NUM_1,bytes,sizeof(bytes),pdMS_TO_TICKS(50));
  for(int i=0;i<n;i++){
   if(bytes[i]=='\r')continue;
   if(bytes[i]=='\n'){
    if(next_seq==UINT32_MAX){capture_fail("采样序号达到上限，请开始新段");break;}
     if(used){line[used]=0;uint32_t seq;taskENTER_CRITICAL(&lock);seq=next_seq;live_line_t *item=&ring[next_seq%LIVE_LINES];item->seq=next_seq;item->receive_us=esp_timer_get_time();memcpy(item->text,line,used+1);next_seq++;first_seq=next_seq>LIVE_LINES?next_seq-LIVE_LINES:0;taskEXIT_CRITICAL(&lock);if(sink_callback&&!sink_callback(seq,line,esp_timer_get_time(),sink_context)){stopping=true;break;}used=0;}
   }else if(bytes[i]<32&&bytes[i]!='\t'){capture_fail("串口包含非文本数据");break;}
   else if(used+1>=sizeof(line)){capture_fail("采样行超过511字节");break;}
   else line[used++]=(char)bytes[i];
  }
  if(next_seq==UINT32_MAX){capture_fail("采样序号达到上限，请开始新段");break;}
 }
  uart_driver_delete(UART_NUM_1);
  if(end_callback)end_callback(failure,sink_context);
  sink_callback=NULL;end_callback=NULL;sink_context=NULL;active=false;vTaskDelete(NULL);
}
esp_err_t flux_live_start_sink(int pin,int rate,flux_live_sink_t sink,flux_live_end_t ended,void *context,char session_out[17]){
 if(active)return ESP_ERR_INVALID_STATE;
 bool safe=(pin>=4&&pin<=9)||(pin>=14&&pin<=18);
 if(!safe||(rate!=9600&&rate!=19200&&rate!=38400&&rate!=57600&&rate!=115200&&rate!=230400))return ESP_ERR_INVALID_ARG;
 if(!ring)ring=heap_caps_calloc(LIVE_LINES,sizeof(*ring),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
 if(!ring)return ESP_ERR_NO_MEM;
 uart_config_t cfg={.baud_rate=rate,.data_bits=UART_DATA_8_BITS,.parity=UART_PARITY_DISABLE,.stop_bits=UART_STOP_BITS_1,.flow_ctrl=UART_HW_FLOWCTRL_DISABLE,.source_clk=UART_SCLK_DEFAULT};
 esp_err_t e=uart_param_config(UART_NUM_1,&cfg);if(e==ESP_OK)e=uart_set_pin(UART_NUM_1,UART_PIN_NO_CHANGE,pin,UART_PIN_NO_CHANGE,UART_PIN_NO_CHANGE);if(e==ESP_OK)e=uart_driver_install(UART_NUM_1,2048,0,0,NULL,0);
 if(e!=ESP_OK)return e;
 next_seq=first_seq=0;failure[0]=0;stopping=false;last_read=esp_timer_get_time();snprintf(session,sizeof(session),"%08" PRIx32 "%08" PRIx32,esp_random(),esp_random());
 sink_callback=sink;end_callback=ended;sink_context=context;if(session_out)memcpy(session_out,session,17);active=true;
 if(xTaskCreate(read_uart,"live_uart",4096,NULL,3,NULL)!=pdPASS){uart_driver_delete(UART_NUM_1);active=false;sink_callback=NULL;end_callback=NULL;sink_context=NULL;return ESP_ERR_NO_MEM;}
 return ESP_OK;
}
bool flux_live_stop_sink(const char *session_id){
 if(!active||!sink_callback||!session_id||strcmp(session_id,session))return false;
 stopping=true;return true;
}
esp_err_t flux_live_control(httpd_req_t *r){
 if(r->content_len<2||r->content_len>256)return error(r,"采集配置无效","400 Bad Request");
 char body[257];size_t count=0;while(count<(size_t)r->content_len){int n=httpd_req_recv(r,body+count,r->content_len-count);if(n<=0)return ESP_FAIL;count+=n;}body[count]=0;
 cJSON *j=cJSON_Parse(body);if(!j)return error(r,"采集配置无效","400 Bad Request");
 const cJSON *a=cJSON_GetObjectItemCaseSensitive(j,"action"),*sid=cJSON_GetObjectItemCaseSensitive(j,"session_id");
 if(cJSON_IsString(a)&&!strcmp(a->valuestring,"stop")){
  bool match=cJSON_IsString(sid)&&!strcmp(sid->valuestring,session);cJSON_Delete(j);if(!match)return error(r,"采集会话已变化","409 Conflict");stopping=true;return reply(r,cJSON_CreateObject(),"200 OK");
 }
 if(!cJSON_IsString(a)||strcmp(a->valuestring,"start")){cJSON_Delete(j);return error(r,"请选择开始或停止采集","400 Bad Request");}
 if(active){cJSON_Delete(j);return error(r,"设备正在采集","409 Conflict");}
 cJSON *rx=cJSON_GetObjectItemCaseSensitive(j,"rx"),*baud=cJSON_GetObjectItemCaseSensitive(j,"baud");
 int pin=cJSON_IsNumber(rx)?rx->valueint:-1,rate=cJSON_IsNumber(baud)?baud->valueint:0;
 bool safe=(pin>=4&&pin<=9)||(pin>=14&&pin<=18);
 if(!cJSON_IsNumber(rx)||!cJSON_IsNumber(baud)||!safe||rx->valuedouble!=(double)pin||baud->valuedouble!=(double)rate||(rate!=9600&&rate!=19200&&rate!=38400&&rate!=57600&&rate!=115200&&rate!=230400)){cJSON_Delete(j);return error(r,"请选择未占用的RX GPIO4–9或14–18及支持的波特率","400 Bad Request");}
 cJSON_Delete(j);
  esp_err_t e=flux_live_start_sink(pin,rate,NULL,NULL,NULL,NULL);
 if(e!=ESP_OK)return error(r,"无法打开UART，请检查引脚与占用","503 Service Unavailable");
 cJSON *result=cJSON_CreateObject();cJSON_AddStringToObject(result,"session_id",session);cJSON_AddNumberToObject(result,"first_seq",0);return reply(r,result,"200 OK");
}
esp_err_t flux_live_samples(httpd_req_t *r){
 char query[128],sid[24],after_text[16];
 if(httpd_req_get_url_query_str(r,query,sizeof(query))!=ESP_OK||httpd_query_key_value(query,"session",sid,sizeof(sid))!=ESP_OK||httpd_query_key_value(query,"after",after_text,sizeof(after_text))!=ESP_OK||strspn(after_text,"0123456789")!=strlen(after_text)||!after_text[0])return error(r,"采集游标无效","400 Bad Request");
 if(strcmp(sid,session))return error(r,"采集会话已变化","409 Conflict");
 errno=0;char *end;unsigned long value=strtoul(after_text,&end,10);if(errno||*end||value>UINT32_MAX)return error(r,"采集游标无效","400 Bad Request");uint32_t after=(uint32_t)value;
 taskENTER_CRITICAL(&lock);uint32_t first=first_seq,last=next_seq;taskEXIT_CRITICAL(&lock);
 if(after<first||after>last)return error(r,"采样缓冲发生缺口，请结束并开始新段","409 Conflict");
 taskENTER_CRITICAL(&lock);last_read=esp_timer_get_time();taskEXIT_CRITICAL(&lock);cJSON *j=cJSON_CreateObject(),*rows=cJSON_AddArrayToObject(j,"lines");
 for(unsigned n=0;after<last&&n<24;n++,after++){
  live_line_t copy;taskENTER_CRITICAL(&lock);copy=ring[after%LIVE_LINES];taskEXIT_CRITICAL(&lock);
  if(copy.seq!=after){cJSON_Delete(j);return error(r,"采样缓冲已覆盖，请开始新段","409 Conflict");}
  cJSON *row=cJSON_CreateObject();cJSON_AddNumberToObject(row,"seq",after);cJSON_AddNumberToObject(row,"receive_time",copy.receive_us/1000000.);cJSON_AddStringToObject(row,"receive_clock","esp32.boot.monotonic");cJSON_AddStringToObject(row,"line",copy.text);cJSON_AddItemToArray(rows,row);
 }
 cJSON_AddNumberToObject(j,"next",after);cJSON_AddStringToObject(j,"session_id",session);cJSON_AddBoolToObject(j,"active",active);char message[sizeof(failure)];taskENTER_CRITICAL(&lock);memcpy(message,failure,sizeof(message));taskEXIT_CRITICAL(&lock);cJSON_AddStringToObject(j,"error",message);return reply(r,j,"200 OK");
}
