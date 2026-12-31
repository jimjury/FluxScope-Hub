"""Production legacy retirement against generated files; never touches a board."""
import ast,hashlib,json,os,re,struct,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
tree=ast.parse((ROOT/'tests/web_ota_memory_host.py').read_text(encoding='utf-8'))
common=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='COMMON' for t in n.targets))
common=common.replace('static int esp_ota_get_state_partition(const esp_partition_t *p,int *s){*s=0;return 0;}', 'static int host_state=ESP_OTA_IMG_VALID;\nstatic int esp_ota_get_state_partition(const esp_partition_t *p,int *s){*s=host_state;return 0;}')
common=common.replace('static int esp_spiffs_info(const char *label,size_t *total,size_t *used){*total=0x900000;*used=low_space?0x800000:0;return 0;}', 'static size_t host_used=5641978;\nstatic int esp_spiffs_info(const char *label,size_t *total,size_t *used){*total=8667281;*used=host_used;return 0;}')
common=common.replace('static FILE *read_handle;', 'static FILE *read_handle;static int inject_open,inject_read,inject_remove;')
common=common.replace('static FILE *host_open(const char *path,const char *mode){', 'static FILE *host_open(const char *path,const char *mode){if(inject_open){errno=EIO;return NULL;}')
common=common.replace('static size_t host_read(void *p,size_t n,size_t c,FILE *f){', 'static size_t host_read(void *p,size_t n,size_t c,FILE *f){if(inject_read){errno=EIO;return 0;}')
common+=r'''
static int inject_stat;
static int host_stat(const char *path,struct stat *value){if(inject_stat&&strstr(path,WWW "/b/")){errno=EIO;return -1;}return stat(path,value);}
#define stat(path,value) host_stat(path,value)
static int host_ferror(FILE *f){return inject_read||ferror(f);}
#define ferror host_ferror
static int host_unlink(const char *path){if(inject_remove){errno=EIO;return -1;}struct stat st;assert(!stat(path,&st));int r=unlink(path);if(!r)host_used-=st.st_size;return r;}
#define unlink host_unlink
'''
source=(ROOT/'firmware/main/web_ota.c').read_text(encoding='utf-8')
names=re.findall(r'"/([^"]+)"',re.search(r'required\[\].*?\{(.*?)\};',source,re.S)[1])
reserved=['b/retain.json','a/old.json','.private.json']
names+=reserved
data={n:(('public generated payload '+n+'\n')*80).encode() for n in names}
def bundle(items):
    archive=bytearray(b'FSWEB1\r\n'+struct.pack('>I',len(items)))
    for name,content in items.items():
        n=name.encode();archive+=struct.pack('>HI',len(n),len(content))+hashlib.sha256(content).digest()+n+content
    return archive
