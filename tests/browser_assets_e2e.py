"""Validate actual exported tensor equivalence using the real JS browser worker."""
import json,sys,tempfile,hashlib,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'runtime')]
from browser_assets import prepare,lookup
from share_vm import index
from models.network import Network
import torch
torch.set_num_threads(1);torch.manual_seed(8)
with tempfile.TemporaryDirectory() as t:
 rt=Path(t);(rt/'library').mkdir();(rt/'config').mkdir()
 m={'id':'m','architecture':'GRU','adapter':'builtin','features':['V','I'],'output_factor':100}
 net=Network(2,8,4,'GRU',1,6,5).eval()
 p=rt/'library/model.pt';torch.save({'model':net.state_dict()},p);h=hashlib.sha256(p.read_bytes()).hexdigest()
 w={'id':'w','model_id':'m','path':'library/model.pt','sha256':h,'warmup':3}
 (rt/'config/catalog.json').write_text(json.dumps({'models':[m],'weights':[w],'datasets':[]}))
 before=index(rt)[0]['weights'][0];assert before['browser_status']=='BROWSER_NOT_PREPARED'
 assert prepare(rt)=={'BROWSER_READY':1}
 cat,blobs=index(rt);after=cat['weights'][0];assert after['id']==before['id'] and after['files']['path']==before['files']['path']
 variant=blobs[after['files']['browser_model']['sha256']][0];assert after['files']['browser_model']['name']=='model.flux.json'
 spec=json.loads(variant.read_text());assert spec['features']==['V','I'] and spec['warmup']==3 and spec['outputs'][0]['factor']==100
 inputs=torch.rand(1,40,2)
 with torch.no_grad():expected=net(inputs)[0].flatten().tolist()
 worker=ROOT/'runtime/site/gru-worker.js'
 js="const fs=require('fs'),vm=require('vm');const req=JSON.parse(fs.readFileSync(0,'utf8'));const ctx=vm.createContext({self:{},atob,console});vm.runInContext(fs.readFileSync(req.worker,'utf8'),ctx);ctx.modelInput=req.spec;ctx.rows=req.rows;console.log(JSON.stringify(vm.runInContext('init(modelInput);rows.map(x=>infer(Float32Array.from(x))[0])',ctx)));"
 actual=json.loads(subprocess.check_output(['node','-e',js],input=json.dumps({'worker':str(worker),'spec':spec,'rows':inputs[0].tolist()}).encode()))
 assert len(actual)==len(expected) and max(abs(a-b) for a,b in zip(actual,expected))<1e-5
 variant.write_text('{}');assert lookup(rt,m,w,h)[0] is None
 assert p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==h
 assert lookup(rt,dict(m,architecture='LSTM'),w,h)[1]=='BROWSER_UNSUPPORTED'
 print('PASS: browser cache export, unchanged PT and resource ID, real JS GRU parity, corrupt-cache rejection')
