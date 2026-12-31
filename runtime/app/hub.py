"""Resolve independent resource origins, retaining FluxScope's original prediction engine."""
import hashlib,json,os,re,tempfile,urllib.request,urllib.error,copy,gzip,ssl,ipaddress
from pathlib import Path
from app.storage import ROOT,local,sha,write_json,catalog,archive
from app.contract import output_specs
GROUP={'model':'models','weight':'weights','data':'datasets'}
FIELDS={'model':('plugin_path',),'weight':('path','config','scaler'),'data':('path','scaler')}
MAX_FILE=512*1024**2
# This address is configured by the device firmware, not supplied by arbitrary UI requests.
HUB=os.environ.get('FLUXSCOPE_HUB_URL','http://192.168.10.1').rstrip('/')
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Redirect refused')
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
def hub_open(path):
    profile=os.environ.get('FLUXSCOPE_HUAWEI_PROFILE')
    if not profile:
        return OPENER.open(urllib.request.Request(HUB+path,headers={'Accept-Encoding':'gzip'} if path.startswith('/api/hub/resources') else {}),timeout=40)
    from urllib.parse import urlsplit
    p=json.loads(Path(profile).read_text(encoding='utf-8-sig'));u=urlsplit(p['url'])
    if p.get('protocol')!=1 or u.scheme!='https' or u.port!=8766 or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):
        raise ValueError('Invalid Huawei connection profile')
    ip=ipaddress.IPv4Address(u.hostname)
    token=p['token'];ca=p['ca_pem']
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',token) or 'PRIVATE KEY' in ca:raise ValueError('Invalid Huawei credentials')
    route=urlsplit(path)
    if route.path=='/api/hub/resources' and not route.scheme and not route.netloc and not route.fragment and len(route.query)<=2048:up='/api/resources'+('?' + route.query if route.query else '')
    elif path.startswith('/api/hub/blob?sha=') and re.fullmatch('[a-f0-9]{64}',path.split('=',1)[1]):up='/api/blobs/'+path.split('=',1)[1]
    else:raise ValueError('Unsupported resource route')
    ctx=ssl.create_default_context(cadata=ca)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    return opener.open(urllib.request.Request('https://'+str(ip)+':8766'+up,headers={'Authorization':'Bearer '+token,'Accept-Encoding':'gzip' if up.startswith('/api/resources') else 'identity'}),timeout=60)
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def signature(model):
    d={k:model[k] for k in ('architecture','adapter','features','outputs','output_factor','output_unit','output_name','options','task_profile') if k in model}
    if model.get('plugin_path') or model.get('files',{}).get('plugin_path'):
        d['plugin_sha256']=model.get('files',{}).get('plugin_path',{}).get('sha256') or sha(local(model['plugin_path']))
    return digest(d)
def remote_catalog():
    with hub_open('/api/hub/resources') as r:
        raw=gzip.GzipFile(fileobj=r).read(8*1024**2+1) if r.headers.get('Content-Encoding')=='gzip' else r.read(8*1024**2+1)
    if len(raw)>8*1024**2:raise ValueError('Cloud catalog too large')
    c=json.loads(raw)
    if not isinstance(c,dict) or any(not isinstance(c.get(k),list) for k in GROUP.values()):raise ValueError('Invalid cloud catalog')
    return c

