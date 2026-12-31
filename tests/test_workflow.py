"""Isolated real HTTP and file identities; no training environment or model execution."""
import copy,hashlib,json,sys,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
from app import workflow as W,storage,server as S

class Workflow(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve()
        (self.root/'runs').mkdir();(self.root/'config').mkdir();(self.root/'library').mkdir()
        self.model={'id':'pressure-model','name':'压力/速度模型','features':['pressure','speed'],'adapter':'builtin','architecture':'GRU','outputs':[{'id':'load','label':'负载','unit':'kN','factor':1}],'feature_units':{'pressure':'kPa'}}
        for name,raw in [('data.csv',b'pressure,speed,truth\n1,2,3\n'),('weights.json',b'{"weights":"synthetic"}'),('scaler.json',b'{"offset":{"pressure":1},"scale":{"pressure":2}}')]: (self.root/'library'/name).write_bytes(raw)
        self.catalog={'models':[self.model],'weights':[{'id':'weight','name':'原始权重名','model_id':self.model['id'],'path':'library/weights.json','sha256':self.sha(self.root/'library/weights.json'),'scaler':'library/scaler.json'}],'datasets':[{'id':'data','name':'原始测试数据','path':'library/data.csv','kind':'normalized','columns':['pressure','speed','truth'],'column_units':{'pressure':'kPa'}}]}
        self.body={'model_id':self.model['id'],'weight_id':'weight','dataset_id':'data','mapping':{},'input_kind':'normalized','warmup':0,'sample_interval':1,'speed':'max','python':sys.executable,'submission_id':'a'*32}
        self.point={'row':0,'sample_key':0,'features':[1,2],'prediction':3.,'truth':3.,'error':0.,'is_scored':True,'inference_ms':.1}
    @staticmethod
    def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
    def local(self,path):
        value=(self.root/path).resolve()
        if not value.is_relative_to(self.root):raise ValueError('outside root')
        return value
    def record(self):return {'id':'RUN_imported','status':'interrupted','request':{'model':copy.deepcopy(self.model),'python':'PRIVATE_INTERPRETER','trusted_model':True},'runtime':{'python':'PRIVATE_INTERPRETER'},'points':[copy.deepcopy(self.point)]}
    def test_resource_identities_use_actual_bytes_and_original_names(self):
        found=W.check(self.catalog,self.body,self.local,self.sha)['resources'];self.assertEqual(found[1]['name'],'原始权重名');self.assertEqual(found[2]['sha256'],self.sha(self.local('library/data.csv')))
        changed=copy.deepcopy(found);changed[0]['declaration']['output_factor']=99
        with self.assertRaises(ValueError):W.verify_bindings(changed,found)
    def test_mutated_weight_and_missing_or_wrong_unit_column_rejected(self):
        (self.root/'library/weights.json').write_bytes(b'changed')
        with self.assertRaises(ValueError):W.check(self.catalog,self.body,self.local,self.sha)
        self.catalog['weights'][0]['sha256']=self.sha(self.local('library/weights.json'))
        for change in ({'mapping':{'pressure':'missing'}},{'mapping':{'pressure':'speed','speed':'speed'}}):
            with self.subTest(change=change),self.assertRaises(ValueError):W.check(self.catalog,self.body|change,self.local,self.sha)
        self.catalog['datasets'][0]['column_units']['pressure']='MPa'
        with self.assertRaises(ValueError):W.check(self.catalog,self.body,self.local,self.sha)
    def test_scaler_bound_to_registered_weight_and_original_hash(self):
        body=self.body|{'input_kind':'raw','scaler_path':'library/scaler.json'};bindings=W.resource_bindings(self.catalog,body,self.local,self.sha)
        self.assertEqual(bindings[-1]['role'],'scaler');(self.root/'library/scaler.json').write_text('{}')
        with self.assertRaises(ValueError):W.verify_bindings(bindings,W.resource_bindings(self.catalog,body,self.local,self.sha))
        with self.assertRaises(ValueError):W.resource_bindings(self.catalog,body|{'scaler_path':'library/data.csv'},self.local,self.sha)
    def test_declared_raw_and_processed_values_are_not_interchangeable(self):
        with self.assertRaisesRegex(ValueError,'kind mismatch'):W.check(self.catalog,self.body|{'input_kind':'raw'},self.local,self.sha)
        self.catalog['datasets'][0]['kind']='raw'
        with self.assertRaisesRegex(ValueError,'kind mismatch'):W.check(self.catalog,self.body,self.local,self.sha)
        self.assertTrue(W.check(self.catalog,self.body|{'input_kind':'raw','scaler_path':'library/scaler.json'},self.local,self.sha)['compatible'])
    def test_intent_ignores_transport_labels_but_preserves_execution_format(self):
        self.assertEqual(W.intent(self.body),W.intent(self.body|{'submission_id':'b'*32,'plan_ref':{'name':'other'}}))
        for change in ({'warmup':1},{'format':{'delimiter':';'}},{'sample_interval':2},{'mapping':{'pressure':'x'}}):self.assertNotEqual(W.intent(self.body),W.intent(self.body|change))
    def test_import_is_view_only_and_strips_execution_paths(self):
        record=self.record();record['request']['model']['plugin_path']='PRIVATE_ADAPTER';out=W.validate_import(record)
        self.assertTrue(out['request']['imported_result']);self.assertNotIn('python',out['request']);self.assertNotIn('plugin_path',out['request']['model']);self.assertNotIn('python',out['runtime'])
    def test_duplicate_samples_dimensions_nonfinite_and_unsafe_id_rejected(self):
        values=[]
        r=self.record();r['points']*=2;values.append(r)
        r=self.record();r['points'][0]['features']=[1];values.append(r)
        r=self.record();r['points'][0]['truth']=float('inf');values.append(r)
        r=self.record();r['id']='RUN_../../escape';values.append(r)
        r=self.record();r['request']['model']['outputs'][0]['factor']=0;values.append(r)
        for r in values:
            with self.subTest(record=r),self.assertRaises(ValueError):W.validate_import(r)
    def test_real_http_idempotent_submission_import_and_authorization(self):
        storage.write_json(self.root/'config/catalog.json',self.catalog)
        with patch.object(S,'ROOT',self.root),patch.object(storage,'ROOT',self.root),patch.object(S,'snapshot'),patch.object(S,'start_next_locked') as scheduling:
            server=S.LocalServer(('127.0.0.1',0),S.Handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
            origin='http://127.0.0.1:'+str(server.server_port)
            def request(path,body=None,token=S.TOKEN):
                data=json.dumps(body,allow_nan=False).encode() if body is not None else None
                req=urllib.request.Request(origin+path,data=data,headers={'Content-Type':'application/json','Origin':origin,'X-Flux-Token':token})
                try:
                    with urllib.request.urlopen(req,timeout=5) as response:return response.status,json.load(response)
                except urllib.error.HTTPError as error:return error.code,json.load(error)
            self.assertEqual(request('/api/start',self.body,token='wrong')[0],400)
            status,first=request('/api/start',self.body);self.assertEqual(status,200,first)
            self.assertEqual(request('/api/start',self.body)[1]['id'],first['id']);self.assertEqual(scheduling.call_count,1)
            self.assertEqual(request('/api/submission?id='+'a'*32)[1]['id'],first['id'])
            self.assertTrue(request('/api/submission?id='+'a'*32)[1]['found'])
            self.assertEqual(request('/api/start',self.body|{'warmup':2})[0],400)
            manifest=json.loads((self.root/'runs'/first['id']/'run-manifest.json').read_text());self.assertEqual(manifest['resources'][2]['sha256'],self.sha(self.local('library/data.csv')))
            record=self.record();self.assertEqual(request('/api/workflow/import-result',{'record':record})[0],200)
            self.assertEqual(request('/api/workflow/import-result',{'record':record})[0],200)
            self.assertEqual(request('/api/recover',{'id':'RUN_imported'})[0],400);self.assertEqual(scheduling.call_count,1)
            info=request('/api/run?id=RUN_imported')[1];self.assertEqual(info['status'],'interrupted');self.assertTrue(info['request']['imported_result'])
            changed=copy.deepcopy(record);changed['points'][0]['prediction']=4
            self.assertEqual(request('/api/workflow/import-result',{'record':changed})[0],400)
            self.assertEqual(request('/api/events?id=RUN_imported&offset=0')[1]['points'][0]['prediction'],3)
            second=request('/api/start',self.body|{'submission_id':'0'*32})[1]
            import os
            for run_id,stamp in [(first['id'],1000),('RUN_imported',2000),(second['id'],3000)]:os.utime(self.root/'runs'/run_id/'request.json',(stamp,stamp))
            self.assertEqual(request('/api/history')[1][0]['id'],second['id'])
if __name__=='__main__':unittest.main()
