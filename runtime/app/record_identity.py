"""Versioned data identity survives a view-only import; archive-byte SHA remains separate.

The content projection retains run identity, execution data, original model,
resource identities and every saved sample. Presentation/runtime/import flags
are excluded. Numbers use IEEE754 binary64 in both Python and JavaScript.
"""
import hashlib
import math
import struct
from app.workflow import FIELDS,DECLARATION

FORMAT='fluxscope.record-content.v1'
EXECUTION=tuple(k for k in FIELDS if k not in ('threads','device','speed','validation_only'))


def projection(record):
    request=record.get('request') or {};model=request.get('model') or {}
    resources=(record.get('manifest') or {}).get('resources',[])
    primary=(model.get('outputs') or [{'id':'prediction'}])[0]['id']
    def equal(a,b):
        if type(a) in (int,float) and type(b) in (int,float):return a==b
        if type(a) is not type(b):return False
        if isinstance(a,dict):return a.keys()==b.keys() and all(equal(a[k],b[k]) for k in a)
        if isinstance(a,list):return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
        return a==b
    def point(p):
        outputs=p.get('outputs');single=isinstance(outputs,dict) and len(model.get('outputs') or [primary])==1 and list(outputs)==[primary]
        if single and isinstance(outputs[primary],dict) and all(k in p and equal(p[k],v) for k,v in outputs[primary].items()):return {k:v for k,v in p.items() if k!='outputs'}
        return p
    return {'format':FORMAT,'id':record['id'],'status':record['status'],
            'request':{k:request[k] for k in EXECUTION if k in request},
            'model':{k:model[k] for k in ('id','name',*DECLARATION) if k in model},
            'resources':[{k:r[k] for k in ('role','id','name','sha256','declaration','metadata') if k in r} for r in resources],
            'points':[point(p) for p in record['points']]}


def digest(record):
    h=hashlib.sha256();h.update((FORMAT+'\n').encode())
    def value(v,depth=0):
        if depth>40:raise ValueError('Record content depth exceeds limit')
        if v is None:h.update(b'N')
        elif type(v) is bool:h.update(b'T' if v else b'F')
        elif type(v) in (int,float):
            number=float(v)
            if not math.isfinite(number):raise ValueError('Invalid record number')
            h.update(b'D'+struct.pack('<d',0.0 if number==0 else number))
        elif isinstance(v,str):
            raw=v.encode('utf-8');h.update(b'S'+struct.pack('<I',len(raw)));h.update(raw)
        elif isinstance(v,list):
            h.update(b'A'+struct.pack('<I',len(v)))
            for item in v:value(item,depth+1)
        elif isinstance(v,dict):
            h.update(b'O'+struct.pack('<I',len(v)))
            for k in sorted(v):
                if not isinstance(k,str):raise ValueError('Invalid record key')
                value(k,depth+1);value(v[k],depth+1)
        else:raise ValueError('Invalid record content type')
    value(projection(record));return h.hexdigest()
