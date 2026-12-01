"""Real CPU/CUDA single-point comparison and MAT format verification."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    import numpy as np
    import torch
    from scipy.io import savemat
    from app.storage import catalog,local,uid,write_json
    from app.adapters import create
    from app.dataio import prepare,load_table
    c=catalog()
    w=next(w for w in c['weights'] if w['collection'] in ['Panasonic · final8','Panasonic · Bottleneck-level'] and w['temperature']=='-10' and w['condition']=='UDDS')
    m=next(m for m in c['models'] if m['id']==w['model_id'])
    d=next(d for d in c['datasets'] if d['id']=='first/-10/UDDS/raw')
    x,*_=prepare(dict(data_path=d['path'],input_kind='raw',scaler_path=d['scaler'],max_points=256),m)
    devices=['cpu','cuda'] if torch.cuda.is_available() else ['cpu']
    outputs={}
    for device in devices:
        predictor=create(m,local(w['path']),device)
        outputs[device]=np.asarray([predictor.predict_one(v) for v in x])*100
    delta=float(np.max(abs(outputs['cpu']-outputs['cuda']))) if 'cuda' in outputs else None
    if delta is not None:assert delta<.02,delta
    out=ROOT/'ad_hoc'/('MAT_'+uid());out.mkdir(parents=True)
    data=np.array([[0,4.1,1.2],[1,4,1.3]])
    savemat(str(out/'fixture.mat'),dict(data=data))
    assert np.allclose(load_table(out/'fixture.mat',dict(array_columns='t,v,i')).to_numpy(),data)
    result=dict(status='PASS',devices=devices,max_CPU_CUDA_difference_pp=delta,MAT='PASS',points=256)
    write_json(ROOT/'reports/DEVICE_VALIDATION.json',result)
    print(result)

if __name__=='__main__':main()
