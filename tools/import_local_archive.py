"""Import the user's original SOC_View assets without replacing existing files or running models."""
import hashlib,json,shutil,sys,tempfile,zipfile
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parents[1]/'runtime'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def main(archive):
 with zipfile.ZipFile(archive) as z:
  entries=z.infolist()
  if len(entries)>20000 or sum(x.file_size for x in entries)>2*1024**3:raise ValueError('Archive exceeds limits')
  ids=[x.filename for x in entries if x.filename.endswith('/config/catalog.json') or x.filename=='config/catalog.json']
  if len(ids)!=1:raise ValueError('Expected one catalog')
  prefix=ids[0][:-len('config/catalog.json')];raw=json.loads(z.read(ids[0]));current=json.loads((ROOT/'config/catalog.json').read_text(encoding='utf8'));files={}
  for group,keys in [('models',('plugin_path',)),('weights',('path','config','scaler')),('datasets',('path','scaler'))]:
   existing={x['id']:x for x in current.get(group,[])}
   for row in raw.get(group,[]):
    clean={k:v for k,v in row.items() if k not in ('source','source_path','original_path','local_path')}
    for field in keys:
     value=clean.get(field)
     if not value:continue
     path=PurePosixPath(value)
     if path.is_absolute() or '..' in path.parts or '\\' in value or path.parts[0]!='library':raise ValueError('Unsafe path')
     files[value]=row.get('sha256') if field=='path' and group=='weights' else files.get(value)
    if row['id'] in existing:
     old={k:v for k,v in existing[row['id']].items() if k not in ('source','source_path','original_path','local_path')}
     if old!=clean:raise ValueError('Catalog conflict: '+row['id']+'; existing entry not overwritten')
    else:existing[row['id']]=clean
   current[group]=list(existing.values())
  with tempfile.TemporaryDirectory(prefix='asset-import-',dir=ROOT) as tmp:
   for value,expected in files.items():
    dest=ROOT/value;info=z.getinfo(prefix+value)
    if info.file_size>512*1024**2:raise ValueError('File too large')
    target=Path(tmp)/value;target.parent.mkdir(parents=True,exist_ok=True)
    with z.open(info) as inp,target.open('wb') as out:shutil.copyfileobj(inp,out)
    h=sha(target)
    if expected and h!=expected:raise ValueError('Weight hash mismatch')
    if dest.exists() and sha(dest)!=h:raise ValueError('File conflict: '+value)
   # Stage first; catalog is updated only after all files pass.
   for value in files:
    dest=ROOT/value
    if not dest.exists():dest.parent.mkdir(parents=True,exist_ok=True);shutil.move(str(Path(tmp)/value),dest)
  from datetime import datetime
  cfg=ROOT/'config/catalog.json';archive_dir=ROOT/'Archive'/('import_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));archive_dir.mkdir(parents=True);shutil.copy2(cfg,archive_dir/'catalog.json');tmp=cfg.with_suffix('.tmp');tmp.write_text(json.dumps(current,ensure_ascii=False,indent=2),encoding='utf8');tmp.replace(cfg)
  print('Imported:',{g:len(current[g]) for g in ('models','weights','datasets')})
if __name__=='__main__':
 if len(sys.argv)!=2:raise SystemExit('Usage: python tools/import_local_archive.py SOC_View.zip')
 main(sys.argv[1])
