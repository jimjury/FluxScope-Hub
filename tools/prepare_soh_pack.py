"""Private SOH deployment pack: original checkpoints, complete displays, original tests.

Never called by public HTTP. Original research folder is read-only.
"""
from pathlib import Path
import argparse,hashlib,json,shutil,sys,zipfile

HERE=Path(__file__).resolve().parent


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda:source.read(1048576),b''):h.update(block)
    return h.hexdigest()


def prepare(source,output,*,trusted=False):
    if not trusted:raise ValueError('Confirm trust in the supplied original checkpoints')
    import torch,pandas as pd
    torch.set_num_threads(1)
    sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE.parent/'runtime'))
    from export_sohuda import export
    from sd_catalogs import write_catalogs
    from app.experiments import validate
    source=Path(source).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Output exists; never replace an old resource pack')
    if output==source or source in output.parents:raise ValueError('Keep output outside the original experiment')
    root=output/'FluxScope_Ready';root.mkdir(parents=True);sd=output/'SD_Addition'/'fluxscope';sd.mkdir(parents=True)
    load=lambda path:json.loads(path.read_text(encoding='utf-8-sig'))
    catalog={'version':1,'models':[],'weights':[],'datasets':[]};resources=[];evidence=[];tables={}
    model={'id':'sohuda-fixed-v1','name':'CNN · SOHUDA / MK-MMD','adapter':'builtin','architecture':'SOHUDA',
           'features':['Avg_Capacity','Max_Capacity','v_low','v_high'],
           'outputs':[{'id':'SOH','label':'SOH','unit':'%','factor':100}],
           'task_profile':{'id':'soh','label':'SOH 估计','axis_origin':0,'warmup_control':False,'metrics':['RMSE','MAE','MAPE'],'state':'independent_rows'}}
    catalog['models']=[model]
    index=0
    def sd_file(path,kind,name,metadata):
        digest=sha(path);rid=kind+'-'+digest[:48];relative=('models/' if kind=='model' else 'datasets/')+rid+('.flux.json' if kind=='model' else '.json')
        dest=sd/relative;dest.parent.mkdir(exist_ok=True);shutil.copyfile(path,dest)
        if sha(dest)!=digest:raise ValueError('SD copy hash mismatch')
        item={'id':rid,'kind':kind,'name':name,'path':relative,'bytes':dest.stat().st_size,'sha256':digest,'metadata':metadata}
        if kind=='dataset':item['input_kind']='normalized'
        resources.append(item);return rid
    for folder in sorted(source.iterdir()):
        if folder.name[:2] not in ('05','06','07','08','09','10') or not (folder/'configs/catalog.json').exists():continue
        configs=load(folder/'configs/train.json')
        direction=folder.name[3:].replace('_to_',' → ').replace('_',' ')
        for run in load(folder/'configs/catalog.json')['runs']:
            index+=1;ident=f'soh-task-{index:03d}';cfg=configs[run['id']]
            display=run['task'].replace('_legacy_','_').replace('_to_',' → ').replace('_',' · ')
            before=sha(folder/run['checkpoint']);bind=load(folder/'records/bindings'/(run['id']+'.json'))
            if before!=bind['checkpoint_sha256']:raise ValueError('Original checkpoint changed: '+run['id'])
            target=folder/cfg['target']
            if sha(target)!=bind['binding']['inputs']['target']:raise ValueError('Original target changed')
            if target not in tables:tables[target]=pd.read_parquet(target)
            full=tables[target];pred=pd.read_parquet(folder/run['predictions'])
            if pred.duplicated(['num','Cycle']).any() or full.duplicated(['num','Cycle']).any():raise ValueError('Duplicate original keys')
            groups=[];positions={}
            for group,part in full.groupby('num',sort=True):
                sid=str(int(group));rows=[]
                for at,row in enumerate(part.sort_values('Cycle').to_dict('records')):
                    cycle=float(row['Cycle']);positions[(sid,cycle)]=(at,row)
                    rows.append({'key':cycle,'features':[float(row[f]) for f in model['features']],'truth':float(row['SOH']) if pd.notna(row.get('SOH')) else None})
                groups.append({'id':sid,'label':'片段 '+sid,'rows':rows})
            data=[];reference=[]
            for r in pred.to_dict('records'):
                sid=str(int(r['num']));cycle=float(r['Cycle']);at,row=positions[(sid,cycle)]
                data.append({'segment':sid,'Cycle':cycle,'display_index':at,**{f:float(row[f]) for f in model['features']},'SOH':float(r['true_SOH'])})
                reference.append({'group':sid,'sample_key':cycle,'display_row':at,'prediction':float(r['predicted_SOH']),'truth':float(r['true_SOH'])})
            profile={'id':'soh','group_column':'segment','key_column':'Cycle','display_column':'display_index'}
            packet={'format':'fluxscope.experiment.v1','experiment_id':ident,'name':display,'task_profile':profile,'features':model['features'],
                    'data':data,'display_groups':groups,'reference':reference,
                    'provenance':{'original_task':run['id'],'original_checkpoint_sha256':before,'original_predictions_sha256':sha(folder/run['predictions']),
                                  'scope':'original_test_samples','complete_display_rows':len(full),'inference_rows':len(pred),'method':'MK-MMD'}}
            validate(packet)
            dpath='library/experiments/'+ident+'.json';dest=root/dpath;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(packet,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
            wpath='library/weights/'+ident+'.flux.json';wfile=root/wpath
            manifest=export(folder/run['checkpoint'],wfile,trusted=True);manifest['experiment_id']=ident;manifest['task_profile']=model['task_profile']
            wfile.write_text(json.dumps(manifest,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
            original=output/'Original_Checkpoints'/(ident+'.pt');original.parent.mkdir(exist_ok=True);shutil.copyfile(folder/run['checkpoint'],original)
            if sha(original)!=before or sha(folder/run['checkpoint'])!=before:raise ValueError('Original checkpoint copy mismatch')
            dataset={'id':ident+'-data','name':display,'dataset':ident,'dataset_name':'SOH 跨材料迁移','condition':run['task'],'temperature':'',
                     'kind':'normalized','path':dpath,'columns':list(data[0]),'rows':len(data),'target':'SOH','target_factor':100,'time':'','warmup':0,
                     'task_profile':profile,'experiment_id':ident,'groups':[{'id':g['id'],'label':g['label']} for g in groups]}
            weight={'id':ident+'-weight','model_id':model['id'],'name':display,'collection':direction,'path':wpath,'sha256':sha(wfile),
                    'dataset':ident,'dataset_id':dataset['id'],'experiment_id':ident,'condition':run['task'],'temperature':'','warmup':0}
            catalog['weights'].append(weight);catalog['datasets'].append(dataset)
            sd_file(dest,'dataset',display+' · 数据',{'task_profile':'soh','experiment_id':ident,'role':'experiment','dataset_name':direction,'target':'SOH','target_factor':100})
            sd_file(wfile,'model',display+' · CNN',{'task_profile':'soh','experiment_id':ident,'collection':direction,'model_name':model['name']})
            evidence.append({'experiment_id':ident,'task':run['id'],'original_checkpoint_sha256':before,'browser_weight_sha256':weight['sha256'],
                             'data_sha256':sha(dest),'inference_rows':len(data),'complete_display_rows':len(full),'groups':len(groups)})
            print('Prepared',index,run['id'],flush=True)
    if index!=330:raise ValueError('Expected exactly 330 formal tasks, found '+str(index))
    (root/'config').mkdir();(root/'config/catalog.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding='utf-8')
    write_catalogs(sd,resources)
    # A mergeable addition, never a replacement of an existing SOC root manifest.
    (sd/'manifest.json').rename(sd/'manifest-soh-addition.json')
    (output/'VALIDATION.json').write_text(json.dumps({'prepared_tasks':index,'models':len(catalog['models']),'weights':index,'datasets':index,'source_modified':False,'assets':evidence,'inference_validation':'separate; preparation is not a model-equivalence claim'},ensure_ascii=False,indent=2),encoding='utf-8')
    with zipfile.ZipFile(output/'FluxScope_SOH_Private_Import.zip','w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for f in root.rglob('*'):
            if f.is_file():z.write(f,f.relative_to(root).as_posix())
        for f in (output/'Original_Checkpoints').glob('*.pt'):
            z.write(f,'reference/original_checkpoints/'+f.name)
    return {'tasks':index,'output':str(output),'private':True}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--source',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--trusted-checkpoints',action='store_true');a=parser.parse_args();print(json.dumps(prepare(a.source,a.output,trusted=a.trusted_checkpoints),ensure_ascii=False))
