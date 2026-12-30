#include "app_ota.h"
#include <string.h>
#include <stdlib.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "mbedtls/sha256.h"

static app_ota_diag_t diag;
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
#define NOTE(code) do{taskENTER_CRITICAL(&lock);code;taskEXIT_CRITICAL(&lock);}while(0)
void app_ota_get_diagnostics(app_ota_diag_t *out){if(out)NOTE(*out=diag);}
void app_ota_reset_diagnostics(void){NOTE(memset(&diag,0,sizeof(diag)));}
static esp_err_t hash_memory(const uint8_t *data,size_t size,uint8_t digest[32],app_ota_cancel_fn cancelled){
 mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);int rc=mbedtls_sha256_starts(&sha,0);esp_err_t err=ESP_OK;
 for(size_t pos=0;!rc&&pos<size;){
  if(cancelled&&cancelled()){err=ESP_ERR_INVALID_STATE;break;}
  size_t take=size-pos;if(take>16384)take=16384;rc=mbedtls_sha256_update(&sha,data+pos,take);pos+=take;
 }
 if(!rc&&err==ESP_OK)rc=mbedtls_sha256_finish(&sha,digest);
 mbedtls_sha256_free(&sha);return err!=ESP_OK?err:rc?ESP_FAIL:ESP_OK;
}
esp_err_t app_ota_prepare_memory(const esp_partition_t *target,const uint8_t *data,size_t size,
 const uint8_t expected[32],app_ota_cancel_fn cancelled,app_ota_progress_fn progress,esp_ota_handle_t *out){
 if(out)*out=0;
 if(!target||!data||!expected||!out||!size||size>target->size)return ESP_ERR_INVALID_ARG;
 NOTE(memset(&diag,0,sizeof(diag));diag.available=true;diag.active=true;diag.bytes=size);
 esp_err_t err;uint8_t digest[32];int64_t start=esp_timer_get_time();
 err=hash_memory(data,size,digest,cancelled);NOTE(diag.hash_ms=(esp_timer_get_time()-start)/1000);
 if(err!=ESP_OK)goto done;
 if(memcmp(digest,expected,32)){err=ESP_ERR_INVALID_CRC;goto done;}
 size_t block=16384;uint8_t *buffer=heap_caps_malloc(block,MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);
 if(!buffer){block=4096;buffer=heap_caps_malloc(block,MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT);}
 if(!buffer){err=ESP_ERR_NO_MEM;goto done;}
 NOTE(diag.buffer_bytes=block);
 esp_ota_handle_t handle=0;
 if(cancelled&&cancelled()){err=ESP_ERR_INVALID_STATE;goto free_buffer;}
 start=esp_timer_get_time();err=esp_ota_begin(target,size,&handle);NOTE(diag.prepare_ms=(esp_timer_get_time()-start)/1000);
 if(err!=ESP_OK)goto free_buffer;
 mbedtls_sha256_context sha;mbedtls_sha256_init(&sha);int rc=mbedtls_sha256_starts(&sha,0);
 if(rc)err=ESP_FAIL;
 for(size_t pos=0;err==ESP_OK&&pos<size;){
  if(cancelled&&cancelled()){err=ESP_ERR_INVALID_STATE;break;}
  size_t take=size-pos;if(take>block)take=block;
  /* Never hand PSRAM to Flash operations that disable its cache. */
  memcpy(buffer,data+pos,take);start=esp_timer_get_time();err=esp_ota_write(handle,buffer,take);
  uint32_t elapsed=(esp_timer_get_time()-start)/1000;
  NOTE(diag.write_calls++;diag.write_ms+=elapsed;if(elapsed>diag.max_write_ms)diag.max_write_ms=elapsed);
  if(err!=ESP_OK)break;
  start=esp_timer_get_time();rc=mbedtls_sha256_update(&sha,buffer,take);NOTE(diag.hash_ms+=(esp_timer_get_time()-start)/1000);
  if(rc){err=ESP_FAIL;break;}pos+=take;NOTE(diag.written=pos);if(progress)progress(pos,size);
 }
 if(err==ESP_OK){rc=mbedtls_sha256_finish(&sha,digest);if(rc||memcmp(digest,expected,32))err=ESP_ERR_INVALID_CRC;}
 mbedtls_sha256_free(&sha);
 if(err==ESP_OK&&cancelled&&cancelled())err=ESP_ERR_INVALID_STATE;
 if(err!=ESP_OK)esp_ota_abort(handle);else{*out=handle;NOTE(diag.verified=true);}
free_buffer:
 free(buffer);
done:
 NOTE(diag.error=err;diag.active=false);return err;
}