harness=r'''
int main(int argc,char **argv){
 assert(argc==3);FILE *input=fopen(argv[1],"rb");assert(input);fseek(input,0,SEEK_END);size_t bytes=ftell(input);rewind(input);uint8_t *data=malloc(bytes);assert(fread(data,1,bytes,input)==bytes);fclose(input);
 running.subtype=ESP_PARTITION_SUBTYPE_APP_OTA_1;target.subtype=ESP_PARTITION_SUBTYPE_APP_OTA_0;ready=true;strlcpy(root,WWW "/b",sizeof(root));
 archive_reader_t reader={.data=data,.size=bytes};assert(preflight(&reader)==ESP_OK);
 memset(&diag,0,sizeof(diag));diag_owner=xTaskGetCurrentTaskHandle();diag.available=true;uint8_t buffer[4096];
 const char *mode=argv[2];
 if(!strcmp(mode,"unready"))ready=false;
 if(!strcmp(mode,"wrong-root"))strlcpy(root,WWW,sizeof(root));
 if(!strcmp(mode,"wrong-running"))running.subtype=ESP_PARTITION_SUBTYPE_APP_OTA_0;
 if(!strcmp(mode,"pending"))host_state=ESP_OTA_IMG_PENDING_VERIFY;
 if(!strcmp(mode,"open-fault"))inject_open=1;
 if(!strcmp(mode,"read-fault"))inject_read=1;
 if(!strcmp(mode,"close-fault"))fail_read_close=1;
 if(!strcmp(mode,"hidden-close-fault"))hidden_close=1;
 if(!strcmp(mode,"remove-fault"))inject_remove=1;
 if(!strcmp(mode,"stat-fault"))inject_stat=1;
 esp_err_t result;
 if(!strcmp(mode,"pending")){
  diag_owner=NULL;strcpy(identity,"untouched");result=web_ota_prepare_memory("1.2.40","test",data,bytes,NULL);
  assert(result==ESP_ERR_INVALID_STATE&&!strcmp(identity,"untouched")&&!strcmp(diag.failed_stage,"preflight"));
 }else if(!strcmp(mode,"full")){
  assert((uint64_t)host_used+bytes+65536>(uint64_t)8667281*3/4);
  diag_owner=NULL;result=web_ota_prepare_memory("1.2.40","test",data,bytes,NULL);
  assert(result==ESP_OK&&diag.legacy_files_removed>=2&&files_ok(WWW "/a")&&!strcmp(identity,"1.2.40:test"));
 }else result=retire_legacy_duplicates(!strcmp(mode,"wrong-target")?'b':'a',&reader,buffer);
 bool fault=strstr(mode,"fault")!=NULL;
 if(fault)assert(result!=ESP_OK&&diag.failed&&diag.legacy_files_removed==0);
 else if(strcmp(mode,"pending"))assert(result==ESP_OK);
 if(!strcmp(mode,"normal")){assert(diag.legacy_files_removed==1&&diag.legacy_files_kept==4&&reader.pos==0);}
 else if(strcmp(mode,"full"))assert(diag.legacy_files_removed==0);
 inject_open=inject_read=inject_remove=fail_read_close=hidden_close=0;free(data);return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='flux-legacy-') as directory:
    work=Path(directory);inc=work/'include';inc.mkdir();(inc/'common.h').write_text(common)
    for name in ['esp_err.h','esp_ota_ops.h','esp_app_desc.h','esp_spiffs.h','nvs.h','esp_log.h','esp_timer.h','esp_heap_caps.h']:(inc/name).write_text('#include "common.h"\n')
    (inc/'freertos').mkdir()
    for name in ['FreeRTOS.h','task.h']:(inc/'freertos'/name).write_text('#include "common.h"\n')
    for name in ['web_ota_diag.h','web_ota.h']:(inc/name).write_bytes((ROOT/'firmware/main'/name).read_bytes())
    (inc/'mbedtls').mkdir()
    if os.name=='nt':(inc/'mbedtls/sha256.h').write_bytes((ROOT/'tests/ota_windows_sha.h').read_bytes())
    else:(inc/'mbedtls/sha256.h').write_text('#include "/usr/include/mbedtls/sha256.h"\n#include <mbedtls/version.h>\n#if MBEDTLS_VERSION_MAJOR < 3\n#define mbedtls_sha256_starts mbedtls_sha256_starts_ret\n#define mbedtls_sha256_update mbedtls_sha256_update_ret\n#define mbedtls_sha256_finish mbedtls_sha256_finish_ret\n#endif\n')
    www=work/'www';www.mkdir();(www/'a').mkdir();(www/'b').mkdir()
    public=source.replace('"/www','"'+www.as_posix()).replace('root[16]','root[512]').replace('base[16]','base[512]').replace('path[128]','path[512]').replace('path[160]','path[512]')
    # Existing full parser uses its SPIFFS flat enumeration shim only in the
    # pending guard test, which must reject before enumeration is reached.
    listing='static const char *host_files[]={'+','.join('"a/'+n+'"' for n in names+['rollback-sentinel','old.json'])+'};\n'
    listing+=r'''
