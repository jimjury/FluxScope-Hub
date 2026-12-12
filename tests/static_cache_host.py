"""Execute the actual cache-policy C block against explicit URL cases; not ESP32 timing."""
from pathlib import Path
import tempfile,subprocess,shutil
R=Path(__file__).resolve().parents[1];source=(R/'firmware/main/main.c').read_text()
block=source.split('/* Only fingerprinted static UI assets',1)[1].split('char buf[4096];',1)[0];block='/* Only fingerprinted static UI assets'+block
assert source.index('if(!allowed(r)&&!mobile_public(r->uri))')<source.index(block)
program='''#include <string.h>
#include <stdbool.h>
#include <ctype.h>
#include <assert.h>
#include <stdio.h>
typedef struct {const char *uri;} httpd_req_t;
static const char *cache;
void httpd_resp_set_hdr(httpd_req_t *r,const char *key,const char *value){cache=value;}
void policy(const char *url,const char *ext){httpd_req_t req={url};httpd_req_t *r=&req;
'''+block+'''}
int main(){policy("/app.js?v=012345abcdef",".js");assert(!strcmp(cache,"private, max-age=600"));policy("/style.css?v=012345abcdef",".css");assert(strstr(cache,"private"));policy("/index.html?v=012345abcdef",".html");assert(!strcmp(cache,"no-cache"));policy("/worker.js",".js");assert(!strcmp(cache,"no-cache"));policy("/app.js?v=invalid",".js");assert(!strcmp(cache,"no-cache"));policy("/app.js?v=012345abcdef&x=1",".js");assert(!strcmp(cache,"no-cache"));puts("PASS actual C cache block: fingerprint only, private, HTML/unversioned/invalid URL revalidate; auth still precedes cache");}
'''
with tempfile.TemporaryDirectory() as d:
 p=Path(d);(p/'test.c').write_text(program);subprocess.run([shutil.which('gcc') or 'cc',str(p/'test.c'),'-o',str(p/'test')],check=True);subprocess.run([str(p/'test')],check=True)
