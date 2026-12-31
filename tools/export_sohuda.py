"""Opt-in export of a trusted portable SOHUDA checkpoint; no training or fitting."""
from pathlib import Path
import argparse,base64,hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1]


def export(checkpoint, destination, *, trusted=False):
    if not trusted:
        raise ValueError('Original PyTorch checkpoint requires explicit trusted-source confirmation')
    import torch
    sys.path.insert(0,str(ROOT/'runtime'))
    from app.adapters import torch_load,state_dict
    from models.sohuda import SOHUDA,transform_spec,FEATURES
    path=Path(checkpoint);ck=torch_load(path);cfg=ck['config'];weights=state_dict(ck)
    if ck.get('feature_columns')!=FEATURES:
        raise ValueError('Original feature order differs from registered SOHUDA contract')
    net=SOHUDA(cfg['width'],cfg['depth'],cfg.get('dropout',0.))
    net.load_state_dict(weights,strict=True)
    tensors={}
    for key,value in weights.items():
        if key.endswith('.num_batches_tracked'):
            continue
        if value.dtype!=torch.float32 or not bool(torch.isfinite(value).all()):
            raise ValueError('SOHUDA export requires finite original float32 tensors')
        tensors[key]={'shape':list(value.shape),'data':base64.b64encode(value.detach().cpu().numpy().astype('<f4').tobytes()).decode('ascii')}
    manifest={'format':'fluxscope.sohuda.fp32.v1','architecture':'SOHUDA','features':FEATURES,'feature_columns':FEATURES,
              'outputs':[{'id':'SOH','label':'SOH','unit':'%','factor':100}], 'warmup':0,
              'config':{k:cfg[k] for k in ('width','depth','dropout')},'input_transform':transform_spec(ck),'tensors':tensors,
              'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'scaler':None,
              'task_profile':{'id':'soh','axis_origin':0,'warmup_control':False,'metrics':['RMSE','MAE','MAPE'],'state':'independent_rows'}}
    output=Path(destination)
    if output.exists():
        raise ValueError('Export destination already exists; choose a new file')
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(manifest,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('checkpoint');parser.add_argument('output');parser.add_argument('--trusted-checkpoint',action='store_true');args=parser.parse_args()
    export(args.checkpoint,args.output,trusted=args.trusted_checkpoint)
