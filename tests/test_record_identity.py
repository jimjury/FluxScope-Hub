import copy,json,sys,unittest,subprocess,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
from app import record_identity as I

class Identity(unittest.TestCase):
    def fixture(self):
        return {'id':'RUN_fixture','status':'completed','request':{'model':{'id':'m','name':'原名😀','features':['任意输入'],'outputs':[{'id':'flow','factor':1.0}]},'input_kind':'normalized','warmup':0,'speed':'max'},'runtime':{'pid':123},'manifest':{'resources':[{'role':'weight','id':'w','name':'原权重','sha256':'a'*64}]},'points':[{'row':0,'sample_key':'18446744073709551615','features':[1.2345678901234567],'prediction':1e-7,'truth':-0.0,'error':1e-7,'is_scored':True}]}
    def test_view_import_flags_and_execution_location_do_not_break_labels(self):
        r=self.fixture();want=I.digest(r);r['request']['imported_result']=True;r['runtime']={'source':'imported'};r['request']['speed']='1';r['request']['device']='cuda';self.assertEqual(I.digest(r),want)
        r['points'][0]['features'][0]+=1e-14;self.assertNotEqual(I.digest(r),want)
    def test_single_output_redundancy_normalized_without_hiding_conflicts(self):
        r=self.fixture();want=I.digest(r);r['points'][0]['outputs']={'flow':{k:r['points'][0][k] for k in ('prediction','truth','error','is_scored')}};self.assertEqual(I.digest(r),want)
        r['points'][0]['outputs']['flow']['prediction']=2;self.assertNotEqual(I.digest(r),want)
    def test_native_and_browser_codecs_match_real_values_and_unicode_keys(self):
        node=shutil.which('node');self.assertIsNotNone(node,'Node is required for cross-runtime identity verification')
        record=self.fixture();record['points'][0].update({'😀':{'\ue000':False,'a':None},'small':5e-324,'large':1.7976931348623157e308})
        script="globalThis.window=globalThis;const fs=require('fs'),vm=require('vm');for(const p of ['runtime/browser/workflow-core.js','runtime/site/sd-client.js','runtime/site/record-identity.js'])vm.runInThisContext(fs.readFileSync(p,'utf8'));let s='';process.stdin.on('data',c=>s+=c);process.stdin.on('end',async()=>process.stdout.write(await FluxRecordIdentity.digest(JSON.parse(s))));"
        result=subprocess.run([node,'-e',script],input=json.dumps(record,ensure_ascii=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=ROOT,check=True)
        self.assertEqual(result.stdout.decode(),I.digest(record),result.stderr.decode())

if __name__=='__main__':unittest.main()
