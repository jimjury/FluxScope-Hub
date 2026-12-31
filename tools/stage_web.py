from pathlib import Path
import gzip, hashlib, re, shutil
root=Path(__file__).resolve().parents[1];out=root/'firmware/web_image'
from sync_resource_ui import sync
sync(check=True)
if out.exists():shutil.rmtree(out)
shutil.copytree(root/'web/portal',out)
shutil.copytree(root/'runtime/site',out/'fluxscope',ignore=shutil.ignore_patterns('__pycache__','.nojekyll'))
from inline_workbench import inline_entry
print('Board entry scripts delivered with HTML:',inline_entry(out/'fluxscope'))
# Fingerprint local JS/CSS references so updates bypass stale browser cache.
for html in out.rglob('*.html'):
    def version(m):
        ref=m.group(2);p=(out/ref.lstrip('/') if ref.startswith('/') else html.parent/ref)
        if p.is_file():
            return m.group(1)+ref+'?v='+hashlib.sha256(p.read_bytes()).hexdigest()[:12]+m.group(3)
        return m.group(0)
    html.write_text(re.sub(r'((?:src|href)=")((?:/|\./)[^"?]+\.(?:js|css|svg))(")',version,html.read_text(encoding='utf-8')),encoding='utf-8')
raw=0;wire=0
for p in list(out.rglob('*')):
    if not p.is_file():continue
    data=p.read_bytes();raw+=len(data);wire+=len(data)
    if p.suffix in ('.html','.css','.js','.svg','.json','.csv') and len(data)>256:
        z=gzip.compress(data,compresslevel=9,mtime=0)
        if len(z)<len(data):
            p.with_name(p.name+'.gz').write_bytes(z);wire+=len(z)-len(data)
print('Board web bundle raw bytes:',raw,'gzip capable transfer bytes:',wire)
