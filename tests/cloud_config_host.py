"""Execute actual firmware URL validation/cloud handler; persistence and HTTP are host fixtures."""
from pathlib import Path
import shutil, subprocess, tempfile, os, json

ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'firmware/main/main.c').read_text(encoding='utf-8')
functions='\n'.join(next(line for line in source.splitlines() if line.startswith(prefix)) for prefix in ('static bool valid_url(', 'static esp_err_t cloud_handler('))
program=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <ctype.h>
typedef int esp_err_t;
typedef struct { int unused; } httpd_req_t;
typedef struct { const char *url, *token, *ca; } cJSON;
static cJSON input;
static bool transferring, fault, authorized=true,live_busy;
static char cloud_url[192],cloud_token[192],saved_url[192],saved_token[192],cloud_ca[3072];
typedef struct {char name[32],url[192],token[192],ca[3072];} server_profile_t;
static server_profile_t server_profiles[8];
static int settings,server_count,active_server=-1,writes;
#define ESP_OK 0
#define REQUIRE_USB(r) do { if(!authorized) return 403; } while(0)
static size_t strlcpy(char *to,const char *from,size_t n){size_t len=strlen(from);if(n){size_t k=len<n-1?len:n-1;memcpy(to,from,k);to[k]=0;}return len;}
static bool restarting;
/* Certificate parsing itself is covered by mbedTLS in the firmware build. */
static bool valid_ca(const char *ca){return ca&&(!ca[0]||!strcmp(ca,"fixture-ca"));}
static bool flux_sd_busy(void){return false;}
static bool flux_live_busy(void){return live_busy;}
static bool flux_ota_busy(void){return false;}
static cJSON *read_body(httpd_req_t *r){(void)r;return &input;}
static const char *jstr(cJSON *j,const char *key){return !strcmp(key,"url")?j->url:!strcmp(key,"token")?j->token:!strcmp(key,"ca_pem")?j->ca:NULL;}
static void cJSON_Delete(cJSON *j){(void)j;}
static esp_err_t error(httpd_req_t *r,const char *code,const char *detail){(void)r;(void)detail;return code[0]=='4'?400:500;}
static esp_err_t ok(httpd_req_t *r){(void)r;return 0;}
static esp_err_t nvs_set_str(int h,const char *key,const char *value){(void)h;strlcpy(!strcmp(key,"cloud_url")?saved_url:saved_token,value,192);writes++;return 0;}
static bool persist_server_profiles(void){return true;}
'''+functions+r'''
static void apply(const char *url,const char *token){httpd_req_t r={0};input=(cJSON){url,token};assert(cloud_handler(&r)==0);assert(!strcmp(saved_url,cloud_url)&&!strcmp(saved_token,cloud_token));assert(!strcmp(server_profiles[active_server].token,cloud_token));}
int main(void){
 const char *a="synthetic-read-token-for-host-fixture-A",*b="synthetic-read-token-for-host-fixture-B";
 apply("https://node-a.test",a);assert(server_count==1&&active_server==0);
 apply("https://node-a.test","");assert(!strcmp(cloud_token,a));
 apply("https://node-a.test/","");assert(!strcmp(cloud_url,"https://node-a.test")&&!strcmp(cloud_token,a));
 apply("https://node-a.test",b);assert(!strcmp(cloud_token,b));
 apply("https://node-b.test","");assert(!cloud_token[0]);
 apply("https://node-b.test",a);server_profiles[1]=(server_profile_t){0};strcpy(server_profiles[1].url,"https://original.test");strcpy(server_profiles[1].token,b);server_count=2;
 apply("https://node-b.test","");assert(!strcmp(server_profiles[0].token,a)&&!strcmp(server_profiles[1].token,b));
 httpd_req_t r={0};int previous=writes;input=(cJSON){"http://insecure.test",""};assert(cloud_handler(&r)==400&&writes==previous&&!strcmp(cloud_token,a));
 input=(cJSON){"https://node-b.test","short"};assert(cloud_handler(&r)==400&&writes==previous);
  live_busy=true;input=(cJSON){"https://other.test",b};assert(cloud_handler(&r)==400&&writes==previous&&!strcmp(cloud_url,"https://node-b.test")&&!strcmp(cloud_token,a));live_busy=false;
  input=(cJSON){"https://node-b.test","","fixture-ca"};assert(cloud_handler(&r)==0);assert(!strcmp(cloud_ca,"fixture-ca")&&!strcmp(cloud_token,a));
  apply("https://node-b.test/","");assert(!strcmp(cloud_ca,"fixture-ca"));
  input=(cJSON){"https://node-b.test","","bad-ca"};assert(cloud_handler(&r)==400&&!strcmp(cloud_ca,"fixture-ca"));
  input=(cJSON){"https://node-b.test","",""};assert(cloud_handler(&r)==0&&!cloud_ca[0]);
  input=(cJSON){"https://node-b.test","","fixture-ca"};assert(cloud_handler(&r)==0);
  apply("https://node-c.test","");assert(!cloud_ca[0]&&!cloud_token[0]);previous=writes;
  authorized=false;assert(cloud_handler(&r)==403&&writes==previous);
 puts("PASS actual cloud handler: same address/trailing slash preserve, explicit replacement, different-address compute-only clears, other node unchanged, invalid input/auth cannot persist");
}
'''
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory);(path/'test.c').write_text(program,encoding='utf-8')
    compiler=json.loads(os.environ['FLUX_TEST_CC']) if os.environ.get('FLUX_TEST_CC') else [shutil.which('gcc') or shutil.which('clang') or 'cc']
    executable=path/('test.exe' if __import__('os').name=='nt' else 'test')
    subprocess.run([*compiler,'-std=c99',str(path/'test.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
