"""Verify full USB candidate images without changing signed OTA tag policy or stable indexes."""
import argparse,hashlib,json,struct
from pathlib import Path
import ota_package
from firmware_release import verify_images

def package(dist,version,commit,tag,public=''):
    if tag not in (f'hub-fw-{version}-rc.1',f'hub-fw-{version}-rc.2'):raise ValueError('candidate tag mismatch')
    # The existing validator requires an official/legacy OTA tag; it is deliberately unchanged.
    ota_package.validate_identity(version,commit,'hub-fw-'+version)
    dist=Path(dist);files={}
    if public:
        files=verify_images(dist,version,commit,public)
    else:
        for profile in ('ncm','rndis'):
            name=f'FluxScope-Hub-{profile}.bin';full=(dist/name).read_bytes();app=(dist/f'FluxScope-Hub-{profile}-ota.bin').read_bytes()
            if not (0x620000<len(full)<=0x1000000 and full[0]==0xe9 and 0<len(app)<=0x300000 and app[0]==0xe9 and full[0x20000:0x20000+len(app)]==app):raise ValueError('invalid merged image: '+name)
            if struct.unpack_from('<I',app,32)[0]!=0xabcd5432:raise ValueError('missing app descriptor')
            string=lambda offset:app[offset:offset+32].split(b'\0',1)[0].decode('ascii')
            if string(48)!=version or string(80)!='fluxscope_hub' or commit.encode() not in app or b'OTA_DISABLED_NO_TRUST_KEY' not in app:raise ValueError('app identity/trust mismatch')
            files[name]={'size':len(full),'sha256':hashlib.sha256(full).hexdigest()}
        if (dist/'FluxScope-Hub-ncm-ota.bin').read_bytes()==(dist/'FluxScope-Hub-rndis-ota.bin').read_bytes():raise ValueError('identical USB profiles')
    ota_package.inspect_bundle((dist/'FluxScope-Hub-web.bin').read_bytes())
    info={'schema':1,'component':'esp32','version':version,'channel':'candidate','tag':tag,'commit':commit,'installation':'full-usb-only','files':files}
    (dist/'candidate-manifest.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
    checksums=''.join(value['sha256']+'  '+name+'\n' for name,value in files.items())
    manifest=dist/'candidate-manifest.json';checksums+=hashlib.sha256(manifest.read_bytes()).hexdigest()+'  '+manifest.name+'\n'
    (dist/'SHA256SUMS.txt').write_text(checksums,encoding='ascii')
    print('PASS: paired USB images, unchanged partition offsets, application version/commit/trust, web bundle hashes; USB-only candidate metadata')
    return info

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('dist');p.add_argument('version');p.add_argument('commit');p.add_argument('tag');p.add_argument('--public',default='');a=p.parse_args();package(a.dist,a.version,a.commit,a.tag,a.public)
