/* FluxScope Hub — USB-only resource gateway, ESP32-S3 N16R8.
 * USB esp_netif pattern based on Espressif tusb_ncm and MQM-M/esp32s3-usb-ncm-router
 * (USB router portion SPDX-License-Identifier: Unlicense OR CC0-1.0).
 * Timed, explicit AP authentication NAPT only; no arbitrary HTTP proxy or model execution. SD resources are external.
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include <ctype.h>
#include <sys/stat.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_err.h"
#include "esp_system.h"
#include "esp_heap_caps.h"
#include <time.h>
#include "esp_log.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_netif_net_stack.h"
#include "esp_mac.h"
#include "esp_wifi.h"
#include "esp_timer.h"
#include "esp_sntp.h"
#include "esp_spiffs.h"
#include "esp_http_server.h"
#include "esp_http_client.h"
#include "esp_crt_bundle.h"
#include "mbedtls/x509_crt.h"
#include "lwip/sockets.h"
#include "lwip/inet.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "cJSON.h"
#include "tinyusb.h"
#include "tinyusb_default_config.h"
#include "tinyusb_net.h"
#include "tusb.h"
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
#include "freertos/semphr.h"
#include "device/usbd_pvt.h"
#endif
#include "led_strip.h"
#include "ota.h"
#include "web_ota.h"
#include "mobile_access.h"
#include "device_access.h"
#include "sd_resources.h"
#include "live_capture.h"
#include "recording.h"
#include "wifi_view.h"
#include "campus_access.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"

static const char *TAG="fluxscope_hub";
static esp_netif_t *usb_netif,*sta_netif;
static esp_netif_driver_base_t usb_driver;
static led_strip_handle_t strip;
static nvs_handle_t settings;
static volatile bool wifi_online, wifi_wanted, connecting, transferring, fault;
static volatile int brightness=25;
static char cloud_url[192],cloud_token[192],cloud_ca[3072];
static char device_id[13];
#define MAX_SERVER_PROFILES 8
typedef struct { char name[32]; char url[192]; char token[192]; char ca[3072]; } server_profile_t;
static server_profile_t server_profiles[MAX_SERVER_PROFILES];
static uint8_t usb_subnet=10;
static int server_count=0, active_server=-1;
static bool sntp_started;
static volatile bool restarting;
static volatile int cloud_http_status, cloud_connect_error, cloud_transfer_error;
static volatile unsigned cloud_elapsed_ms, rndis_busy_drops;
static volatile int64_t cloud_started;
static volatile int wifi_disconnect_reason;
#include "recovery_policy.h"
static flux_wifi_recovery_t wifi_recovery;
static portMUX_TYPE wifi_recovery_lock=portMUX_INITIALIZER_UNLOCKED;
static volatile uint32_t wifi_generation;
static volatile bool wifi_disconnect_pending;
static void wifi_disconnect_begin(void){wifi_disconnect_pending=true;if(esp_wifi_disconnect()!=ESP_OK)wifi_disconnect_pending=false;}
static void wifi_recovery_reset(void){taskENTER_CRITICAL(&wifi_recovery_lock);flux_wifi_reset(&wifi_recovery);wifi_generation++;taskEXIT_CRITICAL(&wifi_recovery_lock);}
static void wifi_recovery_failure(int reason){taskENTER_CRITICAL(&wifi_recovery_lock);flux_wifi_failed(&wifi_recovery,esp_timer_get_time()/1000,reason==WIFI_REASON_AUTH_FAIL);wifi_generation++;taskEXIT_CRITICAL(&wifi_recovery_lock);}

static volatile int64_t seen[3];
static volatile int states[3]; /* 0 idle, 1 running, 2 paused, 3 done, 4 fail */
static volatile int led_code;
static const char *led_names[]={"启动","待机","配网","已联网","网页在线","推理中","已暂停","资源传输","任务完成","异常"};
static const char *led_colors[]={"#ffffff","#e3bf26","#e3bf26","#397ff3","#29b96a","#29b96a","#9c56df","#21bacc","#29b96a","#e44949"};
static const uint8_t rgb[][3]={{255,255,255},{255,190,0},{255,190,0},{25,95,255},{0,220,70},{0,220,70},{145,25,255},{0,190,240},{0,220,70},{255,0,0}};
static int64_t now_us(void){return esp_timer_get_time();}

/* esp_tinyusb 2.0.1 ships a network wrapper and default descriptors only
 * for NCM. RNDIS uses TinyUSB's native ECM/RNDIS class with application
 * callbacks and explicit descriptors instead. Keep at most eight queued
 * packets; all USB operations execute on the TinyUSB task. */
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
uint8_t tud_network_mac_address[6];
static QueueHandle_t rndis_queue;
static TaskHandle_t rndis_pump;
static volatile unsigned rndis_retry_count;
typedef struct { uint16_t len; uint8_t data[]; } rndis_packet_t;
static char rndis_serial[13];
static const tusb_desc_device_t rndis_device = {
    .bLength = sizeof(tusb_desc_device_t), .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200, .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON, .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
#if CONFIG_TINYUSB_DESC_USE_ESPRESSIF_VID
    .idVendor = TINYUSB_ESPRESSIF_VID,
#else
    .idVendor = CONFIG_TINYUSB_DESC_CUSTOM_VID,
#endif
    .idProduct = 0x4018, /* development profile, distinct from NCM */
    .bcdDevice = 0x0100, .iManufacturer = 1, .iProduct = 2, .iSerialNumber = 3,
    .bNumConfigurations = 1
};
static const uint8_t rndis_configuration[] = {
    TUD_CONFIG_DESCRIPTOR(1, 2, 0, TUD_CONFIG_DESC_LEN + TUD_RNDIS_DESC_LEN, 0, 100),
    TUD_RNDIS_DESCRIPTOR(0, 4, 0x81, 8, 0x02, 0x82, 64)
};
static const char *rndis_strings[] = {
    (const char[]){0x09, 0x04}, "FluxScope", "FluxScope USB RNDIS", rndis_serial, "RNDIS network"
};
static void rndis_deferred_tx(void *arg) {
    rndis_packet_t *p = arg;
    uint32_t result=2;
    if (tud_mounted() && tud_network_can_xmit(p->len)) {
        tud_network_xmit(p,p->len);result=1;
    }
    xTaskNotify(rndis_pump,result,eSetValueWithOverwrite);
}
static void rndis_tx_pump(void *arg) {
    rndis_packet_t *p=NULL;
    for(;;){
        if(xQueueReceive(rndis_queue,&p,portMAX_DELAY)!=pdTRUE)continue;
        bool sent=false;
        for(int retry=0;retry<100;retry++){
            uint32_t result=0;
            if(!tud_mounted())break;
            usbd_defer_func(rndis_deferred_tx,p,false);
            /* The callback owns no packet after it notifies this task. */
            xTaskNotifyWait(0,UINT32_MAX,&result,portMAX_DELAY);
            if(result==1){sent=true;break;}
            rndis_retry_count++;
            vTaskDelay(pdMS_TO_TICKS(5)>0?pdMS_TO_TICKS(5):1);
        }
        if(!sent)rndis_busy_drops++;
        free(p);
    }
}
uint16_t tud_network_xmit_cb(uint8_t *dst, void *ref, uint16_t arg) {
    const rndis_packet_t *p = ref;
    (void)arg;
    memcpy(dst, p->data, p->len);
    return p->len;
}
void tud_network_init_cb(void) {}
static esp_err_t rndis_tx(const void *buffer, size_t len) {
    if (!tud_mounted() || !rndis_queue) { return ESP_ERR_INVALID_STATE; }
    if (len > CFG_TUD_NET_MTU || len == 0) { return ESP_ERR_INVALID_SIZE; }
    rndis_packet_t *p = malloc(sizeof(*p) + len);
    if (!p) { return ESP_ERR_NO_MEM; }
    p->len = (uint16_t)len;memcpy(p->data,buffer,len);
    if(xQueueSend(rndis_queue,&p,pdMS_TO_TICKS(20))!=pdTRUE){free(p);rndis_busy_drops++;return ESP_ERR_NO_MEM;}
    return ESP_OK;
}
#endif

