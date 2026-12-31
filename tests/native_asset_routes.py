"""All native HTML script/style dependencies must be served by the real HTTP handler."""
from pathlib import Path
from html.parser import HTMLParser
import hashlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import socket

ROOT=Path(__file__).resolve().parents[1]

class Dependencies(HTMLParser):
    def __init__(self):super().__init__();self.paths=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='script' and a.get('src'):self.paths.append(a['src'])
        if tag=='link' and a.get('rel')=='stylesheet':self.paths.append(a['href'])

with tempfile.TemporaryDirectory(prefix='flux-native-assets-') as tmp:
    root=Path(tmp)
    for directory in ('app','web'):
        shutil.copytree(ROOT/'runtime'/directory,root/directory,ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copy2(ROOT/'runtime/main.py',root/'main.py')
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    with (root/'server.log').open('w',encoding='utf-8') as log:
        process=subprocess.Popen([sys.executable,'-B',str(root/'main.py'),'serve','--no-browser','--port',str(port)],cwd=root,stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            origin=f'http://127.0.0.1:{port}'
            for _ in range(100):
                try:
                    with urllib.request.urlopen(origin+'/',timeout=1) as r:html=r.read().decode();break
                except OSError:
                    if process.poll() is not None:raise RuntimeError((root/'server.log').read_text(encoding='utf-8'))
                    time.sleep(.1)
            else:raise AssertionError('Native service failed to start')
            parser=Dependencies();parser.feed(html)
            assert '/resource-catalog.js' in parser.paths
            for path in parser.paths:
                with urllib.request.urlopen(origin+path,timeout=5) as response:
                    assert response.status==200,path
                    raw=response.read();expected=(root/'web'/path.lstrip('/')).read_bytes()
                    assert hashlib.sha256(raw).digest()==hashlib.sha256(expected).digest(),path
            print('PASS: real native HTTP serves',len(parser.paths),'HTML script/style dependencies')
        finally:process.terminate();process.wait(timeout=15)
