"""Read only the reviewed publication directory for authenticated upload."""
import base64
import hashlib
import json
from pathlib import Path
import sys
sys.stdout.reconfigure(encoding='utf-8')
root=Path(__file__).resolve().parents[1]/'publish/FluxScope'
if len(sys.argv)==1:
    rows=[]
    for p in root.rglob('*'):
        if p.is_file() and '.git' not in p.relative_to(root).parts and '__pycache__' not in p.parts:
            content=p.read_text(encoding='utf-8')
            rows.append(dict(path=p.relative_to(root).as_posix(),chars=len(content),bytes=p.stat().st_size,
                             sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
    print(json.dumps(rows,ensure_ascii=False))
else:
    relative=base64.b64decode(sys.argv[1]).decode('utf-8')
    p=(root/relative).resolve()
    if root.resolve() not in p.parents:raise ValueError('Path outside publication')
    text=p.read_text(encoding='utf-8')
    start=int(sys.argv[2]);count=int(sys.argv[3])
    print(json.dumps(dict(path=relative,start=start,total=len(text),content=text[start:start+count]),ensure_ascii=False))