static esp_err_t usb_tx(void *h,void *buffer,size_t len){
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
    return rndis_tx(buffer, len);
#else
    if(len>UINT16_MAX)return ESP_ERR_INVALID_SIZE;
    void *copy=malloc(len);if(!copy)return ESP_ERR_NO_MEM;memcpy(copy,buffer,len);
    esp_err_t e=tinyusb_net_send_sync(copy,(uint16_t)len,copy,pdMS_TO_TICKS(100));
    if (e != ESP_OK) {
        free(copy);
    }
    return e;
#endif
}
static void usb_free_rx(void *h,void *buffer){free(buffer);}
static void usb_free_tx(void *buffer,void *ctx){free(buffer);}
static esp_err_t usb_rx(void *buffer,uint16_t len,void *ctx){
    if(!usb_netif)return ESP_ERR_INVALID_STATE;
    void *copy=malloc(len);if(!copy)return ESP_ERR_NO_MEM;memcpy(copy,buffer,len);
    return esp_netif_receive(usb_netif,copy,len,NULL);
}
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
bool tud_network_recv_cb(const uint8_t *src, uint16_t size) {
    /* usb_rx copies the frame before returning; release TinyUSB's RX buffer. */
    usb_rx((void *)src, size, NULL);
    tud_network_recv_renew();
    return true;
}
#endif
static void init_usb(void){
    uint8_t mac[6];ESP_ERROR_CHECK(esp_read_mac(mac,ESP_MAC_WIFI_STA));
    uint8_t host_mac[6];memcpy(host_mac,mac,6);host_mac[0]|=0x02;host_mac[5]^=0x02;
    tinyusb_config_t tc=TINYUSB_DEFAULT_CONFIG();
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
    memcpy(tud_network_mac_address, host_mac, 6);
    snprintf(rndis_serial, sizeof(rndis_serial), "%02X%02X%02X%02X%02X%02X",
             mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    rndis_queue=xQueueCreate(12,sizeof(rndis_packet_t *));
    if(!rndis_queue||xTaskCreate(rndis_tx_pump,"rndis_tx",3072,NULL,5,&rndis_pump)!=pdPASS)abort();
    tc.descriptor.device = &rndis_device;
    tc.descriptor.full_speed_config = rndis_configuration;
    tc.descriptor.string = rndis_strings;
    tc.descriptor.string_count = sizeof(rndis_strings)/sizeof(rndis_strings[0]);
    ESP_ERROR_CHECK(tinyusb_driver_install(&tc));
#else
    ESP_ERROR_CHECK(tinyusb_driver_install(&tc));
    tinyusb_net_config_t nc={.on_recv_callback=usb_rx,.free_tx_buffer=usb_free_tx};
    memcpy(nc.mac_addr,host_mac,6);
    ESP_ERROR_CHECK(tinyusb_net_init(&nc));
#endif
    esp_netif_ip_info_t ip={0};IP4_ADDR(&ip.ip,192,168,usb_subnet,1);IP4_ADDR(&ip.gw,192,168,usb_subnet,1);IP4_ADDR(&ip.netmask,255,255,255,0);
    esp_netif_inherent_config_t base={.flags=ESP_NETIF_DHCP_SERVER|ESP_NETIF_FLAG_AUTOUP,.ip_info=&ip,.if_key="FLUX_USB",.if_desc="FluxScope USB",.route_prio=1};
    esp_netif_driver_ifconfig_t driver={.handle=&usb_driver,.transmit=usb_tx,.driver_free_rx_buffer=usb_free_rx};
    esp_netif_config_t cfg={.base=&base,.driver=&driver,.stack=ESP_NETIF_NETSTACK_DEFAULT_ETH};
    usb_netif=esp_netif_new(&cfg);if(!usb_netif)abort();usb_driver.netif=usb_netif;
    uint8_t local_mac[6];memcpy(local_mac,host_mac,6);local_mac[5]^=1;ESP_ERROR_CHECK(esp_netif_set_mac(usb_netif,local_mac));
    /* Do not advertise a default router/DNS to the host; existing internet stays untouched. */
    esp_netif_dhcps_stop(usb_netif);uint8_t off=0;
    ESP_ERROR_CHECK(esp_netif_dhcps_option(usb_netif,ESP_NETIF_OP_SET,ESP_NETIF_ROUTER_SOLICITATION_ADDRESS,&off,sizeof(off)));
    ESP_ERROR_CHECK(esp_netif_dhcps_option(usb_netif,ESP_NETIF_OP_SET,ESP_NETIF_DOMAIN_NAME_SERVER,&off,sizeof(off)));
    ESP_ERROR_CHECK(esp_netif_dhcps_start(usb_netif));esp_netif_action_start(usb_netif,NULL,0,NULL);
    ESP_LOGI(TAG,"USB address: 192.168.10.1");
}
static void wifi_event(void *arg,esp_event_base_t base,int32_t id,void *data){
    if(base==IP_EVENT&&id==IP_EVENT_STA_GOT_IP){
        if(!wifi_wanted||wifi_disconnect_pending)return;
        wifi_online=true;connecting=false;wifi_disconnect_reason=0;wifi_recovery_reset();fault=false;campus_network_changed();esp_netif_set_default_netif(sta_netif);
        if(!sntp_started){esp_sntp_setoperatingmode(SNTP_OPMODE_POLL);esp_sntp_setservername(0,"pool.ntp.org");
#if CONFIG_LWIP_SNTP_MAX_SERVERS > 1
        esp_sntp_setservername(1,"time.cloudflare.com");
#endif
#if CONFIG_LWIP_SNTP_MAX_SERVERS > 2
        esp_sntp_setservername(2,"ntp.aliyun.com");
#endif
        esp_sntp_init();sntp_started=true;}
    }else if(base==WIFI_EVENT&&id==WIFI_EVENT_STA_DISCONNECTED){bool expected=wifi_disconnect_pending;wifi_disconnect_pending=false;wifi_online=false;connecting=false;campus_network_changed();if(data)wifi_disconnect_reason=((wifi_event_sta_disconnected_t*)data)->reason;if(wifi_wanted&&!expected)wifi_recovery_failure(wifi_disconnect_reason);}
}
static void init_wifi(void){
    sta_netif=esp_netif_create_default_wifi_sta();if(!sta_netif)abort();wifi_init_config_t cfg=WIFI_INIT_CONFIG_DEFAULT();ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,wifi_event,NULL));ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,wifi_event,NULL));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_FLASH));ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));ESP_ERROR_CHECK(esp_wifi_start());
    wifi_config_t old={0};if(esp_wifi_get_config(WIFI_IF_STA,&old)==ESP_OK&&old.sta.ssid[0])wifi_wanted=true;
}
static void network_tick(void *arg){for(;;){
 int64_t now=esp_timer_get_time()/1000;bool due;
 taskENTER_CRITICAL(&wifi_recovery_lock);due=flux_wifi_due(&wifi_recovery,now,wifi_wanted,wifi_online,connecting||wifi_disconnect_pending);if(due)wifi_recovery.started_ms=now;int64_t started=wifi_recovery.started_ms;taskEXIT_CRITICAL(&wifi_recovery_lock);
 if(due){connecting=true;if(esp_wifi_connect()!=ESP_OK){connecting=false;wifi_recovery_failure(0);}}
 else if(wifi_wanted&&connecting&&started&&now-started>30000){connecting=false;wifi_disconnect_begin();wifi_recovery_failure(0);}
 device_access_enforce();vTaskDelay(pdMS_TO_TICKS(500));}}

