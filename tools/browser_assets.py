"""Local, opt-in preparation of browser-compatible GRU variants. Never run from public HTTP."""
import argparse,base64,hashlib,json,math,os,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'cloud'))
from catalog_store import digest,signature
REV=1
def eligible(model):
    return model.get('architecture') in ('GRU','SOHUDA') and model.get('adapter','builtin')=='builtin' and not model.get('plugin_path') and not model.get('files',{}).get('plugin_path')
def identity(model,weight,source):
    return digest({'rev':REV,'model':signature(model),'source':source,'warmup':weight.get('warmup',0)})
def cache_path(runtime,model,weight,source):
    return Path(runtime)/'library'/'hub_browser'/ (identity(model,weight,source)+'.flux.json')
def hash_file(p):
    h=hashlib.sha256()
    with p.open('rb') as stream:
        for block in iter(lambda:stream.read(1048576),b''):h.update(block)
    return h.hexdigest()
def lookup(runtime,model,weight,source):
    if not eligible(model):return None,'BROWSER_UNSUPPORTED'
    original=(Path(runtime)/weight.get('path','')).resolve()
    if original.name.endswith('.flux.json') and (Path(runtime)/'library').resolve() in original.parents and original.is_file():
        try:
            value=json.loads(original.read_text(encoding='utf-8'))
            expected={'GRU':'fluxscope.gru.fp32.v1','SOHUDA':'fluxscope.sohuda.fp32.v1'}[model['architecture']]
            if value.get('format')==expected and value.get('features')==model.get('features') and hash_file(original)==source:
                return original,'BROWSER_READY'
        except (OSError,ValueError):pass
    p=cache_path(runtime,model,weight,source)
    try:
        m=json.loads(p.with_suffix('.meta.json').read_text(encoding='utf-8'))
        if m['key']!=p.name or m['sha256']!=hash_file(p):return None,'BROWSER_CACHE_INVALID'
        return p,'BROWSER_READY'
    except (OSError,ValueError,KeyError):return None,'BROWSER_NOT_PREPARED'
def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.browser-')
    try:
        with os.fdopen(fd,'wb') as out:out.write(data)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
def convert(runtime,model,weight,source,allow_trusted_legacy=False):
    import torch
    sys.path.insert(0,str(ROOT/'runtime'))
    from app.adapters import state_dict,torch_load
    from app.contract import input_columns,output_specs
    from models.network import Network
    if not eligible(model):raise ValueError('BROWSER_UNSUPPORTED')
    path=(runtime/weight['path']).resolve()
    if (runtime/'library').resolve() not in path.parents or not path.is_file() or path.stat().st_size>128*1024**2:raise ValueError('BROWSER_SOURCE')
    if hash_file(path)!=source:raise ValueError('BROWSER_SOURCE_HASH')
    if model.get('architecture')=='SOHUDA':
        if not allow_trusted_legacy:raise ValueError('BROWSER_TRUST_REQUIRED')
        from export_sohuda import export
        dest=cache_path(runtime,model,weight,source)
        export(path,dest,trusted=True)
        atomic(dest.with_suffix('.meta.json'),json.dumps({'key':dest.name,'sha256':hash_file(dest)}).encode())
        return dest
    features=input_columns(model,{})
    outputs=output_specs(model);warmup=weight.get('warmup',0)
    if type(warmup) is not int or warmup<0:raise ValueError('BROWSER_WARMUP')
    if path.name.lower().endswith('.flux.json'):
        ck=torch_load(path) # JSON only, not pickle
    elif path.suffix.lower() in ('.pt','.pth','.ckpt'):
        try:ck=torch.load(path,map_location='cpu',weights_only=True)
        except Exception:
            if not allow_trusted_legacy:raise ValueError('BROWSER_TRUST_REQUIRED') from None
            ck=torch_load(path)
    else:raise ValueError('BROWSER_FORMAT')
    w=state_dict(ck)
    hidden=w['rnn.weight_hh_l0'].shape[1];projection=w['proj.0.weight'].shape[0];bottleneck=w['norm.0.weight'].shape[0];head=w['head.0.weight'].shape[0]
    if not 1<=hidden<=1024 or any(not 1<=x<=4096 for x in (projection,bottleneck,head,len(features),len(outputs))):raise ValueError('BROWSER_DIMENSIONS')
    net=Network(len(features),hidden,bottleneck,'GRU',len(outputs),projection,head).eval()
    expected=net.state_dict()
    if set(w)!=set(expected) or any(not isinstance(w[k],torch.Tensor) or w[k].dtype!=torch.float32 or w[k].shape!=expected[k].shape or not bool(torch.isfinite(w[k]).all()) for k in expected):raise ValueError('BROWSER_TENSOR_CONTRACT')
    net.load_state_dict(w,strict=True)
    # Export exactly the normalized-input model. Never guess scaler semantics.
    value={'format':'fluxscope.gru.fp32.v1','architecture':'GRU','features':features,'outputs':outputs,'warmup':warmup,'scaler':None,'tensors':{k:{'shape':list(v.shape),'data':base64.b64encode(v.detach().cpu().numpy().astype('<f4').tobytes()).decode('ascii')} for k,v in w.items()}}
    raw=json.dumps(value,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
    if len(raw)>128*1024**2:raise ValueError('BROWSER_SIZE')
    if hash_file(path)!=source:raise ValueError('BROWSER_SOURCE_CHANGED')
    dest=cache_path(runtime,model,weight,source);atomic(dest,raw)
    atomic(dest.with_suffix('.meta.json'),json.dumps({'key':dest.name,'sha256':hashlib.sha256(raw).hexdigest()}).encode())
    return dest
def prepare(runtime,allow_trusted_legacy=False):
    import torch
    torch.set_num_threads(1)
    runtime=Path(runtime).resolve();catalog=json.loads((runtime/'config/catalog.json').read_text(encoding='utf-8-sig'))
    models={m['id']:m for m in catalog['models']};summary={}
    for i,w in enumerate(catalog['weights']):
        if w.get('hub_origin')=='cloud' or w.get('hub_sources'):continue
        m=models.get(w.get('model_id'),{})
        try:
            if not eligible(m):raise ValueError('BROWSER_UNSUPPORTED')
            p=(runtime/w['path']).resolve()
            if (runtime/'library').resolve() not in p.parents or not p.is_file() or p.stat().st_size>128*1024**2:raise ValueError('BROWSER_SOURCE')
            source=hash_file(p)
            if w.get('sha256') and w['sha256']!=source:raise ValueError('BROWSER_SOURCE_HASH')
            ready,_=lookup(runtime,m,w,source)
            if not ready:convert(runtime,m,w,source,allow_trusted_legacy)
            status='BROWSER_READY'
        except Exception as e:
            status=str(e) if isinstance(e,ValueError) and str(e).startswith('BROWSER_') and len(str(e))<100 else 'BROWSER_CONVERSION_'+type(e).__name__
        summary[status]=summary.get(status,0)+1
        print('浏览器模型',i+1,'/',len(catalog['weights']),status,flush=True)
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    return summary
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--runtime',type=Path,default=ROOT/'runtime');p.add_argument('--trusted-legacy',action='store_true');a=p.parse_args()
    prepare(a.runtime,a.trusted_legacy)
