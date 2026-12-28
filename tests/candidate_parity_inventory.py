"""Audit every official V1.2.32 product blob; no user data or network needed.

The manifest was read from GitHub's official immutable tag tree. The local
ancestor is accepted only when its raw Git blob matches every manifest entry.
This proves source retention, not browser usability or physical-device behavior.
"""
from pathlib import Path
import hashlib,json,subprocess

ROOT=Path(__file__).resolve().parents[1]
BASE=json.loads((ROOT/'tests/fixtures/v1232-product-blobs.json').read_text(encoding='utf-8'))
OUT=ROOT/'reports/v1233-parity';OUT.mkdir(exist_ok=True,parents=True)
def blob(raw):
    return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def normalized(raw):
    return raw if b'\0' in raw else raw.replace(b'\r\n',b'\n')
def git_show(path):
    for ref in (BASE['commit'],BASE['verified_equivalent_ancestor']):
        result=subprocess.run(['git','show',ref+':'+path],cwd=ROOT,capture_output=True)
        if result.returncode==0:return result.stdout
    raise AssertionError('Official baseline blob unavailable locally: '+path)

rows=[]
for name,expected in BASE['files'].items():
    original=git_show(name)
    assert blob(original)==expected,'Local baseline disagrees with official tag: '+name
    path=ROOT/name
    assert path.is_file(),'Missing original product file: '+name
    current=path.read_bytes()
    assert current or not original,'Original product file emptied: '+name
    status='UNCHANGED' if normalized(current)==normalized(original) else 'REVIEW_REQUIRED'
    rows.append({'path':name,'official_blob':expected,'current_blob':blob(current),'status':status})
counts={s:sum(r['status']==s for r in rows) for s in ('UNCHANGED','REVIEW_REQUIRED')}
report={'baseline':BASE['tag'],'commit':BASE['commit'],'verified_product_files':len(rows),'missing':[],
        'counts':counts,'scope':'Source inventory only. Changed files require review and functional tests; unchanged source does not establish mobile entry reachability.','files':rows}
(OUT/'source-inventory.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS official V1.2.32 source inventory:',len(rows),'files, no missing/empty originals,',counts)
for row in rows:
    if row['status']=='REVIEW_REQUIRED':print('REVIEW',row['path'])