static void led_tick(void *arg){
    unsigned phase=0;for(;;){int code=tud_mounted()?1:0;if(connecting)code=2;else if(wifi_online)code=3;int64_t now=now_us();
        bool active=false,run=false,pause=false,done=false,failed=false;
        for(int i=0;i<3;i++)if(seen[i]>0&&now-seen[i]<15000000){active=true;run|=states[i]==1;pause|=states[i]==2;done|=states[i]==3&&now-seen[i]<2500000;failed|=states[i]==4;}
        if (active) { code = 4; }
        if (done) { code = 8; }
        if (pause) { code = 6; }
        if (run) { code = 5; }
        if (transferring || flux_sd_busy()) { code = 7; }
        if (fault || failed) { code = 9; }
        led_code = code;
        int level=brightness;if((code==0||code==2||code==9)&&phase%20>=10)level=0;if((code==7||code==8)&&phase%6>=3)level=0;
        if(code==5){unsigned t=phase%40;level=level*(t<20?t+2:42-t)/22;}
        if(strip){led_strip_set_pixel(strip,0,rgb[code][0]*level/100,rgb[code][1]*level/100,rgb[code][2]*level/100);led_strip_refresh(strip);}phase++;vTaskDelay(pdMS_TO_TICKS(100));
    }
}
static esp_err_t error(httpd_req_t *r,const char *status,const char *message){httpd_resp_set_status(r,status);httpd_resp_set_type(r,"text/plain; charset=utf-8");return httpd_resp_sendstr(r,message);}
static bool usb_allowed(httpd_req_t *r){
    char host[80]={0};if(httpd_req_get_hdr_value_str(r,"Host",host,sizeof(host))!=ESP_OK)return false;
    char ip[24],hostport[32],origin0[40],origin80[40];snprintf(ip,sizeof(ip),"192.168.%u.1",usb_subnet);snprintf(hostport,sizeof(hostport),"%s:80",ip);snprintf(origin0,sizeof(origin0),"http://%s",ip);snprintf(origin80,sizeof(origin80),"http://%s",hostport);
    if(strcmp(host,ip)&&strcmp(host,hostport))return false;
    struct sockaddr_storage addr={0};socklen_t len=sizeof(addr);if(getsockname(httpd_req_to_sockfd(r),(struct sockaddr*)&addr,&len)!=0)return false;
    if(addr.ss_family==AF_INET){if(((struct sockaddr_in*)&addr)->sin_addr.s_addr!=inet_addr(ip))return false;}
#if LWIP_IPV6
    else if(addr.ss_family==AF_INET6){struct in6_addr *v=&((struct sockaddr_in6*)&addr)->sin6_addr;const uint8_t *b=(const uint8_t*)v;const uint8_t target[16]={0,0,0,0,0,0,0,0,0,0,255,255,192,168,usb_subnet,1};if(memcmp(b,target,16))return false;}
#endif
    else return false;
    char origin[100];if(httpd_req_get_hdr_value_str(r,"Origin",origin,sizeof(origin))==ESP_OK&&strcmp(origin,origin0)&&strcmp(origin,origin80))return false;
    return true;
}
static bool allowed(httpd_req_t *r){return usb_allowed(r)||mobile_authorized(r);}
#define REQUIRE_USB(r) do{if(!allowed(r))return error(r,"403 Forbidden","DEVICE_AUTH_REQUIRED: open /mobile.html");}while(0)
static esp_err_t json_send(httpd_req_t *r,cJSON *j){char *s=cJSON_PrintUnformatted(j);cJSON_Delete(j);if(!s)return error(r,"500 Internal Server Error","Out of memory");httpd_resp_set_type(r,"application/json; charset=utf-8");httpd_resp_set_hdr(r,"Cache-Control","no-store");esp_err_t ret=httpd_resp_sendstr(r,s);free(s);return ret;}
static cJSON *read_body(httpd_req_t *r){
 if(r->content_len>8192||r->content_len<1)return NULL;
 char *b=malloc(r->content_len+1);if(!b)return NULL;size_t pos=0;
 while(pos<r->content_len){int n=httpd_req_recv(r,b+pos,r->content_len-pos);if(n<=0){free(b);return NULL;}pos+=n;}
 b[pos]=0;cJSON *j=cJSON_Parse(b);free(b);return j;
}
static const char *jstr(cJSON *j,const char *key){cJSON *x=cJSON_GetObjectItemCaseSensitive(j,key);return cJSON_IsString(x)?x->valuestring:NULL;}
static esp_err_t ok(httpd_req_t *r){cJSON *j=cJSON_CreateObject();cJSON_AddBoolToObject(j,"ok",true);return json_send(r,j);}
static esp_err_t status_handler(httpd_req_t *r){REQUIRE_USB(r);cJSON *j=cJSON_CreateObject();cJSON_AddNumberToObject(j,"uptime_s",now_us()/1000000);cJSON_AddBoolToObject(j,"wifi",wifi_online);wifi_ap_record_t current={0};wifi_config_t saved={0};char ssid[33]={0};if(wifi_online&&esp_wifi_sta_get_ap_info(&current)==ESP_OK){memcpy(ssid,current.ssid,32);cJSON_AddNumberToObject(j,"wifi_rssi",current.rssi);}else if(esp_wifi_get_config(WIFI_IF_STA,&saved)==ESP_OK)memcpy(ssid,saved.sta.ssid,32);cJSON_AddStringToObject(j,"wifi_ssid",ssid);cJSON_AddNumberToObject(j,"network_generation",wifi_generation);taskENTER_CRITICAL(&wifi_recovery_lock);flux_wifi_recovery_t recovery=wifi_recovery;taskEXIT_CRITICAL(&wifi_recovery_lock);cJSON_AddNumberToObject(j,"wifi_retries",recovery.failures);cJSON_AddBoolToObject(j,"wifi_credentials_required",recovery.credentials_required);cJSON_AddBoolToObject(j,"wifi_connecting",connecting);cJSON_AddBoolToObject(j,"cloud",cloud_url[0]&&cloud_token[0]);cJSON_AddStringToObject(j,"cloud_url",cloud_url);cJSON_AddBoolToObject(j,"private_ca",cloud_ca[0]!=0);cJSON_AddNumberToObject(j,"brightness",brightness);cJSON_AddBoolToObject(j,"busy",transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy());cJSON_AddStringToObject(j,"protocol","hub-5-huawei");cJSON_AddStringToObject(j,"device_id",device_id);char usb_ip[24];snprintf(usb_ip,sizeof(usb_ip),"192.168.%u.1",usb_subnet);cJSON_AddStringToObject(j,"usb_ip",usb_ip);cJSON_AddNumberToObject(j,"server_count",server_count);cJSON_AddNumberToObject(j,"active_server",active_server);if(active_server>=0&&active_server<server_count)cJSON_AddStringToObject(j,"active_server_name",server_profiles[active_server].name);
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
cJSON_AddStringToObject(j,"usb_profile","rndis");
#else
cJSON_AddStringToObject(j,"usb_profile","ncm");
#endif
cJSON_AddStringToObject(j,"build_sha",HUB_BUILD_SHA);cJSON_AddStringToObject(j,"version",HUB_VERSION);cJSON_AddStringToObject(j,"led",led_names[led_code]);cJSON_AddStringToObject(j,"color",led_colors[led_code]);return json_send(r,j);}
static esp_err_t scan_handler(httpd_req_t *r){
 REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY: wait for transfer or firmware update");
 if(connecting)return error(r,"409 Conflict","Wi-Fi connecting; try after it finishes");
 wifi_scan_config_t cfg={0};esp_err_t e=esp_wifi_scan_start(&cfg,true);if(e!=ESP_OK)return error(r,"503 Service Unavailable","Wi-Fi scan failed");
 uint16_t total=0;esp_wifi_scan_get_ap_num(&total);uint16_t n=total>64?64:total;
 if(!n){esp_wifi_clear_ap_list();cJSON *empty=cJSON_CreateObject();cJSON_AddArrayToObject(empty,"networks");return json_send(r,empty);}
 wifi_ap_record_t *aps=calloc(n,sizeof(*aps));hub_wifi_row_t *rows=calloc(n,sizeof(*rows));
 if(!aps||!rows){free(aps);free(rows);esp_wifi_clear_ap_list();return error(r,"500 Internal Server Error","No memory");}
 e=esp_wifi_scan_get_ap_records(&n,aps);if(e!=ESP_OK){free(aps);free(rows);esp_wifi_clear_ap_list();return error(r,"503 Service Unavailable","Scan results unavailable");}
 size_t used=0;for(int i=0;i<n;i++)used=hub_wifi_add(rows,used,n,aps[i].ssid,aps[i].rssi,aps[i].authmode);
 for(size_t i=0;i<used;i++)for(size_t k=i+1;k<used;k++)if(rows[k].rssi>rows[i].rssi){hub_wifi_row_t tmp=rows[i];rows[i]=rows[k];rows[k]=tmp;}
 cJSON *j=cJSON_CreateObject(),*arr=cJSON_AddArrayToObject(j,"networks");
 cJSON_AddBoolToObject(j,"truncated",total>n);
 for(size_t i=0;i<used;i++){cJSON *a=cJSON_CreateObject();cJSON_AddStringToObject(a,"ssid",rows[i].ssid);cJSON_AddNumberToObject(a,"rssi",rows[i].rssi);cJSON_AddNumberToObject(a,"authmode",rows[i].authmode);cJSON_AddBoolToObject(a,"open",rows[i].authmode==WIFI_AUTH_OPEN);cJSON_AddBoolToObject(a,"enterprise",(rows[i].authmode==WIFI_AUTH_WPA2_ENTERPRISE||rows[i].authmode==WIFI_AUTH_WPA3_ENT_192||rows[i].authmode==WIFI_AUTH_WPA3_ENTERPRISE||rows[i].authmode==WIFI_AUTH_WPA2_WPA3_ENTERPRISE||rows[i].authmode==WIFI_AUTH_WPA_ENTERPRISE));cJSON_AddNumberToObject(a,"access_points",rows[i].count);cJSON_AddItemToArray(arr,a);}
 free(aps);free(rows);return json_send(r,j);
}
static esp_err_t wifi_connect_handler(httpd_req_t *r){REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY: wait for transfer or firmware update");cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Invalid JSON");const char *s=jstr(j,"ssid"),*p=jstr(j,"password");if(!s||!p||!strlen(s)||strlen(s)>32||strlen(p)>63||(strlen(p)>0&&strlen(p)<8)){cJSON_Delete(j);return error(r,"400 Bad Request","Invalid Wi-Fi credentials");}wifi_config_t cfg={0};memcpy(cfg.sta.ssid,s,strlen(s));memcpy(cfg.sta.password,p,strlen(p));cJSON_Delete(j);if(wifi_disconnect_pending)return error(r,"409 Conflict","Wi-Fi disconnecting; retry shortly");wifi_wanted=false;wifi_disconnect_begin();connecting=false;wifi_online=false;esp_err_t e=esp_wifi_set_config(WIFI_IF_STA,&cfg);if(e!=ESP_OK)return error(r,"400 Bad Request","Cannot save Wi-Fi");wifi_recovery_reset();wifi_wanted=true;return ok(r);}
static esp_err_t wifi_disconnect_handler(httpd_req_t *r){REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY: wait for transfer or firmware update");wifi_wanted=false;wifi_recovery_reset();connecting=false;wifi_online=false;if(!wifi_disconnect_pending)wifi_disconnect_begin();wifi_config_t blank={0};esp_wifi_set_config(WIFI_IF_STA,&blank);return ok(r);}
static bool valid_url(const char *u){if(!u||strncmp(u,"https://",8)||strlen(u)>=sizeof(cloud_url)||!u[8])return false;for(const char *p=u+8;*p;p++)if(!isalnum((unsigned char)*p)&&*p!='.'&&*p!='-'&&*p!=':'&&!(*p=='/'&&!p[1]))return false;return true;}
static bool valid_ca(const char *ca){
 if(!ca||strlen(ca)>=sizeof(cloud_ca)||strstr(ca,"PRIVATE KEY"))return false;
 if(!ca[0])return true;
 mbedtls_x509_crt crt;mbedtls_x509_crt_init(&crt);
 int rc=mbedtls_x509_crt_parse(&crt,(const unsigned char*)ca,strlen(ca)+1);
 mbedtls_x509_crt_free(&crt);return rc==0;
}
static void load_legacy_cloud_profile(void){
    size_t size=0;esp_err_t err=nvs_get_str(settings,"cloud_profile",NULL,&size);
    if(err==ESP_ERR_NVS_NOT_FOUND)return;
    bool loaded=false;char *raw=NULL;
    if(err==ESP_OK&&size>0&&size<=8193){
        raw=malloc(size);
        if(raw&&nvs_get_str(settings,"cloud_profile",raw,&size)==ESP_OK){
            cJSON *j=cJSON_Parse(raw);
            if(j){
                const char *url=jstr(j,"url"),*token=jstr(j,"token"),*ca=jstr(j,"ca_pem");
                if(!ca)ca="";
                if(valid_url(url)&&token&&strlen(token)<sizeof(cloud_token)&&(!token[0]||strlen(token)>=24)&&!strpbrk(token,"\r\n")&&valid_ca(ca)){
                    strlcpy(cloud_url,url,sizeof(cloud_url));strlcpy(cloud_token,token,sizeof(cloud_token));strlcpy(cloud_ca,ca,sizeof(cloud_ca));loaded=true;
                }
                cJSON_Delete(j);
            }
        }
    }
    free(raw);
    if(!loaded){cloud_url[0]=0;cloud_token[0]=0;cloud_ca[0]=0;}
}
static bool persist_server_profiles(void){
    if(nvs_set_u8(settings,"svcount",(uint8_t)server_count)!=ESP_OK||nvs_set_u8(settings,"svactive",(uint8_t)(active_server<0?0:active_server))!=ESP_OK)return false;
    for(int i=0;i<MAX_SERVER_PROFILES;i++){
        char key[12];
        snprintf(key,sizeof(key),"sv%cname",'0'+i);if(i<server_count){if(nvs_set_str(settings,key,server_profiles[i].name)!=ESP_OK)return false;}else nvs_erase_key(settings,key);
        snprintf(key,sizeof(key),"sv%curl",'0'+i);if(i<server_count){if(nvs_set_str(settings,key,server_profiles[i].url)!=ESP_OK)return false;}else nvs_erase_key(settings,key);
        snprintf(key,sizeof(key),"sv%ctoken",'0'+i);if(i<server_count){if(nvs_set_str(settings,key,server_profiles[i].token)!=ESP_OK)return false;}else nvs_erase_key(settings,key);
        snprintf(key,sizeof(key),"sv%cca",'0'+i);if(i<server_count){if(nvs_set_str(settings,key,server_profiles[i].ca)!=ESP_OK)return false;}else nvs_erase_key(settings,key);
    }
    nvs_erase_key(settings,"cloud_profile");
    return nvs_commit(settings)==ESP_OK;
}
static void load_server_profiles(void){
    uint8_t count=0,active=0;nvs_get_u8(settings,"svcount",&count);nvs_get_u8(settings,"svactive",&active);
    if(count>MAX_SERVER_PROFILES){count=0;}
    server_count=count;
    for(int i=0;i<server_count;i++){
        char key[12];size_t n;
        snprintf(key,sizeof(key),"sv%cname",'0'+i);n=sizeof(server_profiles[i].name);if(nvs_get_str(settings,key,server_profiles[i].name,&n)!=ESP_OK)server_profiles[i].name[0]=0;
        snprintf(key,sizeof(key),"sv%curl",'0'+i);n=sizeof(server_profiles[i].url);if(nvs_get_str(settings,key,server_profiles[i].url,&n)!=ESP_OK)server_profiles[i].url[0]=0;
        snprintf(key,sizeof(key),"sv%ctoken",'0'+i);n=sizeof(server_profiles[i].token);if(nvs_get_str(settings,key,server_profiles[i].token,&n)!=ESP_OK)server_profiles[i].token[0]=0;
        snprintf(key,sizeof(key),"sv%cca",'0'+i);n=sizeof(server_profiles[i].ca);if(nvs_get_str(settings,key,server_profiles[i].ca,&n)!=ESP_OK)server_profiles[i].ca[0]=0;
        if(!valid_ca(server_profiles[i].ca))server_profiles[i].url[0]=0;
    }
    if(server_count==0&&cloud_url[0]){
        server_count=1;active_server=0;strlcpy(server_profiles[0].name,"默认服务器",sizeof(server_profiles[0].name));strlcpy(server_profiles[0].url,cloud_url,sizeof(server_profiles[0].url));strlcpy(server_profiles[0].token,cloud_token,sizeof(server_profiles[0].token));strlcpy(server_profiles[0].ca,cloud_ca,sizeof(server_profiles[0].ca));persist_server_profiles();
    }else if(server_count>0){
        active_server=active<server_count?active:0;strlcpy(cloud_url,server_profiles[active_server].url,sizeof(cloud_url));strlcpy(cloud_token,server_profiles[active_server].token,sizeof(cloud_token));strlcpy(cloud_ca,server_profiles[active_server].ca,sizeof(cloud_ca));
    }else active_server=-1;
}
static bool activate_server(int id){
    if(id<0||id>=server_count){return false;}
    active_server=id;
    strlcpy(cloud_url,server_profiles[id].url,sizeof(cloud_url));strlcpy(cloud_token,server_profiles[id].token,sizeof(cloud_token));strlcpy(cloud_ca,server_profiles[id].ca,sizeof(cloud_ca));
    return nvs_set_str(settings,"cloud_url",cloud_url)==ESP_OK&&nvs_set_str(settings,"cloud_token",cloud_token)==ESP_OK&&persist_server_profiles();
}
static esp_err_t cloud_handler(httpd_req_t *r){REQUIRE_USB(r);if(transferring||restarting||flux_sd_busy()||flux_live_busy()||flux_ota_busy())return error(r,"409 Conflict","Cloud transfer or firmware update in progress");cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Invalid JSON");const char *url=jstr(j,"url"),*token=jstr(j,"token"),*ca=jstr(j,"ca_pem");if(!valid_url(url)||!token||(strlen(token)>0&&strlen(token)<24)||strlen(token)>=sizeof(cloud_token)||strpbrk(token,"\r\n")||(ca&&!valid_ca(ca))){cJSON_Delete(j);return error(r,"400 Bad Request","Use HTTPS root URL; read token is optional for compute-only");}size_t url_len=strlen(url);if(url_len&&url[url_len-1]=='/')url_len--;bool same_address=strlen(cloud_url)==url_len&&!strncmp(cloud_url,url,url_len);bool preserve_token=!token[0]&&same_address;if(ca)strlcpy(cloud_ca,ca,sizeof(cloud_ca));else if(!same_address)cloud_ca[0]=0;strlcpy(cloud_url,url,sizeof(cloud_url));if(cloud_url[strlen(cloud_url)-1]=='/')cloud_url[strlen(cloud_url)-1]=0;if(!preserve_token)strlcpy(cloud_token,token,sizeof(cloud_token));cJSON_Delete(j);if(server_count==0){server_count=1;active_server=0;strlcpy(server_profiles[0].name,"默认服务器",sizeof(server_profiles[0].name));}if(active_server<0||active_server>=server_count)active_server=0;strlcpy(server_profiles[active_server].url,cloud_url,sizeof(server_profiles[active_server].url));strlcpy(server_profiles[active_server].token,cloud_token,sizeof(server_profiles[active_server].token));strlcpy(server_profiles[active_server].ca,cloud_ca,sizeof(server_profiles[active_server].ca));if(!server_profiles[active_server].name[0])strlcpy(server_profiles[active_server].name,"默认服务器",sizeof(server_profiles[active_server].name));if(nvs_set_str(settings,"cloud_url",cloud_url)!=ESP_OK||nvs_set_str(settings,"cloud_token",cloud_token)!=ESP_OK||!persist_server_profiles())return error(r,"500 Internal Server Error","NVS write failed");fault=false;return ok(r);}
static esp_err_t servers_handler(httpd_req_t *r){
    REQUIRE_USB(r);
    if(r->method==HTTP_GET){
        cJSON *j=cJSON_CreateObject();if(!j)return error(r,"500 Internal Server Error","No memory");cJSON *items=cJSON_AddArrayToObject(j,"items");if(!items){cJSON_Delete(j);return error(r,"500 Internal Server Error","No memory");}
        cJSON_AddNumberToObject(j,"active",active_server);cJSON_AddNumberToObject(j,"count",server_count);cJSON_AddNumberToObject(j,"max",MAX_SERVER_PROFILES);
        for(int i=0;i<server_count;i++){cJSON *x=cJSON_CreateObject();cJSON_AddNumberToObject(x,"id",i);cJSON_AddStringToObject(x,"name",server_profiles[i].name);cJSON_AddStringToObject(x,"url",server_profiles[i].url);cJSON_AddBoolToObject(x,"private_ca",server_profiles[i].ca[0]!=0);cJSON_AddBoolToObject(x,"has_token",server_profiles[i].token[0]!=0);cJSON_AddBoolToObject(x,"active",i==active_server);cJSON_AddItemToArray(items,x);}
        return json_send(r,j);
    }
    if(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy())return error(r,"409 Conflict","Wait until transfer or update finishes");
    cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Invalid JSON");
    const char *action=jstr(j,"action");cJSON *idj=cJSON_GetObjectItemCaseSensitive(j,"id");int id=cJSON_IsNumber(idj)?idj->valueint:-1;bool ok_result=false;
    if(action&&!strcmp(action,"save")){
        const char *name=jstr(j,"name"),*url=jstr(j,"url"),*token=jstr(j,"token"),*ca=jstr(j,"ca_pem");
        if(ca&&!valid_ca(ca)){cJSON_Delete(j);return error(r,"400 Bad Request","Invalid server CA");}
        if(name&&url&&token&&strlen(name)>0&&strlen(name)<sizeof(server_profiles[0].name)&&valid_url(url)&&strlen(token)<sizeof(server_profiles[0].token)&&!strpbrk(token,"\r\n")&&(!strlen(token)||strlen(token)>=24)&&id>=-1&&id<=server_count){
            if(id<0)id=server_count;
            if(id<MAX_SERVER_PROFILES&&(id<server_count||server_count<MAX_SERVER_PROFILES)){
                char normalized[192];strlcpy(normalized,url,sizeof(normalized));if(normalized[strlen(normalized)-1]=='/')normalized[strlen(normalized)-1]=0;
                for(int i=0;i<server_count;i++)if(i!=id&&!strcmp(server_profiles[i].url,normalized)){cJSON_Delete(j);return error(r,"409 Conflict","Server URL already registered");}
                if(id==server_count){memset(&server_profiles[id],0,sizeof(server_profiles[id]));server_count++;}
                else if(strcmp(server_profiles[id].url,normalized)){memset(server_profiles[id].token,0,sizeof(server_profiles[id].token));server_profiles[id].ca[0]=0;}
                strlcpy(server_profiles[id].name,name,sizeof(server_profiles[id].name));strlcpy(server_profiles[id].url,normalized,sizeof(server_profiles[id].url));
                if(token[0])strlcpy(server_profiles[id].token,token,sizeof(server_profiles[id].token));
                if(ca)strlcpy(server_profiles[id].ca,ca,sizeof(server_profiles[id].ca));
                active_server=id;ok_result=activate_server(id);
            }
        }
    }else if(action&&!strcmp(action,"select")){
        ok_result=activate_server(id);
    }else if(action&&!strcmp(action,"delete")&&id>=0&&id<server_count){
        for(int i=id;i<server_count-1;i++)server_profiles[i]=server_profiles[i+1];
        server_count--;memset(&server_profiles[server_count],0,sizeof(server_profiles[server_count]));if(server_count==0){active_server=-1;cloud_url[0]=0;cloud_token[0]=0;cloud_ca[0]=0;nvs_set_str(settings,"cloud_url","");nvs_set_str(settings,"cloud_token","");}
        else{if(active_server>id)active_server--;else if(active_server==id)active_server=id<server_count?id:server_count-1;strlcpy(cloud_url,server_profiles[active_server].url,sizeof(cloud_url));strlcpy(cloud_token,server_profiles[active_server].token,sizeof(cloud_token));strlcpy(cloud_ca,server_profiles[active_server].ca,sizeof(cloud_ca));nvs_set_str(settings,"cloud_url",cloud_url);nvs_set_str(settings,"cloud_token",cloud_token);}
        ok_result=persist_server_profiles();
    }
    cJSON_Delete(j);if(!ok_result)return error(r,"400 Bad Request","Invalid server profile or NVS write failed");return ok(r);
}
static esp_err_t heartbeat_handler(httpd_req_t *r){REQUIRE_USB(r);cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Invalid JSON");const char *s=jstr(j,"session"),*v=jstr(j,"state");int i=s&&!strcmp(s,"runtime")?1:s&&!strcmp(s,"browser")?2:0;int code=v&&!strcmp(v,"running")?1:v&&!strcmp(v,"paused")?2:v&&!strcmp(v,"completed")?3:v&&!strcmp(v,"failed")?4:0;states[i]=code;seen[i]=now_us();cJSON_Delete(j);return ok(r);}
static esp_err_t led_handler(httpd_req_t *r){REQUIRE_USB(r);cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Invalid JSON");cJSON *b=cJSON_GetObjectItemCaseSensitive(j,"brightness");if(!cJSON_IsNumber(b)||b->valueint<0||b->valueint>100){cJSON_Delete(j);return error(r,"400 Bad Request","Invalid brightness");}brightness=b->valueint;cJSON_Delete(j);if(nvs_set_u8(settings,"brightness",brightness)!=ESP_OK||nvs_commit(settings)!=ESP_OK)return error(r,"500 Internal Server Error","NVS write failed");return ok(r);}
static esp_err_t diagnostics_handler(httpd_req_t *r){
    REQUIRE_USB(r);cJSON *j=cJSON_CreateObject();if(!j)return error(r,"500 Internal Server Error","No memory");
    cJSON_AddStringToObject(j,"protocol","hub-5-huawei");cJSON_AddStringToObject(j,"device_id",device_id);
    cJSON_AddBoolToObject(j,"wifi",wifi_online);cJSON_AddBoolToObject(j,"cloud_configured",cloud_url[0]&&cloud_token[0]);
    cJSON_AddBoolToObject(j,"clock_ready",time(NULL)>1700000000);cJSON_AddBoolToObject(j,"busy",transferring||flux_sd_busy()||flux_live_busy()||flux_ota_busy());
    cJSON_AddNumberToObject(j,"wifi_disconnect_reason",wifi_disconnect_reason);cJSON_AddNumberToObject(j,"upstream_http",cloud_http_status);
    cJSON_AddStringToObject(j,"connect_error",esp_err_to_name(cloud_connect_error));cJSON_AddNumberToObject(j,"transfer_error",cloud_transfer_error);
    cJSON_AddNumberToObject(j,"elapsed_ms",cloud_elapsed_ms);cJSON_AddNumberToObject(j,"active_ms",transferring?(now_us()-cloud_started)/1000:0);cJSON_AddNumberToObject(j,"uptime_s",now_us()/1000000);
    cJSON_AddNumberToObject(j,"heap_free",esp_get_free_heap_size());cJSON_AddNumberToObject(j,"heap_min",esp_get_minimum_free_heap_size());
    cJSON_AddNumberToObject(j,"psram_free",heap_caps_get_free_size(MALLOC_CAP_SPIRAM));cJSON_AddNumberToObject(j,"psram_min",heap_caps_get_minimum_free_size(MALLOC_CAP_SPIRAM));
    cJSON_AddNumberToObject(j,"usb_busy_drops",rndis_busy_drops);
#if CONFIG_TINYUSB_NET_MODE_ECM_RNDIS
    cJSON_AddNumberToObject(j,"usb_tx_retries",rndis_retry_count);
#endif
    cJSON_AddNumberToObject(j,"reset_reason",esp_reset_reason());
    size_t web_total=0,web_used=0;if(esp_spiffs_info("web",&web_total,&web_used)==ESP_OK){cJSON_AddNumberToObject(j,"spiffs_total",web_total);cJSON_AddNumberToObject(j,"spiffs_used",web_used);}
    esp_netif_ip_info_t ip={0};if(sta_netif&&esp_netif_get_ip_info(sta_netif,&ip)==ESP_OK){char b[24];snprintf(b,sizeof(b),IPSTR,IP2STR(&ip.ip));cJSON_AddStringToObject(j,"wifi_ip",b);}
    flux_ota_add_diagnostics(j);return json_send(r,j);
}
static void restart_task(void *arg){vTaskDelay(pdMS_TO_TICKS(1000));esp_restart();}
static esp_err_t restart_handler(httpd_req_t *r){
    REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY: wait for transfer or firmware update");
    cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Confirmation required");
    const char *v=jstr(j,"confirm");bool yes=v&&!strcmp(v,"restart");cJSON_Delete(j);
    if(!yes)return error(r,"400 Bad Request","Confirmation required");
    restarting=true;if(xTaskCreate(restart_task,"hub_restart",2048,NULL,4,NULL)!=pdPASS){restarting=false;return error(r,"503 Service Unavailable","Cannot restart");}
    return ok(r);
}
static esp_err_t upstream_header(esp_http_client_event_t *evt){
    if(evt->event_id==HTTP_EVENT_ON_HEADER&&evt->header_key&&evt->header_value&&evt->user_data&&!strcasecmp(evt->header_key,"Content-Encoding")){
        *(bool *)evt->user_data=!strcasecmp(evt->header_value,"gzip");
    }
    return ESP_OK;
}
static char request_url[192],request_token[192],request_ca[3072];
static esp_err_t proxy_transfer(httpd_req_t *r){
    if(!wifi_online)return error(r,"503 Service Unavailable","ESP32 Wi-Fi is disconnected");
    bool job=!strcmp(r->uri,"/api/hub/jobs");bool blob=!strncmp(r->uri,"/api/hub/blob",13);char hash[65]={0};char query[300];char url[520];
    if(job){snprintf(url,sizeof(url),"%s/api/jobs",request_url);}else if(blob){if(httpd_req_get_url_query_str(r,query,sizeof(query))!=ESP_OK||httpd_query_key_value(query,"sha",hash,sizeof(hash))!=ESP_OK||strlen(hash)!=64)return error(r,"400 Bad Request","Invalid SHA256");for(int i=0;i<64;i++)if(!((hash[i]>='0'&&hash[i]<='9')||(hash[i]>='a'&&hash[i]<='f')))return error(r,"400 Bad Request","Invalid SHA256");snprintf(url,sizeof(url),"%s/api/blobs/%s",request_url,hash);}else {
        /* Only permit the catalog endpoint; never accept an arbitrary upstream URL. */
        if(httpd_req_get_url_query_len(r)>0){
            if(httpd_req_get_url_query_str(r,query,sizeof(query))!=ESP_OK)return error(r,"400 Bad Request","Catalog query too long");
            for(const char *p=query;*p;p++)if(!isalnum((unsigned char)*p)&&!strchr("=&%+-_.~",*p))return error(r,"400 Bad Request","Invalid catalog query");
            snprintf(url,sizeof(url),"%s/api/resources?%s",request_url,query);
        }else snprintf(url,sizeof(url),"%s/api/resources",request_url);
    }
    bool response_gzip=false;esp_http_client_config_t cfg={.event_handler=upstream_header,.user_data=&response_gzip,.url=url,.crt_bundle_attach=request_ca[0]?NULL:esp_crt_bundle_attach,.cert_pem=request_ca[0]?request_ca:NULL,.skip_cert_common_name_check=false,.timeout_ms=blob?30000:15000,.disable_auto_redirect=true,.buffer_size=8192};esp_http_client_handle_t client=esp_http_client_init(&cfg);if(!client)return error(r,"500 Internal Server Error","HTTP init failed");
    char auth[205];snprintf(auth,sizeof(auth),"Bearer %s",request_token);esp_http_client_set_header(client,"Authorization",auth);char accept[160]={0};bool gzip_ok=!blob&&httpd_req_get_hdr_value_str(r,"Accept-Encoding",accept,sizeof(accept))==ESP_OK&&strstr(accept,"gzip")&&!strstr(accept,"gzip;q=0");esp_http_client_set_header(client,"Accept-Encoding",gzip_ok?"gzip":"identity");
    char *job_body=NULL;int job_len=0;
    if(job){
        /* Bounded raw JSON forwarding: large upload chunks never enter cJSON or flash. */
        job_len=r->content_len;
        job_body=heap_caps_malloc(job_len,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
        if(!job_body)job_body=malloc(job_len);
        if(!job_body){esp_http_client_cleanup(client);return error(r,"500 Internal Server Error","JOB_MEMORY");}
        size_t received=0;
        while(received<(size_t)job_len){int got=httpd_req_recv(r,job_body+received,job_len-received);if(got<=0){free(job_body);esp_http_client_cleanup(client);return ESP_FAIL;}received+=got;}
        esp_http_client_set_method(client,HTTP_METHOD_POST);esp_http_client_set_header(client,"Content-Type","application/json");
    }
    esp_err_t ret=esp_http_client_open(client,job_len);
    if(job&&ret==ESP_OK){int sent=0;while(sent<job_len){int wrote=esp_http_client_write(client,job_body+sent,job_len-sent);if(wrote<=0){ret=ESP_FAIL;break;}sent+=wrote;}}
    free(job_body);
    if(ret!=ESP_OK&&!blob&&!job&&wifi_online){
        esp_http_client_close(client);vTaskDelay(pdMS_TO_TICKS(300));response_gzip=false;
        ret=esp_http_client_open(client,0);
    }
    cloud_connect_error=ret;if(ret!=ESP_OK){esp_http_client_cleanup(client);char msg[128];snprintf(msg,sizeof(msg),"Cloud HTTPS connection failed: %s (check Wi-Fi, DNS, clock and URL)",esp_err_to_name(ret));return error(r,"502 Bad Gateway",msg);}
    int64_t length=esp_http_client_fetch_headers(client);int status=esp_http_client_get_status_code(client);cloud_http_status=status;if((status!=200&&!job)||length>536870912LL||(!blob&&length>8388608LL)){
        esp_http_client_close(client);esp_http_client_cleanup(client);
        if(status==401||status==403)return error(r,"401 Unauthorized","Cloud rejected read token");
        if(status==404)return error(r,"404 Not Found","Resource not found; update VM share service if using a paged directory");
        char msg[96];snprintf(msg,sizeof(msg),"Cloud response HTTP %d or exceeds size limit",status);return error(r,"502 Bad Gateway",msg);
    }
    if(job&&status!=200){const char *st=status==400?"400 Bad Request":status==401?"401 Unauthorized":status==403?"403 Forbidden":status==404?"404 Not Found":status==409?"409 Conflict":status==429?"429 Too Many Requests":status==503?"503 Service Unavailable":"502 Bad Gateway";httpd_resp_set_status(r,st);}
    httpd_resp_set_type(r,blob?"application/octet-stream":"application/json");
    if(response_gzip){httpd_resp_set_hdr(r,"Content-Encoding","gzip");}
    httpd_resp_set_hdr(r,"Connection","close");
    httpd_resp_set_hdr(r,"Cache-Control","no-store");char *buf=malloc(8192);if(!buf){esp_http_client_close(client);esp_http_client_cleanup(client);return error(r,"500 Internal Server Error","No memory");}
    size_t total=0;int n=0;ret=ESP_OK;bool known_length=length>0&&!esp_http_client_is_chunked_response(client);while(!known_length||total<(size_t)length){if(!blob&&now_us()-cloud_started>45000000LL){ret=ESP_ERR_TIMEOUT;break;}char peer;int live=recv(httpd_req_to_sockfd(r),&peer,1,MSG_PEEK|MSG_DONTWAIT);if(live==0){ret=ESP_FAIL;break;}n=esp_http_client_read(client,buf,8192);if(n<=0)break;total+=n;if(total>(blob?536870912u:8388608u)||(known_length&&total>(size_t)length)||httpd_resp_send_chunk(r,buf,n)!=ESP_OK){ret=ESP_FAIL;break;}}
    bool chunked=esp_http_client_is_chunked_response(client);
    bool complete=esp_http_client_is_complete_data_received(client);
    /* For a response with an explicit positive Content-Length, exact bytes are
       authoritative; for chunked encoding require the terminating chunk. */
    if(n<0||(chunked&&!complete)||(!chunked&&length>0&&total!=(size_t)length)||(!chunked&&length<=0&&!complete))ret=ESP_FAIL;
    cloud_transfer_error=ret;if(ret!=ESP_OK)ESP_LOGW(TAG,"Cloud transfer incomplete: got %u bytes, expected %lld, chunked=%d, complete=%d",(unsigned)total,(long long)length,chunked,complete);
    free(buf);esp_http_client_close(client);esp_http_client_cleanup(client);if(ret==ESP_OK)return httpd_resp_send_chunk(r,NULL,0);return ESP_FAIL;
}
static void proxy_worker(void *arg){
    httpd_req_t *r=arg;httpd_handle_t h=r->handle;int fd=httpd_req_to_sockfd(r);
    esp_err_t ret=proxy_transfer(r);
    cloud_elapsed_ms=(unsigned)((now_us()-cloud_started)/1000);
    /* Release the async request before asking the HTTP server to close the session. */
    esp_err_t released=httpd_req_async_handler_complete(r);
    transferring=false;
    if(ret!=ESP_OK||released!=ESP_OK)ESP_LOGW(TAG,"Proxy outcome: %s; async release: %s",esp_err_to_name(ret),esp_err_to_name(released));
    httpd_sess_trigger_close(h,fd);
    vTaskDelete(NULL);
}
static esp_err_t proxy_handler(httpd_req_t *r){
    REQUIRE_USB(r);if(flux_ota_busy())return error(r,"409 Conflict","HUB_OTA_BUSY: wait for firmware update");
    if(r->method==HTTP_POST){char type[64]={0};if(httpd_req_get_hdr_value_str(r,"Content-Type",type,sizeof(type))!=ESP_OK||strncmp(type,"application/json",16))return error(r,"400 Bad Request","JOB_JSON_REQUIRED");if(r->content_len<1||r->content_len>69632)return error(r,"400 Bad Request","JOB_BODY");}
    if(!wifi_online)return error(r,"503 Service Unavailable","ESP32 Wi-Fi is disconnected");
    if(transferring||flux_sd_busy()||flux_live_busy()||restarting)return error(r,"429 Too Many Requests","One cloud transfer at a time; retry after completion");
    char expected[200]={0};int idx=-1;
    esp_err_t hdr= httpd_req_get_hdr_value_str(r,"X-Flux-Server",expected,sizeof(expected));
    if(hdr==ESP_OK&&expected[0]){
        for(int i=0;i<server_count;i++)if(!strcmp(expected,server_profiles[i].url)){idx=i;break;}
        if(idx<0)return error(r,"409 Conflict","Saved task node is no longer registered; restore the original profile");
        strlcpy(request_url,server_profiles[idx].url,sizeof(request_url));strlcpy(request_token,server_profiles[idx].token,sizeof(request_token));strlcpy(request_ca,server_profiles[idx].ca,sizeof(request_ca));
    }else if(hdr==ESP_ERR_NOT_FOUND){
        strlcpy(request_url,cloud_url,sizeof(request_url));strlcpy(request_token,cloud_token,sizeof(request_token));strlcpy(request_ca,cloud_ca,sizeof(request_ca));
    }else return error(r,"400 Bad Request","Invalid node selector");
    if(!request_url[0]||(!request_token[0]&&r->method!=HTTP_POST))return error(r,"503 Service Unavailable","Select a registered compute node");
    httpd_req_t *copy=NULL;
    if(httpd_req_async_handler_begin(r,&copy)!=ESP_OK)return error(r,"503 Service Unavailable","Cannot allocate cloud request");
    transferring=true;cloud_started=now_us();cloud_http_status=0;cloud_connect_error=0;cloud_transfer_error=0;cloud_elapsed_ms=0;
    if(xTaskCreate(proxy_worker,"cloud_http",12288,copy,5,NULL)!=pdPASS){
        transferring=false;httpd_req_async_handler_complete(copy);
        return error(r,"503 Service Unavailable","Cannot start cloud worker");
    }
    return ESP_OK;
}
extern const uint8_t health_html_start[] asm("_binary_health_html_start");
extern const uint8_t health_html_end[] asm("_binary_health_html_end");
static esp_err_t health_page_handler(httpd_req_t *r){REQUIRE_USB(r);httpd_resp_set_type(r,"text/html; charset=utf-8");httpd_resp_set_hdr(r,"Cache-Control","no-store");esp_err_t e=httpd_resp_send(r,(const char*)health_html_start,health_html_end-health_html_start);if(e==ESP_OK)flux_ota_confirm_pending();return e;}
static esp_err_t ota_check_route(httpd_req_t *r){REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting)return error(r,"409 Conflict","HUB_BUSY");flux_ota_set_mirror(cloud_url);flux_ota_set_mirror_ca(cloud_ca);return flux_ota_check_handler(r);}
static esp_err_t ota_start_route(httpd_req_t *r){REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting)return error(r,"409 Conflict","HUB_BUSY");if(campus_busy())return error(r,"409 Conflict","请先关闭临时认证通道并等待联网检测结束");return flux_ota_start_handler(r);}
static esp_err_t ota_status_route(httpd_req_t *r){REQUIRE_USB(r);return flux_ota_status_handler(r);}
static esp_err_t static_handler(httpd_req_t *r){
    if(!allowed(r)&&!mobile_public(r->uri)){httpd_resp_set_status(r,"302 Found");httpd_resp_set_hdr(r,"Location","/mobile.html");return httpd_resp_sendstr(r,"");}bool home=!strcmp(r->uri,"/")||!strncmp(r->uri,"/?",2)||!strncmp(r->uri,"/index.html",11);char uri[96];size_t n=strcspn(r->uri,"?");if(n>=sizeof(uri)||strstr(r->uri,"..")||strstr(r->uri,"%"))return error(r,"404 Not Found","Not found");memcpy(uri,r->uri,n);uri[n]=0;
    if(!strcmp(uri,"/"))strcpy(uri,"/index.html");else if(!strcmp(uri,"/fluxscope/"))strcpy(uri,"/fluxscope/index.html");
    if(!strcmp(uri,"/fluxscope")){httpd_resp_set_status(r,"302 Found");httpd_resp_set_hdr(r,"Location","/fluxscope/");return httpd_resp_sendstr(r,"");}
    char path[112];if(!web_ota_path(uri,path,sizeof(path)))return error(r,"404 Not Found","Not found");FILE *f=NULL;bool gz=false;char enc[160],compressed[116];
    if(!home&&httpd_req_get_hdr_value_str(r,"Accept-Encoding",enc,sizeof(enc))==ESP_OK&&strstr(enc,"gzip")&&!strstr(enc,"gzip;q=0")){
        snprintf(compressed,sizeof(compressed),"%s.gz",path);f=fopen(compressed,"rb");gz=f!=NULL;
    }
    if(!f)f=fopen(path,"rb");
    if(!f)return error(r,"404 Not Found","Not found");
    const char *ext=strrchr(uri,'.');const char *mime="application/octet-stream";if(ext){if(!strcmp(ext,".html"))mime="text/html; charset=utf-8";else if(!strcmp(ext,".js"))mime="application/javascript";else if(!strcmp(ext,".css"))mime="text/css";else if(!strcmp(ext,".json"))mime="application/json";else if(!strcmp(ext,".svg"))mime="image/svg+xml";else if(!strcmp(ext,".csv"))mime="text/csv";else if(!strcmp(ext,".txt"))mime="text/plain";}
    httpd_resp_set_type(r,mime);httpd_resp_set_hdr(r,"X-Content-Type-Options","nosniff");if(gz)httpd_resp_set_hdr(r,"Content-Encoding","gzip");
    httpd_resp_set_hdr(r,"Vary","Accept-Encoding");
    /* Only fingerprinted static UI assets are reusable; HTML/APIs and unfingerprinted workers revalidate. */
    const char *fingerprint=strstr(r->uri,"?v=");bool versioned=fingerprint&&strlen(fingerprint+3)==12;
    if(versioned)for(const char *p=fingerprint+3;*p;p++)if(!isxdigit((unsigned char)*p)){versioned=false;break;}
    bool reusable=versioned&&ext&&(!strcmp(ext,".js")||!strcmp(ext,".css")||!strcmp(ext,".svg"));
    httpd_resp_set_hdr(r,"Cache-Control",reusable?"private, max-age=600":"no-cache");char buf[4096];size_t count;esp_err_t ret=ESP_OK;while((count=fread(buf,1,sizeof(buf),f))>0){if(httpd_resp_send_chunk(r,buf,count)!=ESP_OK){ret=ESP_FAIL;break;}}fclose(f);if(ret==ESP_OK){ret=httpd_resp_send_chunk(r,NULL,0);if(ret==ESP_OK&&home)flux_ota_confirm_pending();else if(ret==ESP_OK&&allowed(r))flux_ota_confirm_pending();}return ret;
}
static void usb_address_reboot(void *arg){(void)arg;vTaskDelay(pdMS_TO_TICKS(1000));esp_restart();}
static esp_err_t usb_address_handler(httpd_req_t *r){
 REQUIRE_USB(r);if(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY");
 cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","Invalid JSON");
 cJSON *v=cJSON_GetObjectItemCaseSensitive(j,"subnet");const char *confirm=jstr(j,"confirm");
 int n=cJSON_IsNumber(v)&&v->valuedouble==v->valueint?v->valueint:0;
 bool yes=confirm&&!strcmp(confirm,"change-address");cJSON_Delete(j);
 if(!yes||n<2||n>254)return error(r,"400 Bad Request","Confirmation and subnet 2-254 required");
 if(n==usb_subnet)return ok(r);
 if(nvs_set_u8(settings,"usb_subnet",(uint8_t)n)!=ESP_OK||nvs_commit(settings)!=ESP_OK)return error(r,"500 Internal Server Error","NVS write failed");
 restarting=true;if(xTaskCreate(usb_address_reboot,"usb_addr",3072,NULL,4,NULL)!=pdPASS){restarting=false;nvs_set_u8(settings,"usb_subnet",usb_subnet);nvs_commit(settings);return error(r,"503 Service Unavailable","Cannot restart");}
 return ok(r);
}
/* Included into main.c's trusted USB control surface. Never use REQUIRE_USB,
 * whose historical name also admits ordinary mobile sessions. */
static void format_device_mac(const uint8_t mac[6],char text[18]){snprintf(text,18,"%02X:%02X:%02X:%02X:%02X:%02X",mac[0],mac[1],mac[2],mac[3],mac[4],mac[5]);}
static void device_ip_json(cJSON *j,uint32_t value){char ip[24];esp_ip4_addr_t address={.addr=value};snprintf(ip,sizeof(ip),IPSTR,IP2STR(&address));cJSON_AddStringToObject(j,"ip",value?ip:"");}
static esp_err_t device_clients_route(httpd_req_t *r){
 if(!usb_allowed(r))return error(r,"403 Forbidden","DEVICE_USB_ONLY: 请通过 USB 连接电脑管理设备。");
 device_client_t clients[DEVICE_CLIENT_LIMIT];size_t count=0;esp_err_t result=device_access_clients(clients,DEVICE_CLIENT_LIMIT,&count);
 if(result!=ESP_OK)return error(r,"503 Service Unavailable","DEVICE_CLIENTS_UNAVAILABLE: 无法读取热点连接，请刷新重试。");
 cJSON *j=cJSON_CreateObject(),*array=cJSON_AddArrayToObject(j,"clients");cJSON_AddNumberToObject(j,"uptime_ms",esp_timer_get_time()/1000);cJSON_AddNumberToObject(j,"ap_capacity",2);
 for(size_t i=0;i<count;i++){cJSON *row=cJSON_CreateObject();char mac[18];format_device_mac(clients[i].mac,mac);cJSON_AddStringToObject(row,"mac",mac);device_ip_json(row,clients[i].ip);cJSON_AddNumberToObject(row,"connection_id",clients[i].connection_id);cJSON_AddNumberToObject(row,"observed_ms",clients[i].observed_us/1000);cJSON_AddBoolToObject(row,"blocked",clients[i].blocked);cJSON_AddItemToArray(array,row);}
 mobile_session_info_t sessions[MOBILE_SESSION_LIMIT];count=mobile_session_snapshot(sessions,MOBILE_SESSION_LIMIT);array=cJSON_AddArrayToObject(j,"sessions");
 for(size_t i=0;i<count;i++){cJSON *row=cJSON_CreateObject();cJSON_AddStringToObject(row,"id",sessions[i].id);cJSON_AddStringToObject(row,"client",sessions[i].client);device_ip_json(row,sessions[i].ip);cJSON_AddStringToObject(row,"source",sessions[i].via_ap?"ap":"lan");cJSON_AddNumberToObject(row,"created_ms",sessions[i].created_us/1000);cJSON_AddNumberToObject(row,"last_ms",sessions[i].last_us/1000);cJSON_AddNumberToObject(row,"expires_ms",sessions[i].expires_us/1000);if(sessions[i].mac_known){char mac[18];format_device_mac(sessions[i].mac,mac);cJSON_AddStringToObject(row,"mac",mac);}cJSON_AddItemToArray(array,row);}
 device_block_t blocked[DEVICE_BLOCK_LIMIT];bool healthy;count=device_access_blocks(blocked,DEVICE_BLOCK_LIMIT,&healthy);cJSON_AddBoolToObject(j,"policy_healthy",healthy);cJSON_AddNumberToObject(j,"block_capacity",DEVICE_BLOCK_LIMIT);array=cJSON_AddArrayToObject(j,"blocked");
 for(size_t i=0;i<count;i++){cJSON *row=cJSON_CreateObject();char mac[18];format_device_mac(blocked[i].mac,mac);cJSON_AddStringToObject(row,"mac",mac);cJSON_AddStringToObject(row,"label",blocked[i].label);cJSON_AddItemToArray(array,row);}
 return json_send(r,j);
}
static esp_err_t device_clients_action(httpd_req_t *r){
 if(!usb_allowed(r))return error(r,"403 Forbidden","DEVICE_USB_ONLY: 请通过 USB 连接电脑管理设备。");
 if(flux_ota_busy()||restarting)return error(r,"409 Conflict","DEVICE_BUSY: 请等待固件更新或重启结束。");
 cJSON *j=read_body(r);if(!j)return error(r,"400 Bad Request","DEVICE_ACTION_INVALID");const char *action=jstr(j,"action");bool confirmed=false;
 const char *confirm=jstr(j,"confirm");if(confirm&&!strcmp(confirm,"manage-device"))confirmed=true;
 if(!action||!confirmed){cJSON_Delete(j);return error(r,"400 Bad Request","DEVICE_CONFIRM_REQUIRED");}
 if(!strcmp(action,"revoke")){const char *id=jstr(j,"id");bool done=mobile_session_revoke(id);cJSON_Delete(j);return done?ok(r):error(r,"409 Conflict","DEVICE_SESSION_CHANGED: 会话已结束，请刷新列表。");}
 if(!strcmp(action,"reset_policy")){esp_err_t result=device_access_reset();cJSON_Delete(j);return result==ESP_OK?ok(r):error(r,"503 Service Unavailable","DEVICE_POLICY_WRITE_FAILED: 保存失败，请保留现场并重试。");}
 if(strcmp(action,"block")&&strcmp(action,"unblock")&&strcmp(action,"disconnect")){cJSON_Delete(j);return error(r,"400 Bad Request","DEVICE_ACTION_INVALID");}
 uint8_t mac[6];if(!device_access_parse_mac(jstr(j,"mac"),mac)){cJSON_Delete(j);return error(r,"400 Bad Request","DEVICE_MAC_INVALID");}
 esp_err_t result=ESP_ERR_INVALID_ARG;bool saved=false;size_t revoked=0;
 if(!strcmp(action,"unblock"))result=device_access_unblock(mac);
 else if(!strcmp(action,"disconnect")||!strcmp(action,"block")){
  cJSON *value=cJSON_GetObjectItemCaseSensitive(j,"connection_id");double number=cJSON_IsNumber(value)?value->valuedouble:0;
  if(!(number>=1&&number<=UINT32_MAX)||number!=(uint32_t)number){cJSON_Delete(j);return error(r,"400 Bad Request","DEVICE_CONNECTION_INVALID");}
  const char *label=jstr(j,"label");
  if(!strcmp(action,"block")){result=device_access_block(mac,(uint32_t)number,label?label:"");saved=result==ESP_OK;if(saved)revoked=mobile_session_revoke_mac(mac);}
  else result=ESP_OK;
  if(result==ESP_OK){result=device_access_disconnect(mac,(uint32_t)number);if(result==ESP_OK)revoked+=mobile_session_revoke_mac(mac);}
 }
 cJSON_Delete(j);
 if(result==ESP_OK){cJSON *response=cJSON_CreateObject();cJSON_AddBoolToObject(response,"ok",true);cJSON_AddNumberToObject(response,"revoked_sessions",revoked);return json_send(r,response);}
 if(!saved&&result==ESP_ERR_NO_MEM)return error(r,"409 Conflict","DEVICE_BLOCK_LIMIT: 阻止名单已满（16项），请先解除不需要的规则。");
 if(!saved&&result==ESP_ERR_INVALID_ARG)return error(r,"400 Bad Request","DEVICE_ACTION_INVALID: 输入无效，请检查备注或连接编号。");
 if(saved)return error(r,"503 Service Unavailable","DEVICE_BLOCK_SAVED_DISCONNECT_FAILED: 阻止规则已保存，本次断开未确认，请刷新核对。");
 if(result==ESP_ERR_NOT_FOUND)return error(r,"409 Conflict","DEVICE_CONNECTION_CHANGED: 连接已变化，请刷新后重新选择。");
 return error(r,"503 Service Unavailable","DEVICE_OPERATION_FAILED: 操作未完成，请刷新列表后重试。");
}

static esp_err_t mobile_share_route(httpd_req_t *r){REQUIRE_USB(r);return mobile_share_info(r,wifi_online);}
static esp_err_t reset_mobile_usb(httpd_req_t *r){if(!usb_allowed(r))return error(r,"403 Forbidden","USB interface only");cJSON *j=read_body(r);const char *v=j?jstr(j,"confirm"):NULL;bool yes=v&&!strcmp(v,"reset-mobile-password");cJSON_Delete(j);if(!yes)return error(r,"400 Bad Request","RESET_CONFIRM_REQUIRED");return mobile_reset_password(r);}

static esp_err_t ota_cancel_route(httpd_req_t *r){REQUIRE_USB(r);return flux_ota_cancel_handler(r);}
static esp_err_t live_control_route(httpd_req_t *r){REQUIRE_USB(r);if(!flux_live_busy()&&(transferring||flux_sd_busy()||flux_ota_busy()||restarting))return error(r,"409 Conflict","HUB_BUSY");return flux_live_control(r);}
static esp_err_t live_samples_route(httpd_req_t *r){REQUIRE_USB(r);return flux_live_samples(r);}
static esp_err_t recording_status_route(httpd_req_t *r){REQUIRE_USB(r);return flux_recording_status(r);}
static esp_err_t recording_control_route(httpd_req_t *r){REQUIRE_USB(r);if(!flux_recording_busy()&&(transferring||flux_sd_busy()||flux_live_busy()||flux_ota_busy()||restarting))return error(r,"409 Conflict","HUB_BUSY");return flux_recording_control(r);}
static esp_err_t archive_guard(httpd_req_t *r,int op){REQUIRE_USB(r);if(transferring||restarting||flux_live_busy()||flux_sd_busy()||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY");if(op==0)return flux_sd_archive(r);if(op==1)return flux_sd_archive_blob(r);return flux_sd_archive_remove(r);}
static esp_err_t archive_route(httpd_req_t *r){return archive_guard(r,0);}
static esp_err_t archive_blob_route(httpd_req_t *r){return archive_guard(r,1);}
static esp_err_t archive_remove_route(httpd_req_t *r){return archive_guard(r,2);}

static esp_err_t sd_receipt_route(httpd_req_t *r){REQUIRE_USB(r);if(transferring||restarting||flux_live_busy()||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY");return flux_sd_receipt(r);}
static esp_err_t sd_status_route(httpd_req_t *r){REQUIRE_USB(r);return flux_sd_status(r);}
static esp_err_t sd_guard(httpd_req_t *r,int op){
    REQUIRE_USB(r);if(transferring||restarting||flux_live_busy()||flux_ota_busy())return error(r,"409 Conflict","HUB_BUSY");
    if(op==1)return flux_sd_catalog(r);
    if(op==2)return flux_sd_blob(r);
    if(op==3)return flux_sd_remount(r);
    if(op==4)return flux_sd_eject(r);
    return flux_sd_save(r);
}
static esp_err_t sd_catalog_route(httpd_req_t *r){return sd_guard(r,1);}
static esp_err_t sd_blob_route(httpd_req_t *r){return sd_guard(r,2);}
static esp_err_t sd_remount_route(httpd_req_t *r){return sd_guard(r,3);}
static esp_err_t sd_eject_route(httpd_req_t *r){return sd_guard(r,4);}
static esp_err_t sd_save_route(httpd_req_t *r){return sd_guard(r,5);}

static esp_err_t campus_status_route(httpd_req_t *r){REQUIRE_USB(r);return campus_status(r);}
static esp_err_t campus_control(httpd_req_t *r,const char *action){
 REQUIRE_USB(r);if(strcmp(action,"stop")&&(transferring||flux_sd_busy()||flux_live_busy()||restarting||flux_ota_busy()))return error(r,"409 Conflict","HUB_BUSY");
 cJSON *j=read_body(r);const char *v=j?jstr(j,"confirm"):NULL;bool yes=v&&!strcmp(v,"campus-auth");cJSON_Delete(j);if(!yes)return error(r,"400 Bad Request","CAMPUS_CONFIRM_REQUIRED");
 return campus_action(r,action);
}
static esp_err_t campus_start_route(httpd_req_t *r){return campus_control(r,"start");}
static esp_err_t campus_stop_route(httpd_req_t *r){return campus_control(r,"stop");}
static esp_err_t campus_check_route(httpd_req_t *r){return campus_control(r,"check");}

static void start_http(void){httpd_config_t config=HTTPD_DEFAULT_CONFIG();config.uri_match_fn=httpd_uri_match_wildcard;config.max_uri_handlers=48;config.stack_size=10240;config.recv_wait_timeout=15;config.send_wait_timeout=15;config.lru_purge_enable=true;config.max_open_sockets=7;httpd_handle_t h=NULL;ESP_ERROR_CHECK(httpd_start(&h,&config));
    const httpd_uri_t routes[]={ {.uri="/api/record/status",.method=HTTP_GET,.handler=recording_status_route},{.uri="/api/record/session",.method=HTTP_POST,.handler=recording_control_route},{.uri="/api/sd/archive",.method=HTTP_GET,.handler=archive_route},{.uri="/api/sd/archive/blob",.method=HTTP_GET,.handler=archive_blob_route},{.uri="/api/sd/archive/remove",.method=HTTP_POST,.handler=archive_remove_route}, {.uri="/api/device/ota/cancel",.method=HTTP_POST,.handler=ota_cancel_route}, {.uri="/api/live/session",.method=HTTP_POST,.handler=live_control_route},{.uri="/api/live/samples",.method=HTTP_GET,.handler=live_samples_route}, {.uri="/api/wifi/campus",.method=HTTP_GET,.handler=campus_status_route},{.uri="/api/wifi/campus/start",.method=HTTP_POST,.handler=campus_start_route},{.uri="/api/wifi/campus/stop",.method=HTTP_POST,.handler=campus_stop_route},{.uri="/api/wifi/campus/check",.method=HTTP_POST,.handler=campus_check_route}, {.uri="/api/sd/status",.method=HTTP_GET,.handler=sd_status_route}, {.uri="/api/sd/catalog",.method=HTTP_GET,.handler=sd_catalog_route}, {.uri="/api/sd/blob",.method=HTTP_GET,.handler=sd_blob_route}, {.uri="/api/sd/remount",.method=HTTP_POST,.handler=sd_remount_route}, {.uri="/api/sd/eject",.method=HTTP_POST,.handler=sd_eject_route}, {.uri="/api/sd/results",.method=HTTP_GET,.handler=sd_receipt_route}, {.uri="/api/sd/results",.method=HTTP_POST,.handler=sd_save_route}, {.uri="/api/device/clients",.method=HTTP_GET,.handler=device_clients_route},{.uri="/api/device/clients",.method=HTTP_POST,.handler=device_clients_action}, {.uri="/api/mobile/share",.method=HTTP_GET,.handler=mobile_share_route}, {.uri="/api/mobile/reset",.method=HTTP_POST,.handler=reset_mobile_usb}, {.uri="/api/device/address",.method=HTTP_POST,.handler=usb_address_handler},{.uri="/api/device/status",.method=HTTP_GET,.handler=status_handler},{.uri="/api/device/diagnostics",.method=HTTP_GET,.handler=diagnostics_handler},{.uri="/api/device/servers",.method=HTTP_GET,.handler=servers_handler},{.uri="/api/device/servers",.method=HTTP_POST,.handler=servers_handler},{.uri="/health.html",.method=HTTP_GET,.handler=health_page_handler},{.uri="/api/device/ota/check",.method=HTTP_GET,.handler=ota_check_route},{.uri="/api/device/ota/start",.method=HTTP_POST,.handler=ota_start_route},{.uri="/api/device/ota/status",.method=HTTP_GET,.handler=ota_status_route},{.uri="/api/device/restart",.method=HTTP_POST,.handler=restart_handler},{.uri="/api/wifi/scan",.method=HTTP_GET,.handler=scan_handler},{.uri="/api/wifi/connect",.method=HTTP_POST,.handler=wifi_connect_handler},{.uri="/api/wifi/disconnect",.method=HTTP_POST,.handler=wifi_disconnect_handler},{.uri="/api/cloud/connect",.method=HTTP_POST,.handler=cloud_handler},{.uri="/api/session/heartbeat",.method=HTTP_POST,.handler=heartbeat_handler},{.uri="/api/led/config",.method=HTTP_POST,.handler=led_handler},{.uri="/api/hub/resources",.method=HTTP_GET,.handler=proxy_handler},{.uri="/api/hub/blob",.method=HTTP_GET,.handler=proxy_handler},{.uri="/api/hub/jobs",.method=HTTP_POST,.handler=proxy_handler},{.uri="/*",.method=HTTP_GET,.handler=static_handler}};
    mobile_routes(h);
    for(size_t i=0;i<sizeof(routes)/sizeof(routes[0]);i++)ESP_ERROR_CHECK(httpd_register_uri_handler(h,&routes[i]));
}
void app_main(void){
    uint8_t mac[6]={0};if(esp_read_mac(mac,ESP_MAC_WIFI_STA)==ESP_OK)snprintf(device_id,sizeof(device_id),"%02X%02X%02X%02X%02X%02X",mac[0],mac[1],mac[2],mac[3],mac[4],mac[5]);
    flux_ota_init();
    esp_err_t e=nvs_flash_init();if(e==ESP_ERR_NVS_NO_FREE_PAGES||e==ESP_ERR_NVS_NEW_VERSION_FOUND){ESP_LOGE(TAG,"NVS incompatible; backup/erase explicitly");return;}ESP_ERROR_CHECK(e);ESP_ERROR_CHECK(nvs_open("fluxhub",NVS_READWRITE,&settings));size_t n=sizeof(cloud_url);nvs_get_str(settings,"cloud_url",cloud_url,&n);n=sizeof(cloud_token);nvs_get_str(settings,"cloud_token",cloud_token,&n);load_legacy_cloud_profile();
    load_server_profiles();uint8_t b=25;nvs_get_u8(settings,"brightness",&b);brightness=b<=100?b:25;uint8_t net=10;nvs_get_u8(settings,"usb_subnet",&net);usb_subnet=(net>=2&&net<=254)?net:10;
    led_strip_config_t lc={.strip_gpio_num=48,.max_leds=1,.led_model=LED_MODEL_WS2812};led_strip_rmt_config_t rc={.resolution_hz=10000000,.flags.with_dma=false};if(led_strip_new_rmt_device(&lc,&rc,&strip)!=ESP_OK)strip=NULL;
    ESP_ERROR_CHECK(esp_netif_init());ESP_ERROR_CHECK(esp_event_loop_create_default());init_wifi();init_usb();
    esp_vfs_spiffs_conf_t fs={.base_path="/www",.partition_label="web",.max_files=8,.format_if_mount_failed=false};ESP_ERROR_CHECK(esp_vfs_spiffs_register(&fs));ESP_ERROR_CHECK(web_ota_boot());mobile_init(settings,sta_netif,device_id);ESP_ERROR_CHECK(device_access_init(settings,mobile_ap_netif()));campus_init(sta_netif,mobile_ap_netif(),usb_netif);flux_sd_init();start_http();xTaskCreate(network_tick,"wifi_retry",4096,NULL,4,NULL);xTaskCreate(led_tick,"status_led",4096,NULL,3,NULL);
}