typedef struct {size_t i;struct dirent entry;} host_dir_t;
static DIR *host_opendir(const char *path){return (DIR*)calloc(1,sizeof(host_dir_t));}
static struct dirent *host_readdir(DIR *d){host_dir_t *dir=(host_dir_t*)d;while(dir->i<sizeof(host_files)/sizeof(*host_files)){const char *name=host_files[dir->i++];char full[512];snprintf(full,sizeof(full),"%s/%s",WWW,name);if(access(full,F_OK)==0){strcpy(dir->entry.d_name,name);return &dir->entry;}}errno=0;return NULL;}
static int host_closedir(DIR *d){free(d);return 0;}
#define opendir host_opendir
#define readdir host_readdir
#define closedir host_closedir
'''
    (work/'test.c').write_text('#define WWW "'+www.as_posix()+'"\n#include "common.h"\n'+listing+public+'\n'+harness,encoding='utf-8')
    package=work/'archive.bin'
    exe=work/('test.exe' if os.name=='nt' else 'test')
    cc=json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))
    subprocess.run(cc+['-std=gnu11','-g','-UNDEBUG','-I'+str(inc),str(work/'test.c'),'-o',str(exe)]+(['-lbcrypt'] if os.name=='nt' else ['-lmbedcrypto']),check=True,timeout=180)
    def put(name,content):
        path=www/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
    modes=['normal','wrong-target','wrong-root','wrong-running','unready','pending','open-fault','read-fault','close-fault','hidden-close-fault','remove-fault','stat-fault','full']
    for mode in modes:
        # Reset only this generated fixture's contents, never a device/library.
        for path in www.rglob('*'):
            if path.is_file():path.unlink()
        current=dict(data)
        if mode=='full':
            current[names[0]]=b'generated large public web content A\n'*38000
            current[names[5]]=b'generated large public web content B\n'*38000
        package.write_bytes(bundle(current))
        for name,content in current.items():
            put('b/'+name,content);(www/'a'/name).parent.mkdir(parents=True,exist_ok=True)
        for name in reserved:put(name,current[name])
        put(names[0],current[names[0]])
        changed=bytes([current[names[1]][0]^1])+current[names[1]][1:]
        put(names[1],changed);put('b/'+names[1],changed)  # Both old copies agree, target differs.
        put(names[2],current[names[2]]);put('b/'+names[2],bytes([current[names[2]][0]^1])+current[names[2]][1:])
        put(names[3],current[names[3]]);(www/'b'/names[3]).unlink()
        put(names[4],b'changed-length')
        put('unlisted-user.bin',b'private fixture: preserve')
        put('a/rollback-sentinel',b'preserve before pending rejection')
        if mode=='full':put(names[5],current[names[5]])
        before={p.relative_to(www).as_posix():p.read_bytes() for p in www.rglob('*') if p.is_file()}
        subprocess.run([str(exe),str(package),mode],check=True,timeout=30)
        after={p.relative_to(www).as_posix():p.read_bytes() for p in www.rglob('*') if p.is_file()}
        expected=dict(before)
        if mode=='normal':del expected[names[0]]
        if mode=='full':
            for name in [names[0],names[5]]:del expected[name]
            expected={n:v for n,v in expected.items() if not n.startswith('a/')}
            expected.update({'a/'+n:v for n,v in current.items()})
        assert after==expected,mode+' changed a retained/active/unlisted file: '+str({'unexpected':sorted(set(after)-set(expected)),'missing':sorted(set(expected)-set(after)),'different':sorted(n for n in set(after)&set(expected) if after[n]!=expected[n])})
        print('PASS legacy retirement:',mode,flush=True)
print('PASS production legacy retirement: signed-target/active/root equality, protected state/slot, retained bytes and read/open/close/hidden-close/remove faults; generated host files only')
