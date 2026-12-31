"""Real HTTP server with immutable source and a distinct writable data root."""
import json,os,socket,subprocess,sys,tempfile,time,unittest,urllib.request,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class SplitRoot(unittest.TestCase):
    def test_static_workbench_assets_are_loaded_from_source(self):
        with tempfile.TemporaryDirectory() as directory:
            state=Path(directory)/'runtime';(state/'config').mkdir(parents=True);(state/'web').mkdir()
            (state/'config/catalog.json').write_text(json.dumps(dict(models=[],datasets=[],weights=[])))
            (state/'web/workflow-core.js').write_text('WRITABLE STATE MUST NOT BECOME EXECUTABLE SOURCE')
            with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
            env=dict(os.environ,FLUXSCOPE_DATA_ROOT=str(state),PYTHONUTF8='1')
            with (Path(directory)/'server.log').open('wb') as log:
                process=subprocess.Popen([sys.executable,'-B',str(ROOT/'runtime/main.py'),'serve','--no-browser','--port',str(port)],cwd=ROOT,env=env,stdout=log,stderr=log)
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                def get(path):
                    with opener.open('http://127.0.0.1:'+str(port)+path,timeout=4) as response:return response.read()
                try:
                    for _ in range(100):
                        if process.poll() is not None:self.fail((Path(directory)/'server.log').read_text(errors='replace'))
                        try:get('/health');break
                        except OSError:time.sleep(.05)
                    else:self.fail('Split-root server did not start')
                    names=['app.js','workflow-core.js','offline-report.js','workflow-ui.js','sd-client.js','submission.js','record-identity.js','analysis-plot.js','project-core.js','project-browser.js','project-ui.js','project-ui.css','instrument-ui.js','recording-ui.js','style.css']
                    for name in names:
                        with self.subTest(asset=name):self.assertEqual(get('/'+name),(ROOT/'runtime/web'/name).read_bytes())
                    self.assertEqual(get('/gru-worker.js'),(ROOT/'runtime/browser/gru-worker.js').read_bytes())
                    bootstrap=json.loads(get('/api/bootstrap'))
                    (state/'library').mkdir();(state/'library/sample.csv').write_bytes(b'value\n1\n');(state/'library/orphan.csv').write_bytes(b'private orphan')
                    (state/'config/catalog.json').write_text(json.dumps(dict(models=[],weights=[],datasets=[dict(id='synthetic',name='fixture',kind='normalized',path='library/sample.csv')])))
                    request=urllib.request.Request('http://127.0.0.1:'+str(port)+'/api/package',data=b'{}',headers={'Content-Type':'application/json','X-Flux-Token':bootstrap['token']})
                    with opener.open(request,timeout=20) as response:package=json.loads(response.read())
                    with zipfile.ZipFile(state/package['path']) as archive:
                        self.assertEqual(archive.read('FluxScope/web/workflow-core.js'),(ROOT/'runtime/web/workflow-core.js').read_bytes())
                        self.assertEqual(archive.read('FluxScope/main.py'),(ROOT/'runtime/main.py').read_bytes())
                        self.assertEqual(archive.read('FluxScope/library/sample.csv'),b'value\n1\n')
                        self.assertNotIn('FluxScope/library/orphan.csv',archive.namelist())
                finally:
                    process.terminate()
                    try:process.wait(timeout=5)
                    except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)

    def test_source_export_reads_code_and_writes_only_state(self):
        with tempfile.TemporaryDirectory() as directory:
            state=Path(directory)/'runtime';state.mkdir()
            env=dict(os.environ,FLUXSCOPE_DATA_ROOT=str(state),PYTHONUTF8='1')
            result=subprocess.run([sys.executable,'-B','-c','from app.web_export import build;build()'],cwd=ROOT/'runtime',env=env,capture_output=True,text=True,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr)
            stage=Path(json.loads(result.stdout.splitlines()[-1])['stage'])
            self.assertTrue(stage.is_relative_to(state/'publish'))
            self.assertEqual((stage/'app/server.py').read_bytes(),(ROOT/'runtime/app/server.py').read_bytes())
            self.assertEqual((stage/'web/workflow-core.js').read_bytes(),(ROOT/'runtime/web/workflow-core.js').read_bytes())
            self.assertEqual(json.loads((stage/'config/catalog.json').read_text())['datasets'],[])
            self.assertFalse((stage/'library').exists());self.assertTrue((state/'reports/PUBLICATION_BUILD.json').exists())

if __name__=='__main__':unittest.main()
