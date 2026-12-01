"""Extract a real share package and forbid reads to original experiment/app files."""
import json
from pathlib import Path
import subprocess
import sys
import textwrap
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.storage import uid, write_json


def main():
    package = sorted((ROOT / 'packages').glob('*.zip'))[-1]
    dest = ROOT / 'ad_hoc' / ('PORTABILITY_' + uid())
    dest.mkdir(parents=True)
    with zipfile.ZipFile(str(package)) as z:
        for name in z.namelist():
            p = (dest / name).resolve()
            assert dest.resolve() in p.parents
        z.extractall(str(dest))
        names = z.namelist()
    moved = dest / 'FluxScope'
    runner = moved / 'portability_runner.py'
    source_projects = [str(ROOT.parent), str(ROOT.parents[1] / 'SOC_CrossDataset1_to_LG')]
    code = """
import json,os,pathlib,sys
root=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(root))
forbidden=FORBIDDEN
blocked=[]
def audit(event,args):
    if event!='open' or not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
    p=os.path.normcase(os.path.abspath(os.fsdecode(args[0])))
    current=os.path.normcase(str(root))
    if p==current or p.startswith(current+os.sep):return
    for prefix in forbidden:
        prefix=os.path.normcase(prefix)
        if p==prefix or p.startswith(prefix+os.sep):
            blocked.append(p)
            raise PermissionError('Original project access blocked: '+p)
sys.addaudithook(audit)
from app.storage import catalog,write_json,snapshot
from app.worker import run
c=catalog()
w=next(w for w in c['weights'] if w['collection'] in ['Panasonic · final8','Panasonic · Bottleneck-level'] and w['temperature']=='-10' and w['condition']=='UDDS')
m=next(m for m in c['models'] if m['id']==w['model_id'])
d=next(d for d in c['datasets'] if d['id']=='first/-10/UDDS/raw')
out=root/'runs/RUN_PORTABILITY'
out.mkdir(parents=True)
req=dict(model=m,weight_path=w['path'],weight_sha256=w['sha256'],data_path=d['path'],
    mapping={f:f for f in m['features']},input_kind='raw',scaler_path=d['scaler'],
    target_column='SOC',target_factor=100,time_column='Step_Runtime_sec',warmup=31,
    max_points=256,device='cpu',threads=1)
write_json(out/'request.json',req)
write_json(out/'control.json',dict(speed='max',paused=False,stop=False))
snapshot(out/'snapshot')
run(out/'request.json')
s=json.loads((out/'summary.json').read_text(encoding='utf-8'))
assert s['processed']==256 and s['scored']==225 and s['status']=='completed'
write_json(root/'PORTABILITY_RESULT.json',dict(status='PASS',blocked_original_reads=blocked,
    processed=s['processed'],RMSE=s['RMSE'],MAE=s['MAE'],moved_root=str(root)))
"""
    runner.write_text(textwrap.dedent(code).replace('FORBIDDEN', repr(source_projects)), encoding='utf-8')
    result = subprocess.run([sys.executable, '-u', '-B', str(runner)], cwd=str(moved),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
    if result.returncode:
        print(result.stdout.decode(errors='replace'))
        print(result.stderr.decode(errors='replace'))
        raise AssertionError('Portable copy failed')
    value = json.loads((moved / 'PORTABILITY_RESULT.json').read_text(encoding='utf-8'))
    value.update(package=str(package), package_bytes=package.stat().st_size, zip_files=len(names),
                 excluded_history=not any('/runs/' in n or '/Archive/' in n or '/ad_hoc/' in n for n in names),
                 excluded_unregistered_fixture_uploads=not any('/library/imported/' in n for n in names))
    assert value['excluded_history'] and value['excluded_unregistered_fixture_uploads']
    write_json(ROOT / 'reports/PORTABILITY_VALIDATION.json', value)
    print(json.dumps(value, ensure_ascii=True))


if __name__ == '__main__':
    main()
