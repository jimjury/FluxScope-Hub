"""Private, content-addressed FluxScope resource catalog; never loads model code."""
import hashlib,json,os,re,shutil,tempfile,zipfile
from pathlib import Path,PurePosixPath
MAX_FILE=512*1024**2
MAX_TOTAL=2*1024**3
ROLES={'model':'models','weight':'weights','data':'datasets'}
FIELDS={'model':('plugin_path',),'weight':('path','config','scaler'),'data':('path','scaler')}
DROP={'source','source_path','local_path','original_path'}
def canonical(o):return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def digest(o):return hashlib.sha256(canonical(o)).hexdigest()
def sanitized(o):
    if isinstance(o,dict):return {k:sanitized(v) for k,v in o.items() if k not in DROP}
    if isinstance(o,list):return [sanitized(v) for v in o]
    return o

def signature(model):
    keys=('architecture','adapter','features','outputs','output_factor','output_unit','output_name','options','task_profile')
    d={k:model[k] for k in keys if k in model}
    if model.get('plugin_path') or model.get('files',{}).get('plugin_path'):
        f=model.get('files',{}).get('plugin_path',{})
        d['plugin_sha256']=f.get('sha256') or model.get('plugin_sha256')
    return digest(d)

def save_blob(stream,root,expected=None):
    root=Path(root);blob=root/'blobs';blob.mkdir(parents=True,exist_ok=True)
    h=hashlib.sha256();n=0
    fd,tmp=tempfile.mkstemp(dir=blob,prefix='.part-')
    try:
        with os.fdopen(fd,'wb') as f:
            while True:
                b=stream.read(1024*1024)
                if not b:break
                n+=len(b)
                if n>MAX_FILE:raise ValueError('File exceeds 512 MiB')
                h.update(b);f.write(b)
        sha=h.hexdigest()
        if expected and expected.lower()!=sha:raise ValueError('SHA256 mismatch')
        dest=blob/sha
        if not dest.exists():os.replace(tmp,dest)
        return {'sha256':sha,'size':n}
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def read_catalog(root):
    p=Path(root)/'catalog.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {k:[] for k in ROLES.values()}

def write_catalog(root,c):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=root,prefix='.catalog-')
    try:
        with os.fdopen(fd,'wb') as f:f.write(canonical(c))
        os.replace(tmp,root/'catalog.json')
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def ingest_zip(source,root):
    """Import SOC_View zip on a private server; only catalog-referenced library files."""
    with zipfile.ZipFile(source) as z:
        infos=z.infolist()
        if len(infos)>20000 or sum(x.file_size for x in infos)>MAX_TOTAL:raise ValueError('Archive exceeds limits')
        indexes=[x.filename for x in infos if x.filename.endswith('/config/catalog.json') or x.filename=='config/catalog.json']
        if len(indexes)!=1:raise ValueError('Expected one config/catalog.json')
        prefix=indexes[0][:-len('config/catalog.json')]
        raw=json.loads(z.read(indexes[0]));c=read_catalog(root);result={k:[] for k in ROLES.values()};models={};files={}
        def asset(path,expected=None):
            if not isinstance(path,str) or '\\' in path:raise ValueError('Invalid library path')
            p=PurePosixPath(path)
            if p.is_absolute() or '..' in p.parts or not p.parts or p.parts[0]!='library':raise ValueError('Only library files are allowed')
            if path not in files:
                info=z.getinfo(prefix+path)
                if info.file_size>MAX_FILE:raise ValueError('Large file')
                with z.open(info) as s:files[path]={**save_blob(s,root,expected),'name':p.name}
            if expected and files[path]['sha256']!=expected:raise ValueError('Declared weight hash mismatch')
            return files[path]
        for role,group in ROLES.items():
            seen=set()
            for old in raw.get(group,[]):
                if old['id'] in seen:raise ValueError('Duplicate resource id')
                seen.add(old['id']);item=sanitized(old);item['files']={}
                for k in FIELDS[role]:
                    if item.get(k):item['files'][k]=asset(item[k],item.get('sha256') if role=='weight' and k=='path' else None)
                    item.pop(k,None)
                if role=='model':item['signature']=signature(item);models[old['id']]=item
                if role=='weight':
                    if old['model_id'] not in models:raise ValueError('Weight without model')
                    item['model_signature']=models[old['model_id']]['signature']
                item['original_id']=old['id'];item['id']=digest(item);item['version']=item['id'][:12]
                result[group].append(item)
        # Merge immutable versions, not destructive replacement.
        for group,items in result.items():
            by={x['id']:x for x in c.get(group,[])};by.update({x['id']:x for x in items});c[group]=list(by.values())
        write_catalog(root,c)
        return {k:len(v) for k,v in result.items()}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--store',default='store');a=p.parse_args()
    print(ingest_zip(a.archive,a.store))
