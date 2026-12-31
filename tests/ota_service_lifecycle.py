"""Real detached services and Manager callbacks; simulated bundle parent, no GUI/ESP32 claim."""
from pathlib import Path
import sys,json,tempfile,socket,time,urllib.request,subprocess,hashlib,psutil
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'desktop'));sys.path.insert(0,str(ROOT/'tests'))
import common as C
from test_ota_readiness import fixture

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);cache,tag,files=fixture(root)
    (root/'tools').mkdir();(root/'runtime/config').mkdir(parents=True)
    (root/'runtime/config/catalog.json').write_text(json.dumps({'models':[],'weights':[],'datasets':[]}))
    wrapper=f'''import sys,importlib.util
from pathlib import Path
sys.path.insert(0,{str(ROOT/'tools')!r})
spec=importlib.util.spec_from_file_location('gateway_fixture',{str(ROOT/'tools/share_vm.py')!r})
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
m.ROOT=Path({str(root)!r});m.RUNTIME=m.ROOT/'runtime';m.main()
'''
    (root/'tools/share_vm.py').write_bytes(wrapper.encode())
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    bundle=root/'simulated-bundle';launcher=root/'launcher.py'
    parent=f'''from pathlib import Path
import sys,json,os
from types import SimpleNamespace
sys.path.insert(0,{str(ROOT/'desktop')!r})
import manager as M
root=Path({str(root)!r})
bundle=Path({str(bundle)!r});bundle.mkdir(exist_ok=True)
if os.name=='nt':sys.frozen=True;sys._MEIPASS=str(bundle)
os.environ['PYTHONPATH']=str(bundle);os.environ['PATH']=str(bundle)+os.pathsep+os.environ.get('PATH','')
m=M.Manager.__new__(M.Manager);m.jobs={{}};m.busy=False;m.note=lambda s:None;m.closed=False;m.w=SimpleNamespace(destroy=lambda:setattr(m,'closed',True))
# This subprocess has no interactive user: explicitly confirm the real close
# callback. Cancel/busy are separately covered by native service lifecycle tests.
M.messagebox.askyesno=lambda *args,**kwargs:True
m.spawn('资源',root,sys.executable,['tools/share_vm.py','--host','127.0.0.1','--port',{str(port)!r}],{port})
m.close();print(json.dumps({{'created':bool(m.jobs),'closed':m.closed}}))
'''
    launcher.write_bytes(parent.encode());opener=urllib.request.build_opener(urllib.request.ProxyHandler({}));origin='http://127.0.0.1:'+str(port)
    def start():
        result=C.external_call(subprocess.run,[sys.executable,'-B',str(launcher)],cwd=root,capture_output=True,text=True,timeout=20)
        assert result.returncode==0,result.stderr
        result=json.loads(result.stdout.strip().splitlines()[-1]);assert result['closed'];return result
    def get(path):
        with opener.open(origin+path,timeout=5) as r:assert r.status==200;return r.read()
    def ready():
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            try:
                if json.loads(get('/health'))['ota']['ready']:return
            except OSError:pass
            time.sleep(.1)
        raise AssertionError('Detached resource service did not become ready')
    def listening_pid():
        # Metrics are atomically replaced after every request. Verify the real
        # listener and its project ownership, not a racing sidecar file read.
        owners={c.pid for c in psutil.net_connections('tcp') if c.laddr and c.laddr.port==port and c.status==psutil.CONN_LISTEN}
        assert len(owners)==1,owners
        pid=owners.pop();assert pid in {p.pid for p in C.project_services(root)}
        return pid
    before={name:hashlib.sha256(data).hexdigest() for name,data in files.items()};pids=[]
    try:
        for iteration in range(2):
            assert start()['created'];ready();bundle.rmdir()
            pid=listening_pid();pids.append(pid)
            assert get('/api/ota/firmware-release.txt')==tag.encode()
            for name,raw in files.items():assert get('/api/ota/'+tag+'/'+name)==raw
            assert not start()['created'],'Reopening Manager duplicated resource service'
            assert listening_pid()==pid
            C.stop_project_listeners(root);time.sleep(.25);assert not C.project_service_running(root,'tools/share_vm.py');assert not C.port_open(port)
            assert {n:hashlib.sha256((cache/tag/n).read_bytes()).hexdigest() for n in files}==before
        assert pids[0]!=pids[1]
    finally:C.stop_project_listeners(root)
report={'status':'PASS','rounds':2,'checks':['actual Manager.spawn/close callbacks','simulated frozen-parent environment cleanup','detached HTTP service after parent exit','all 5 OTA files','reopen reuses PID','explicit stop stays stopped','explicit restart gets new PID','mirror bytes unchanged'],'limits':'simulated frozen parent, not packaged EXE or physical ESP32'}
out=ROOT/'reports/ota-service-lifecycle.json';out.parent.mkdir(exist_ok=True);out.write_bytes(json.dumps(report,indent=2).encode());print(json.dumps(report))
