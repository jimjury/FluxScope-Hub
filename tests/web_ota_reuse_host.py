"""Exercise the actual inactive-slot reuse against generated, closed files."""
import ast, hashlib, json, os, re, struct, subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
tree=ast.parse((ROOT/'tests/web_ota_memory_host.py').read_text())
common=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='COMMON' for t in n.targets))
common=common.replace('static int esp_ota_get_state_partition(const esp_partition_t *p,int *s){*s=0;return 0;}','static int host_state=ESP_OTA_IMG_VALID;\nstatic int esp_ota_get_state_partition(const esp_partition_t *p,int *s){*s=host_state;return 0;}')
common=common.replace('static int esp_spiffs_gc(', 'static unsigned gc_count;\nstatic int esp_spiffs_gc(').replace('return fail_gc?-77:0;','gc_count++;return fail_gc?-77:0;')
common+=r"""
static int stat_fault;
static int host_ferror(FILE *f){return read_fault||ferror(f);}
#define ferror host_ferror
static int host_stat(const char *p,struct stat *s){if(stat_fault){errno=EIO;return -1;}return stat(p,s);}
#define stat(p,s) host_stat(p,s)
"""
common=common.replace('size_t got=fread(p,n,c,f);','if(read_fault){errno=EIO;return 0;}size_t got=fread(p,n,c,f);').replace('static size_t host_read(', 'static int read_fault;\nstatic size_t host_read(').replace('static int read_fault,stat_fault;', 'static int stat_fault;')
source=(ROOT/'firmware/main/web_ota.c').read_text()
names=re.findall(r'"/([^"]+)"',re.search(r'required\[\].*?\{(.*?)\};',source,re.S)[1])
harness=r'''
int main(int argc,char **argv){
 assert(argc==3);const char *mode=argv[2];FILE *file=fopen(argv[1],"rb");assert(file);fseek(file,0,SEEK_END);size_t n=ftell(file);rewind(file);uint8_t *data=malloc(n);assert(fread(data,1,n,file)==n);fclose(file);
 ready=true;strlcpy(root,WWW "/a",sizeof(root));strcpy(identity,"previous-valid");
 if(!strcmp(mode,"active"))target=running;
 if(!strcmp(mode,"read-fault"))read_fault=1;
 if(!strcmp(mode,"stat-fault"))stat_fault=1;
 if(!strcmp(mode,"legacy"))strlcpy(root,WWW,sizeof(root));
 if(!strcmp(mode,"pending"))host_state=ESP_OTA_IMG_PENDING_VERIFY;
 if(!strcmp(mode,"corrupt-input"))data[n-1]^=1;
 if(!strcmp(mode,"close-fault"))fail_read_close=1;
 if(!strcmp(mode,"commit-fault"))fail_commit=1;
 if(!strcmp(mode,"capacity"))low_space=1;
 if(!strcmp(mode,"directory-fault"))directory_fault=1;
 esp_err_t err=web_ota_prepare_memory("1.2.41","test",data,n,NULL);web_ota_diag_t d;web_ota_get_diagnostics(&d);
 bool reuse=!strcmp(mode,"equal");
 bool fail=!strcmp(mode,"active")||!strcmp(mode,"read-fault")||!strcmp(mode,"stat-fault")||!strcmp(mode,"pending")||!strcmp(mode,"corrupt-input")||!strcmp(mode,"close-fault")||!strcmp(mode,"commit-fault")||!strcmp(mode,"capacity")||!strcmp(mode,"directory-fault");
 assert((err!=ESP_OK)==fail);
 if(reuse){assert(d.slot_reused&&d.reused_files==sizeof(required)/sizeof(*required)&&d.reused_bytes>0&&d.files_written==0&&!gc_count&&!d.write_calls&&!strcmp(identity,"1.2.41:test"));}
 else if(fail){assert(!d.slot_reused&&gc_count==0&&!d.write_calls);}
 else {assert(!d.slot_reused&&gc_count>0&&d.files_written==sizeof(required)/sizeof(*required));}
 if(!strcmp(mode,"pending"))assert(!d.reuse_attempted&&!strcmp(identity,"previous-valid"));
 if(!strcmp(mode,"corrupt-input"))assert(!strcmp(d.failed_stage,"reuse-input-hash"));
 printf("PASS web reuse %s: gc=%u writes=%u reused=%u written=%u\n",mode,gc_count,d.write_calls,d.reused_files,d.files_written);
 free(data);return 0;
}
'''
with tempfile.TemporaryDirectory() as folder:
    work=Path(folder);inc=work/'include';inc.mkdir();(inc/'common.h').write_text(common)
    for n in ['esp_err.h','esp_ota_ops.h','esp_app_desc.h','esp_spiffs.h','nvs.h','esp_log.h','esp_timer.h','esp_heap_caps.h']:(inc/n).write_text('#include "common.h"\n')
    (inc/'freertos').mkdir()
    for n in ['FreeRTOS.h','task.h']:(inc/'freertos'/n).write_text('#include "common.h"\n')
    for n in ['web_ota.h','web_ota_diag.h']:(inc/n).write_bytes((ROOT/'firmware/main'/n).read_bytes())
    (inc/'mbedtls').mkdir();(inc/'mbedtls/sha256.h').write_text('#include "/usr/include/mbedtls/sha256.h"\n#include <mbedtls/version.h>\n#if MBEDTLS_VERSION_MAJOR < 3\n#define mbedtls_sha256_starts mbedtls_sha256_starts_ret\n#define mbedtls_sha256_update mbedtls_sha256_update_ret\n#define mbedtls_sha256_finish mbedtls_sha256_finish_ret\n#endif\n')
    if os.name=='nt':(inc/'mbedtls/sha256.h').write_bytes((ROOT/'tests/ota_windows_sha.h').read_bytes())
    www=work/'www';www.mkdir()
    source=source.replace('"/www','"'+www.as_posix()).replace('root[16]','root[512]').replace('base[16]','base[512]').replace('path[128]','path[512]').replace('path[160]','path[512]')
    listing='static const char *host_files[]={'+','.join('"b/'+n+'"' for n in names+['extra.bin'])+'};\n'
    listing+=r'''
static int directory_fault;
typedef struct {size_t i;struct dirent entry;} host_dir_t;
static DIR *host_opendir(const char *p){return (DIR*)calloc(1,sizeof(host_dir_t));}
static struct dirent *host_readdir(DIR *d){if(directory_fault){errno=EIO;return NULL;}host_dir_t *p=(host_dir_t*)d;while(p->i<sizeof(host_files)/sizeof(*host_files)){const char *n=host_files[p->i++];char path[512];snprintf(path,sizeof(path),"%s/%s",WWW,n);if(!access(path,F_OK)){strcpy(p->entry.d_name,n);return &p->entry;}}errno=0;return NULL;}
static int host_closedir(DIR *d){free(d);return 0;}
#define opendir host_opendir
#define readdir host_readdir
#define closedir host_closedir
'''
    (work/'test.c').write_text('#define WWW "'+www.as_posix()+'"\n#include "common.h"\n'+listing+source+'\n'+harness)
    exe=work/'test';subprocess.run(json.loads(os.environ.get('FLUX_TEST_CC','["gcc"]'))+['-std=gnu11','-g','-UNDEBUG']+([] if os.name=='nt' else ['-fsanitize=address,undefined'])+['-I'+str(inc),str(work/'test.c'),'-o',str(exe)]+(['-lbcrypt'] if os.name=='nt' else ['-lmbedcrypto']),check=True,timeout=180)
    contents={n:('generated signed target '+n+'\n').encode()*300 for n in names}
    archive=bytearray(b'FSWEB1\r\n'+struct.pack('>I',len(names)))
    for n,d in contents.items():
        name=n.encode();archive+=struct.pack('>HI',len(name),len(d))+hashlib.sha256(d).digest()+name+d
    package=work/'archive.bin';package.write_bytes(archive)
    for mode in ['equal','different','missing','extra','legacy','pending','corrupt-input','close-fault','commit-fault','capacity','directory-fault','active','read-fault','stat-fault']:
        for p in www.rglob('*'):
            if p.is_file():p.unlink()
        for slot in ['a','b']:
            for n,d in contents.items():
                p=www/slot/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(d)
        if mode=='different':(www/'b'/names[0]).write_bytes(b'X'+contents[names[0]][1:])
        if mode=='missing':(www/'b'/names[0]).unlink()
        if mode=='extra':(www/'b/extra.bin').write_bytes(b'preserve until fallback clear')
        before={p.relative_to(www).as_posix():p.read_bytes() for p in www.rglob('*') if p.is_file()}
        subprocess.run([str(exe),str(package),mode],check=True,timeout=30)
        after={p.relative_to(www).as_posix():p.read_bytes() for p in www.rglob('*') if p.is_file()}
        assert {n:v for n,v in before.items() if n.startswith('a/')}=={n:v for n,v in after.items() if n.startswith('a/')},mode
        if mode not in ['different','missing','extra','legacy']:assert before==after,mode
        else:assert {n[2:]:v for n,v in after.items() if n.startswith('b/')}==contents,mode
print('PASS exact-slot reuse: real hashes/closed files, no GC/write on equality; original fallback, failures and active bytes preserved')
