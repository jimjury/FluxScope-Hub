"""Read-only OTA mirror of published firmware bytes. Device verifies the signature."""
import argparse,json,os,re,tempfile,urllib.request
from pathlib import Path
import ota_package as ota
ROOT=Path(__file__).resolve().parents[1]
INDEX='https://raw.githubusercontent.com/jimjury/FluxScope-Hub/esp32-ota-stable/firmware-release.txt'
BASE='https://github.com/jimjury/FluxScope-Hub/releases/download/'
FILES={'ota-manifest.json':8192,'ota-manifest.sig':128,**{v:ota.MAX_WEB if k=='web' else ota.MAX_APP for k,v in ota.ASSETS.items()}}
# Public verification key extracted from the already published V1.2.3 signed
# application. The private key is never present in the mirror or manager.
PUBLIC_KEY=b"""-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEp4s9Hl4x4wKxhDp2xl+jT1DlZlXK
MyLRM9BRAerHOEcQN1LdI/UD9JoIpckT8WUeq18ql8IVE75frUmGVjHFpQ==
-----END PUBLIC KEY-----
"""
TAG=re.compile(r'(?:hub|huawei)-fw-(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')
def tag_version(tag,channel=None):
    if not TAG.fullmatch(tag):raise ValueError('OTA_MIRROR_TAG')
    if channel is not None and tag.split('-fw-',1)[0]!=channel:raise ValueError('OTA_MIRROR_CHANNEL')
    return tuple(map(int,tag.split('-fw-',1)[1].split('.')))
def verify_signature(raw,sig,public_key=PUBLIC_KEY):
    try:
        from cryptography.hazmat.primitives import hashes,serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except ImportError:
        # Minimal Ubuntu controller uses its existing OpenSSL. Verification is
        # still mandatory; missing executable or bad signature fails closed.
        import subprocess
        with tempfile.TemporaryDirectory(prefix='fluxscope-verify-') as work:
            work=Path(work);(work/'public.pem').write_bytes(public_key);(work/'manifest.json').write_bytes(raw);(work/'signature.der').write_bytes(sig)
            subprocess.run(['openssl','dgst','-sha256','-verify',str(work/'public.pem'),'-signature',str(work/'signature.der'),str(work/'manifest.json')],check=True,capture_output=True,timeout=20)
    else:serialization.load_pem_public_key(public_key).verify(sig,raw,ec.ECDSA(hashes.SHA256()))
def inspect_local(root,public_key=PUBLIC_KEY,channel=None):
    root=Path(root).resolve();pointer=root/'firmware-release.txt'
    if pointer.is_symlink() or not 0<pointer.stat().st_size<=63:raise ValueError('OTA_INDEX_INVALID')
    tag=pointer.read_text('ascii');tag_version(tag,channel);folder=root/tag
    if folder.is_symlink() or not folder.resolve().is_relative_to(root):raise ValueError('OTA_PATH_UNSAFE')
    for name,limit in FILES.items():
        path=folder/name
        if path.is_symlink() or not 0<path.stat().st_size<=limit:raise ValueError('OTA_FILE_INVALID')
    raw=(folder/'ota-manifest.json').read_bytes();m=json.loads(raw)
    if m!=ota.manifest(folder,tag.split('-fw-',1)[1],m['commit'],tag):raise ValueError('OTA_PAYLOAD_MISMATCH')
    verify_signature(raw,(folder/'ota-manifest.sig').read_bytes(),public_key)
    return tag
def read_remote(url,limit):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'FluxScope-OTA-Mirror'}),timeout=30) as r:
        if not r.geturl().startswith('https://'):raise ValueError('OTA_MIRROR_TLS')
        data=r.read(limit+1)
    if not 0<len(data)<=limit:raise ValueError('OTA_MIRROR_SIZE')
    return data
def sync(root,reader=read_remote,public_key=PUBLIC_KEY,progress=None,channel='hub'):
    if channel not in ('hub','huawei'):raise ValueError('OTA_MIRROR_CHANNEL')
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    index=INDEX if channel=='hub' else INDEX.replace('/esp32-ota-stable/','/huawei-esp32-ota-stable/')
    tag=reader(index,63).decode('ascii');version=tag_version(tag,channel)
    if not tag.startswith(channel+'-fw-'):raise ValueError('OTA_MIRROR_CHANNEL')
    pointer=root/'firmware-release.txt'
    if pointer.is_file() and version<tag_version(pointer.read_text('ascii'),channel):raise ValueError('OTA_MIRROR_DOWNGRADE')
    with tempfile.TemporaryDirectory(dir=root,prefix='.stage-') as work:
        stage=Path(work)
        for index,(name,limit) in enumerate(FILES.items()):
            if progress:progress(f'下载镜像文件 {index+1}/{len(FILES)}：{name}')
            (stage/name).write_bytes(reader(BASE+tag+'/'+name,limit))
        if progress:progress('验证镜像签名和 SHA256')
        m=json.loads((stage/'ota-manifest.json').read_bytes())
        if m!=ota.manifest(stage,tag.split('-fw-',1)[1],m['commit'],tag):raise ValueError('OTA_MIRROR_MANIFEST_HASH')
        sig=(stage/'ota-manifest.sig').read_bytes()
        if not 8<=len(sig)<=128 or sig[0]!=0x30:raise ValueError('OTA_MIRROR_SIGNATURE_FORMAT')
        verify_signature((stage/'ota-manifest.json').read_bytes(),sig,public_key)
        # The device independently verifies the same signature and hashes.
        if progress:progress('提交已验证镜像')
        final=root/tag
        if final.exists():
            if any((final/n).read_bytes()!=(stage/n).read_bytes() for n in FILES):raise ValueError('OTA_MIRROR_IMMUTABLE')
        else:
            candidate=stage/".complete";candidate.mkdir()
            for name in FILES:os.replace(stage/name,candidate/name)
            os.rename(candidate,final)
        fd,tmp=tempfile.mkstemp(dir=root,prefix='.index-')
        try:
            with os.fdopen(fd,'w',encoding='ascii',newline='') as f:f.write(tag)
            os.replace(tmp,pointer)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)
    return tag
def response(root,path):
    """No URL based fetching, directory listing, credentials or arbitrary paths."""
    root=Path(root).resolve()
    if path=='/api/ota/firmware-release.txt':
        p=root/'firmware-release.txt'
        try:tag=p.read_text('ascii');tag_version(tag);return tag.encode('ascii')
        except (OSError,ValueError):return None
    match=re.fullmatch(r'/api/ota/((?:hub|huawei)-fw-[0-9]+\.[0-9]+\.[0-9]+)/([A-Za-z0-9_.-]+)',path)
    if not match or match[2] not in FILES:return None
    try:
        tag_version(match[1]);p=root/match[1]/match[2]
        if p.is_symlink() or p.parent.is_symlink() or not p.resolve().is_relative_to(root):return None
        if not 0<p.stat().st_size<=FILES[match[2]]:return None
        return p.read_bytes()
    except (OSError,ValueError):return None
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=ROOT/'private'/'ota-mirror');a=p.parse_args()
    print('OTA 镜像已同步：'+sync(a.root))
