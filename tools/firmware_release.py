"""Validate the exact merged USB and OTA images and create independent release metadata."""
import argparse
import hashlib
import json
import re
import struct
from pathlib import Path
import ota_package as ota

def verify_images(dist, version, commit, public):
    dist=Path(dist)
    public=Path(public).read_bytes().strip() if public is not None else None
    if public is not None and not public.startswith(b'-----BEGIN PUBLIC KEY-----'):
        raise ValueError('missing public key')
    files={}
    for profile in ('rndis','ncm'):
        name=f'FluxScope-Hub-{profile}.bin'
        full=(dist/name).read_bytes()
        app=(dist/ota.ASSETS[profile]).read_bytes()
        if not (0x620000 < len(full) <= 0x1000000 and full[0]==0xe9):
            raise ValueError('invalid full USB image: '+name)
        if not (0 < len(app) <= 0x300000 and app[0]==0xe9 and full[0x20000:0x20000+len(app)]==app):
            raise ValueError('merged USB image does not contain the matching app: '+name)
        if struct.unpack_from('<I',app,32)[0]!=0xabcd5432:
            raise ValueError('missing ESP application descriptor')
        def string(offset):
            return app[offset:offset+32].split(b'\0',1)[0].decode('ascii')
        if string(48)!=version or string(80)!='fluxscope_hub':
            raise ValueError('app identity mismatch')
        if (public is not None and public not in app) or commit.encode() not in app:
            raise ValueError('device trust key or build identity mismatch')
        files[name]={'size':len(full),'sha256':hashlib.sha256(full).hexdigest()}
    if (dist/ota.ASSETS['rndis']).read_bytes()==(dist/ota.ASSETS['ncm']).read_bytes():
        raise ValueError('USB profile builds identical')
    return files

def main():
    p=argparse.ArgumentParser()
    p.add_argument('dist',type=Path);p.add_argument('version');p.add_argument('commit');p.add_argument('public');p.add_argument('--channel',choices=['hub','huawei'],default='hub')
    a=p.parse_args()
    tag=a.channel+'-fw-'+a.version
    ota.validate_identity(a.version,a.commit,tag)
    files=verify_images(a.dist,a.version,a.commit,a.public)
    info=ota.verify(a.dist,a.public)
    if (info['version'],info['commit'],info['tag'])!=(a.version,a.commit,tag):
        raise ValueError('signed manifest identity mismatch')
    (a.dist/'firmware-usb-manifest.json').write_text(json.dumps({
        'schema':1,'component':'esp32','version':a.version,'commit':a.commit,'tag':tag,'files':files
    },indent=2)+'\n',encoding='utf-8')
    print('PASS: USB image layout, matching OTA apps, app identity, public key, signed web and application hashes')

if __name__=='__main__':main()
