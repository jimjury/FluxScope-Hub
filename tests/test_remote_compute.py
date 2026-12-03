import unittest,tempfile,hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'cloud')]
from remote_compute import RemoteCompute,JobError
class Tests(unittest.TestCase):
 def test_auth_and_allowlist(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);token=root/'token';lib=root/'library';lib.mkdir();p=lib/'x.csv';p.write_text('V,SOC\n1,0.9\n');w=lib/'w.pt';w.write_bytes(b'test')
   dh=hashlib.sha256(p.read_bytes()).hexdigest();wh=hashlib.sha256(w.read_bytes()).hexdigest()
   lm={'id':'m','features':['V'],'adapter':'builtin'};lw={'id':'w','model_id':'m','sha256':wh,'path':'library/w.pt','warmup':0};ld={'id':'d','path':'library/x.csv','kind':'normalized','columns':['V','SOC'],'rows':1,'target':'SOC','target_factor':100}
   local={'models':[lm],'weights':[lw],'datasets':[ld]}
   remote={'models':[dict(lm,id='M',original_id='m',signature='s')],'weights':[dict(lw,id='W',original_id='w',model_signature='s',files={'path':{'sha256':wh}})],'datasets':[dict(ld,id='D',original_id='d',files={'path':{'sha256':dh}})]}
   c=RemoteCompute(root,remote,token);body={'job':'a'*32,'action':'start','compute_token':'a'*40,'model':'M','weight':'W','data':'D','python':'malicious','path':'ignored'}
   with self.assertRaisesRegex(JobError,'COMPUTE_DISABLED'):c.handle(body)
   token.write_text('a'*40)
   req=c.request(body,local);self.assertEqual(req['python'],sys.executable);self.assertEqual(req['targets']['prediction']['factor'],100);self.assertEqual(req['max_points'],1)
   with patch.object(c,'local',side_effect=[{'catalog':local,'token':'local'},{'id':'RUN_test'}]) as call:
    self.assertEqual(c.handle(body)['status'],'accepted');self.assertEqual(c.handle(body)['status'],'accepted');self.assertEqual(call.call_count,2)
   with self.assertRaisesRegex(JobError,'COMPUTE_AUTH'):c.handle(dict(body,compute_token='bad'))
   with self.assertRaisesRegex(JobError,'JOB_RESOURCE'):c.request(dict(body,weight='unknown'),local)
   lm['adapter']='python'
   with self.assertRaisesRegex(JobError,'JOB_CATALOG_CHANGED'):c.request(body,local)
 def test_chart(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p=root/'runs'/'RUN_test';p.mkdir(parents=True)
   (p/'events.jsonl').write_text(''.join(json.dumps({'row':i,'time':i,'prediction':i/10,'truth':1,'features':[2]})+'\n' for i in range(3001)))
   c=RemoteCompute(root,{},root/'token');r=c.result('RUN_test',{'features':['V']},{'processed':3001})
   self.assertEqual(r['full_rows'],3001);self.assertLessEqual(len(r['points']),1201);self.assertEqual(r['points'][-1][0],3000)
   info={'status':'completed','runtime':{'total':3001,'features':['V'],'python':'private'},'summary':{'processed':3001,'status':'completed'},'request':{'model':{'name':'test','features':['V']},'python':'secret'}}
   a=c.full_result('RUN_test','a'*32,info,0);b=c.full_result('RUN_test','a'*32,info,2048)
   assert a['next_offset']==2048 and b['next_offset']==3001 and len(a['points']+b['points'])==3001
   assert [p['row'] for p in a['points']+b['points']]==list(range(3001))
   sampled=c.sample_result('RUN_test','a'*32,info,10)
   self.assertEqual([p['row'] for p in sampled['points']],list(range(0,3001,10)))
   self.assertEqual(sampled['record']['summary']['processed'],3001)
   self.assertEqual(sampled['points'][1],a['points'][10])
   assert 'python' not in a['record']['runtime'] and 'python' not in a['record']['request']
   with self.assertRaisesRegex(JobError,'JOB_RESULT_OFFSET'):c.full_result('RUN_test','a'*32,info,1)
   packed=c.full_result('RUN_test','a'*32,info,512,256,True)
   restored=[{k:r[i+1] for i,k in enumerate(packed['keys']) if r[0]&(1<<i)} for r in packed['rows']]
   self.assertEqual(restored,a['points'][512:768])
 def test_upload_chunk_idempotent(self):
  import base64
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'library').mkdir();tp=root/'token';tp.write_text('a'*40);c=RemoteCompute(root,{},tp);jid='b'*32;raw=b'V,SOC\n0.2,0.9\n'
   body={'action':'upload','job':jid,'compute_token':'a'*40,'format':'csv','total':len(raw),'offset':0,'chunk':base64.b64encode(raw).decode()}
   self.assertEqual(c.handle(body)['next_offset'],len(raw));self.assertEqual(c.handle(body)['next_offset'],len(raw))
   self.assertEqual(c.upload_dataset(dict(body,normalized=True,upload_target='SOC',upload_factor=100),{'features':['V']})['rows'],1)
   with self.assertRaises(JobError):c.handle(dict(body,chunk=base64.b64encode(b'bad').decode()))
   with self.assertRaises(JobError):c.upload_dataset(dict(body,normalized=False),{'features':['V']})
if __name__=='__main__':unittest.main()
