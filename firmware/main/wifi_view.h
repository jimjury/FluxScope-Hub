#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
/* SSIDs are exact byte identifiers. Never strip suffixes or merge security modes. */
typedef struct { char ssid[33]; int rssi,authmode,count; } hub_wifi_row_t;
static inline size_t hub_wifi_add(hub_wifi_row_t *rows,size_t used,size_t cap,const uint8_t *ssid,int rssi,int authmode){
 char name[33]={0};memcpy(name,ssid,32);if(!name[0])return used;
 for(size_t i=0;i<used;i++)if(rows[i].authmode==authmode&&!strcmp(rows[i].ssid,name)){rows[i].count++;if(rssi>rows[i].rssi)rows[i].rssi=rssi;return used;}
 if(used<cap){memcpy(rows[used].ssid,name,33);rows[used].rssi=rssi;rows[used].authmode=authmode;rows[used].count=1;used++;}
 return used;
}
static inline bool hub_portal_url(const char *url){
 if(!url||strlen(url)>511)return false;
 const char *host=!strncmp(url,"http://",7)?url+7:!strncmp(url,"https://",8)?url+8:NULL;
 if(!host||!*host||*host=='/'||*host=='.'||*host==':')return false;
 for(const unsigned char *p=(const unsigned char*)url;*p;p++)if(*p<=32||*p==127||*p=='\\'||*p=='"'||*p=='<'||*p=='>')return false;
 size_t n=strcspn(host,"/?#");if(!n||memchr(host,'@',n))return false;
 return true;
}
