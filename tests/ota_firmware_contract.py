"""Static hardware-contract checks for the ESP32-S3 OTA layout and web filesystem."""
import csv
import re
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import ota_package as ota

def read(path):
    return (ROOT/path).read_text(encoding='utf-8')

def main():
    web=read('firmware/main/web_ota.c')
    config=read('firmware/sdkconfig.defaults')
    partitions=read('firmware/partitions.csv')
    ota_c=read('firmware/main/ota.c')
    main_c=read('firmware/main/main.c')
    build=read('tools/build_firmware.sh')
    release=read('.github/workflows/publish-hub.yml')

    required_block=re.search(r'static const char \*required\[\]\s*=\s*\{(.*?)\};',web,re.S)
    assert required_block,'embedded web required-file list missing'
    embedded=set(re.findall(r'"([^"]+)"',required_block.group(1)))
    expected={'/'+name for name in ota.REQUIRED}
    assert embedded==expected,{'missing':sorted(expected-embedded),'extra':sorted(embedded-expected)}

    m=re.search(r'CONFIG_SPIFFS_OBJ_NAME_LEN=(\d+)',config)
    assert m,'SPIFFS object name length must be explicit'
    name_limit=int(m.group(1))-1
    longest=max(3+len(name) for name in ota.REQUIRED) # "/a/" or "/b/" prefix
    assert longest<=name_limit,(longest,name_limit)
    assert 'format_if_mount_failed=false' in main_c,'OTA boot must never auto-format the active web partition'

    rows={}
    for row in csv.reader(line for line in partitions.splitlines() if line.strip() and not line.lstrip().startswith('#')):
        name,kind,subtype,offset,size=row
        rows[name]=(kind,subtype,int(offset,0),int(size,0))
    for name,subtype in [('ota_0','ota_0'),('ota_1','ota_1')]:
        assert rows[name][0:2]==('app',subtype)
        assert rows[name][3]>=0x300000
    assert rows['ota_1'][2]==rows['ota_0'][2]+rows['ota_0'][3]
    assert rows['web'][0:2]==('data','spiffs') and rows['web'][3]==0x900000
    assert rows['web'][2]+rows['web'][3]<=0x1000000
    assert rows['otadata'][0:2]==('data','ota')
    assert 'CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y' in read('firmware/sdkconfig.defaults')

    sig=ota_c.index('signature_ok(buffer,ctx.received,sig,sc.received)')
    parse=ota_c.index('parse_release(buffer,ctx.received,release)',sig)
    assert sig<parse
    assert 'strcmp(hex,release.sha256)' in ota_c
    app=read('firmware/main/app_ota.c')
    assert app.index('hash_memory(data,size,digest,cancelled)')<app.index('esp_ota_begin(target,size,&handle)')
    assert ota_c.index('free(package);',ota_c.index('app_ota_prepare_memory'))<ota_c.index('if(!enter_commit())')
    assert 'MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT' in app and 'esp_ota_abort(handle)' in app
    assert 'strcmp(hex,s_web_sha)' in ota_c
    assert 'esp_ota_end(handle)' in ota_c and 'esp_ota_set_boot_partition(target)' in ota_c
    assert 'esp_ota_mark_app_invalid_rollback_and_reboot()' in web
    assert 'slot(esp_ota_get_next_update_partition(NULL))' in web
    assert re.search(r'const esp_partition_t\s*\*\s*(\w+)\s*=\s*esp_ota_get_running_partition\(\)\s*;\s*char\s+\w+\s*=\s*slot\(\1\)',web), 'boot must select web slot from the actual running app partition'
    assert 'esp_ota_mark_app_valid_cancel_rollback()' in ota_c

    assert 'OTA_DISABLED_NO_TRUST_KEY' in build
    assert 'FLUXSCOPE_OTA_PUBLIC_KEY_PEM' in build
    assert 'secrets.FLUXSCOPE_OTA_SIGNING_KEY_PEM' in release
    assert 'vars.FLUXSCOPE_OTA_PUBLIC_KEY_PEM' in release
    assert 'test -n "$OTA_PRIVATE" && test -n "$OTA_PUBLIC"' in release
    assert 'flux_ota_confirm_pending()' in main_c
    assert 'if(ret==ESP_OK&&home)flux_ota_confirm_pending()' in main_c
    print(f'PASS: OTA firmware contract; {len(embedded)} required web assets, SPIFFS name limit {name_limit}, dual 3MiB OTA slots, 9MiB web partition, rollback and fail-closed signing')

if __name__=='__main__':main()
