"""Content identities and immutable per-run provenance; no model execution."""
import hashlib,json,re,time
from pathlib import Path
FIELDS=('model_id','weight_id','dataset_id','mapping','targets','target_column','target_factor','input_kind','time_column','axis_column','sample_interval','warmup','max_points','group_selection','threads','device','speed','format','capture_only','validation_only')
DECLARATION=('architecture','adapter','features','outputs','output_factor','output_name','output_unit','task_profile','feature_units','options')
def intent(body):
    return hashlib.sha256(json.dumps({k:body[k] for k in (*FIELDS,'scaler_path','trusted_model','python') if k in body},sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def validate_submission(body):
    value=body.get('submission_id')
    if value is not None and (not isinstance(value,str) or not re.fullmatch('[a-f0-9]{32}',value)):raise ValueError('Invalid submission identity')
    return value
def resource_bindings(catalog,body,local,sha):
    result=[]
    for group,role in [('models','model'),('weights','weight'),('datasets','dataset')]:
        row=next((r for r in catalog[group] if r['id']==body.get(role+'_id')),None)
        if not row:raise ValueError('Missing registered '+role)
        value={'role':role,'id':row['id'],'name':row.get('name',row['id']),'source':'local','sha256':sha(local(row['path'])) if row.get('path') else None}
        if role=='model':value['declaration']={k:row[k] for k in DECLARATION if k in row}
        if role=='dataset':value['metadata']={k:row[k] for k in ('dataset','temperature','condition','kind','column_units','experiment_id','task_profile') if k in row}
        if role=='weight' and row.get('sha256') and value['sha256']!=row['sha256']:raise ValueError('Registered weight content changed')
        result.append(value)
    if result[1]['id'] and next(r for r in catalog['weights'] if r['id']==result[1]['id'])['model_id']!=body['model_id']:raise ValueError('Model and weight differ')
    if body.get('input_kind')=='raw' and body.get('scaler_path'):
        path=local(body['scaler_path']);weight=next(r for r in catalog['weights'] if r['id']==body['weight_id'])
        if body['scaler_path']!=weight.get('scaler'):raise ValueError('Choose the registered training scaler')
        result.append({'role':'scaler','id':weight['id']+'/scaler','name':path.name,'sha256':sha(path),'source':'local'})
    return result

def verify_bindings(expected,actual):
    if not isinstance(expected,list):raise ValueError('Invalid resource identities')
    for value in expected:
        found=next((r for r in actual if r['role']==value.get('role') and r['id']==value.get('id')),None)
        if not found or value.get('sha256') and found['sha256']!=value['sha256'] or value.get('declaration') and value['declaration']!=found.get('declaration') or value.get('metadata') is not None and value['metadata']!=found.get('metadata'):raise ValueError('Resource changed; select and validate the original resources again')

def check(catalog,body,local,sha):
    import math
    resources=resource_bindings(catalog,body,local,sha)
    model=next(v for v in catalog['models'] if v['id']==body['model_id']);data=next(v for v in catalog['datasets'] if v['id']==body['dataset_id']);weight=next(v for v in catalog['weights'] if v['id']==body['weight_id'])
    kind=body.get('input_kind','normalized')
    if kind not in ('raw','normalized') or data.get('kind') in ('raw','normalized') and data['kind']!=kind:raise ValueError('Raw/processed input kind mismatch')
    columns=[body.get('mapping',{}).get(f,f) for f in model['features']]
    if len(set(columns))!=len(columns) or data.get('columns') and any(c not in data['columns'] for c in columns):raise ValueError('Input column mapping is incompatible')
    for feature,column in zip(model['features'],columns):
        expected=model.get('feature_units',{}).get(feature);actual=data.get('column_units',{}).get(column)
        if expected and actual and str(expected).strip()!=str(actual).strip():raise ValueError('Input unit mismatch: '+feature)
    if model.get('task_profile',{}).get('id')=='soh' and (not weight.get('experiment_id') or weight['experiment_id']!=data.get('experiment_id')):raise ValueError('Select resources from the same experiment')
    if type(body.get('warmup',0)) is not int or body.get('warmup',0)<0:raise ValueError('Invalid warmup')
    interval=body.get('sample_interval',1)
    if type(interval) not in (int,float) or not math.isfinite(interval) or interval<=0:raise ValueError('Invalid sample interval')
    if body.get('resource_bindings'):verify_bindings(body['resource_bindings'],resources)
    return {'compatible':True,'resources':resources}
def manifest(run_id,body,resources,environment):
    return {'format':'fluxscope.run.v1','run_id':run_id,'submission_id':body.get('submission_id'),'created_at':time.time(),'plan':body.get('plan_ref'),'project':body.get('project_ref'),'batch':body.get('batch_ref'),'alias':body.get('weight_alias_ref'),'validation':body.get('admission_ref'),'purpose':'reference_validation' if body.get('validation_only') else 'prediction','resources':resources,'execution':{k:body[k] for k in FIELDS if k in body},'environment':environment,'integrity':'resources_verified_at_submission'}

def validate_import(record):
    import math
    if not isinstance(record,dict) or not re.fullmatch(r'RUN_[A-Za-z0-9_-]{1,96}',str(record.get('id',''))) or not isinstance(record.get('request',{}).get('model'),dict) or not isinstance(record.get('points'),list) or len(record['points'])>1000000:raise ValueError('Invalid result archive')
    if record.get('status') not in ('completed','stopped','failed','interrupted'):raise ValueError('Only terminal results can be imported')
    model=record['request']['model'];names=model.get('features')
    if not isinstance(names,list) or not 1<=len(names)<=512 or any(not isinstance(v,str) or not v or len(v)>128 for v in names) or len(set(names))!=len(names):raise ValueError('Invalid model input declaration')
    from app.contract import output_specs
    output_specs(model)
    seen=set()
    for p in record['points']:
        if not isinstance(p,dict) or type(p.get('row')) is not int or p['row']<0 or not isinstance(p.get('features'),list) or len(p['features'])!=len(names) or any(type(v) not in (int,float) or not math.isfinite(v) for v in p['features']):raise ValueError('Invalid result point')
        outputs=p.get('outputs',{'prediction':p})
        if not isinstance(outputs,dict):raise ValueError('Invalid result outputs')
        for output in outputs.values():
            if not isinstance(output,dict):raise ValueError('Invalid output point')
            for field in ('prediction','truth','error'):
                value=output.get(field)
                if value is not None and (type(value) not in (int,float) or not math.isfinite(value)):raise ValueError('Invalid result number')
        key=(str(p.get('group','')),str(p.get('sample_key',p['row'])))
        if key in seen:raise ValueError('Duplicate result sample')
        seen.add(key)
    # Imports are view-only: never persist executable paths, interpreter, or trust flags.
    record['request']={k:v for k,v in record['request'].items() if k in (*FIELDS,'model')}
    record['request']['model']={k:v for k,v in model.items() if k in ('id','name',*DECLARATION)}
    record['request']['imported_result']=True
    if not isinstance(record.get('runtime',{}),dict):raise ValueError('Invalid result runtime')
    record['runtime']={k:v for k,v in record.get('runtime',{}).items() if k not in ('python','pid','root','cwd','settings','token','authorization')}
    return record

def write_import_csv(folder,record):
    """Retain the existing CSV download action for view-only imported archives."""
    import csv
    from app.contract import output_specs
    model=record['request']['model'];specs=output_specs(model)
    columns=[(k,lambda p,k=k:p.get(k)) for k in ('row','time','prediction','truth','error','is_scored','inference_ms','group','sample_key','display_row')]
    for spec in specs:
        for field in ('prediction','truth','error'):
            columns.append((spec['id']+'.'+field,lambda p,key=spec['id'],field=field:p.get('outputs',{}).get(key,p if key==specs[0]['id'] else {}).get(field)))
    for i,name in enumerate(model['features']):columns.append(('input.'+str(i+1)+'.'+name,lambda p,i=i:p['features'][i]))
    def cell(v):return "'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v
    with (folder/'predictions.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.writer(stream);writer.writerow([name for name,_ in columns])
        for point in record['points']:writer.writerow([cell(get(point)) for _,get in columns])