def download(f):
    h=f['sha256'];n=f['size'];name=f['name']
    if not re.fullmatch('[0-9a-f]{64}',h) or type(n)!=int or not 0<=n<=MAX_FILE:raise ValueError('Invalid remote asset')
    # Preserve compound extensions; never use a server-supplied path.
    suffix=''.join(Path(name).suffixes)[-32:]
    if not re.fullmatch(r'(?:\.[A-Za-z0-9_-]+)*',suffix):suffix='.bin'
    rel='library/cloud-cache/'+h+suffix;dest=local(rel);dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.is_file() and dest.stat().st_size==n and sha(dest)==h:return rel
    fd,tmp=tempfile.mkstemp(dir=dest.parent,prefix='.partial-');count=0;check=hashlib.sha256()
    try:
        with os.fdopen(fd,'wb') as out, hub_open('/api/hub/blob?sha='+h) as src:
            while True:
                chunk=src.read(65536)
                if not chunk:break
                count+=len(chunk)
                if count>n:raise ValueError('Remote size mismatch')
                check.update(chunk);out.write(chunk)
        if count!=n or check.hexdigest()!=h:raise ValueError('Remote integrity check failed')
        os.replace(tmp,dest);return rel
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def resolve(spec):
    """Register a task's assets, independent of legacy temperature/condition auto-matching.
    Local source items remain untouched. Remote files are staged, checked, then catalog is committed.
    """
    c=catalog();cloud=remote_catalog() if any(spec[k]['source']=='cloud' for k in GROUP) else None
    picked={};provenance={}
    for role,group in GROUP.items():
        s=spec[role];source=s['source'];rid=s['id']
        if source not in ('local','cloud'):raise ValueError('Unknown resource source')
        row=next((x for x in (c if source=='local' else cloud)[group] if x['id']==rid),None)
        if row is None:raise ValueError('Resource not found: '+role)
        picked[role]=(copy.deepcopy(row),source)
        provenance[role]={'source':source,'id':rid,'version':row.get('version'),'name':row.get('name'),'original_id':row.get('original_id',rid)}
    m,ms=picked['model'];w,ws=picked['weight'];d,ds=picked['data']
    if d.get('kind')!='normalized':raise ValueError('Select processed data for prediction; raw view is separate')
    expected=signature(m)
    if ws=='cloud':actual=w.get('model_signature')
    else:
        linked=next((x for x in c['models'] if x['id']==w['model_id']),None)
        actual=signature(linked) if linked else None
    if not actual or expected!=actual:raise ValueError('Model and checkpoint declarations differ (architecture/features/outputs/adapter)')
    if m.get('task_profile',{}).get('id')=='soh' and (not w.get('experiment_id') or w['experiment_id']!=d.get('experiment_id')):
        raise ValueError('Select data and weights from the same experiment')
    if not set(m['features']).issubset(set(d.get('columns',[]))):
        # Existing UI allows manual column mapping; require enough columns before staging.
        if len(d.get('columns',[]))<len(m['features']):raise ValueError('Data has fewer columns than required model inputs')
    if any(s=='cloud' for _,s in picked.values()) and not spec.get('trust_cloud'):
        raise ValueError('Confirm trust in the selected cloud resources and model code')
    for role,(row,source) in picked.items():
        if source=='cloud':
            files=row.get('files',{})
            for field in FIELDS[role]:
                if field in files:
                    chosen=files[field]
                    if role=='data' and field=='path' and 'parquet' in files:
                        try:import pyarrow
                        except ImportError:pass
                        else:chosen=files['parquet']
                    row[field]=download(chosen);provenance[role][field+'_sha256']=chosen['sha256']
            if role!='model' and 'path' not in row:raise ValueError('Resource has no file')
            row['id']='cloud_'+row['id'];row['imported']=True;row['hub_origin']='cloud'
            row['name']='[云端] '+str(row.get('name',row['id']))
        else:
            for field in FIELDS[role]:
                if row.get(field):
                    path=local(row[field]);h=sha(path)
                    if field=='path' and role=='weight' and row.get('sha256') and h!=row['sha256']:raise ValueError('Local weight integrity mismatch')
                    provenance[role][field+'_sha256']=h
    # Reuse a deterministic pairing; mark as custom so original auto-selection never silently swaps the requested files.
    w['model_id']=m['id'];w['id']='mix_'+digest(provenance);w['collection']='混合资源 · '+w['id'][4:12];w['dataset']='custom';w['condition']='';w['temperature']='';w['imported']=True;w['hub_sources']=provenance
    if m.get('task_profile',{}).get('id')=='soh':
        w['dataset_id']=d['id'];w['sha256']=sha(local(w['path']));w['collection']='云端实验' if ws=='cloud' else w['collection']
    # Preserve local registration metadata; cloud rows are explicitly tagged during staging.
    for role,row in [('model',m),('weight',w),('data',d)]:
        group=GROUP[role];c[group]=[x for x in c[group] if x['id']!=row['id']]+[row]
    archive(ROOT/'config/catalog.json','hub_resolve');write_json(ROOT/'config/catalog.json',c)
    return {'model':m,'weight':w,'data':d,'sources':provenance,'catalog':c}

def heartbeat(state):
    if state not in ('idle','running','paused','completed','failed'):raise ValueError('Invalid status')
    body=json.dumps({'state':state,'session':'runtime'}).encode()
    req=urllib.request.Request(HUB+'/api/session/heartbeat',data=body,headers={'Content-Type':'application/json'},method='POST')
    with OPENER.open(req,timeout=1.5):pass
    return {'ok':True}
