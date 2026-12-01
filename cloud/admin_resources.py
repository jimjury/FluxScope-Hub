from pathlib import Path
import re
from catalog_store import ROLES,FIELDS,read_catalog,write_catalog,signature,digest,sanitized

def register(root,body):
 role=body.get('role');record=sanitized(body.get('metadata',{}));files=body.get('files',{})
 if role not in ROLES or not isinstance(record,dict) or not isinstance(files,dict):raise ValueError('Invalid resource')
 if not isinstance(record.get('name'),str) or not record['name'].strip():raise ValueError('Name is required')
 if set(files)-set(FIELDS[role]):raise ValueError('Unexpected file field')
 record={k:v for k,v in record.items() if k not in ('files','signature','model_signature','original_id','version','id') and k not in FIELDS[role]};record['files']={}
 for key,f in files.items():
  h=f['sha256'];name=f['name'];size=f['size']
  if not re.fullmatch('[0-9a-f]{64}',h) or not isinstance(name,str) or Path(name).name!=name or '\\' in name:raise ValueError('Invalid file')
  p=Path(root)/'blobs'/h
  if not p.is_file() or p.stat().st_size!=size:raise ValueError('File not uploaded')
  record['files'][key]={'sha256':h,'size':size,'name':name}
 c=read_catalog(root)
 if role=='model':
  f=record.get('features');o=record.get('outputs');adapter=record.get('adapter','builtin')
  if not isinstance(f,list) or not f or len(set(f))!=len(f) or not all(isinstance(x,str) and x for x in f):raise ValueError('Declare ordered unique features')
  if not isinstance(o,list) or not o or not all(isinstance(x,dict) and x.get('id') for x in o):raise ValueError('Declare output schema')
  if adapter not in ('builtin','python','onnx','torchscript'):raise ValueError('Invalid adapter')
  if adapter=='python' and 'plugin_path' not in files:raise ValueError('Python adapter file required')
  record['adapter']=adapter;record['signature']=signature(record)
 elif role=='weight':
  m=next((x for x in c['models'] if x['id']==record.get('model_id')),None)
  if not m or 'path' not in files:raise ValueError('Select cloud model ID and weight file')
  record.update(model_signature=m['signature'],sha256=record['files']['path']['sha256'],warmup=int(record.get('warmup',0)),collection=record.get('collection','云端资源'),dataset=record.get('dataset','custom'),condition=record.get('condition',''),temperature=record.get('temperature',''))
  if record['warmup']<0:raise ValueError('Invalid warmup')
 else:
  if 'path' not in files or record.get('kind') not in ('raw','normalized') or not isinstance(record.get('columns'),list) or not record['columns']:raise ValueError('Data needs path, raw/normalized kind and columns')
  record['rows']=int(record.get('rows',0));record['dataset']=record.get('dataset','custom');record['temperature']=record.get('temperature','');record['condition']=record.get('condition','')
  if record['rows']<1:raise ValueError('Declare actual row count')
 record['original_id']=body['metadata'].get('id') or record['name'];record['id']=digest(record);record['version']=record['id'][:12];group=ROLES[role];c[group]=[x for x in c[group] if x['id']!=record['id']]+[record];write_catalog(root,c);return record
