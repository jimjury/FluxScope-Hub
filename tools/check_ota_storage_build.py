"""Fail if the OTA storage adapters or checked erase source missed a real build."""
from pathlib import Path
import argparse,hashlib,json,re,struct

def verify(build,public_key,commit=None):
    elf=(build/'fluxscope_hub.elf').read_bytes()
    assert elf[:6]==b'\x7fELF\x01\x01','Expected little-endian ELF32'
    shoff=struct.unpack_from('<I',elf,32)[0]
    size,count=struct.unpack_from('<HH',elf,46)
    sections=[struct.unpack_from('<10I',elf,shoff+i*size) for i in range(count)]
    defined=set()
    for section in sections:
        if section[1]!=2:continue
        strings=sections[section[6]];names=elf[strings[4]:strings[4]+strings[5]]
        for offset in range(section[4],section[4]+section[5],section[9]):
            name,value,length,info,other,index=struct.unpack_from('<IIIBBH',elf,offset)
            if index and name<len(names):defined.add(names[name:names.index(b'\0',name)].decode('ascii'))
    wanted={'__wrap_'+n for n in ['SPIFFS_open','SPIFFS_write','SPIFFS_read','SPIFFS_close','SPIFFS_fflush','SPIFFS_remove','SPIFFS_gc','SPIFFS_info','esp_partition_write','esp_partition_erase_range']}
    assert wanted<=defined,'Missing linked OTA adapters: '+str(sorted(wanted-defined))
    assert 'spiffs_erase_block' in defined
    checked=list(build.rglob('spiffs_nucleus_checked.c'));assert len(checked)==1
    checked_text=checked[0].read_text()
    guard='res = SPIFFS_HAL_ERASE(fs, addr, SPIFFS_CFG_PHYS_ERASE_SZ(fs));\n    SPIFFS_CHECK_RES(res);'
    assert guard in checked_text,'HAL erase error guard missing'
    rules=[line for line in (build/'build.ninja').read_text().splitlines() if line.startswith('build ')]
    assert any('spiffs_nucleus_checked.c.' in line for line in rules)
    assert not any(re.search(r'spiffs_nucleus[.]c[.](obj|o)(?: |:)',line) for line in rules),'Unchecked SDK nucleus also compiled'
    assert public_key.strip() in elf,'Actual OTA trust public key not embedded'
    if commit:assert commit.encode('ascii') in elf,'Build commit mismatch'
    app=(build/'fluxscope_hub.bin').read_bytes();assert 0<len(app)<=0x300000
    web=(build/'web.bin').read_bytes();assert len(web)==0x900000
    return {'build':build.name,'app_bytes':len(app),'app_sha256':hashlib.sha256(app).hexdigest(),'web_bytes':len(web),'web_sha256':hashlib.sha256(web).hexdigest(),'ota_adapters':len(wanted),'checked_erase':True,'public_key_sha256':hashlib.sha256(public_key.strip()).hexdigest(),'commit':commit}

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('build',type=Path);parser.add_argument('--public-key',type=Path,default=Path(__file__).resolve().parents[1]/'firmware/main/ota_trust.pem');parser.add_argument('--commit')
    args=parser.parse_args();print(json.dumps(verify(args.build,args.public_key.read_bytes(),args.commit),indent=2))
