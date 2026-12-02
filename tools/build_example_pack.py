"""Create a small import-compatible synthetic example; never touch the installed catalog."""
import argparse,csv,hashlib,json,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def build(output):
    root=ROOT/'docs/examples';model=(root/'model.flux.json').read_bytes();data=(root/'test_processed.csv').read_bytes()
    spec=json.loads(model);records=list(csv.DictReader(data.decode('utf-8').splitlines()))
    mid='guide_demo_gru_v1';wid='guide_demo_weight_v1';did='guide_demo_data_v1';dataset='guide_demo_v1'
    mp='library/guide_demo/model.flux.json';dp='library/guide_demo/test_processed.csv'
    catalog={'models':[{'id':mid,'name':'手册示例 GRU','architecture':'GRU','adapter':'builtin','features':spec['features'],'outputs':spec['outputs'],'imported':True}],
      'weights':[{'id':wid,'model_id':mid,'name':'手册示例权重','collection':'手册示例','dataset':dataset,'condition':'','temperature':'','path':mp,'sha256':hashlib.sha256(model).hexdigest(),'warmup':0,'imported':True}],
      'datasets':[{'id':did,'name':'手册示例处理数据','dataset':dataset,'dataset_name':'手册示例','kind':'normalized','path':dp,'columns':list(records[0]),'rows':len(records),'time':'time','target':'trend','target_factor':1,'warmup':0,'condition':'','temperature':'','imported':True}]}
    output=Path(output).resolve()
    if output.exists():raise FileExistsError(str(output))
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('config/catalog.json',json.dumps(catalog,ensure_ascii=False,indent=2));z.writestr(mp,model);z.writestr(dp,data)
    return output
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',default=str(ROOT/'FluxScope_Guide_Example.zip'));a=p.parse_args();print(build(a.output))
