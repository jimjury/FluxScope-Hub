"""Execute production snapshot functions with deterministic producer/exit ordering, no model imports."""
import ast,json,tempfile,threading,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class Process:
    def __init__(self,code=None,on_poll=None):self.code=code;self.on_poll=on_poll
    def poll(self):
        if self.on_poll:self.on_poll()
        return self.code

class ObservedLock:
    def __init__(self):self.lock=threading.RLock();self.reader_attempt=threading.Event()
    def __enter__(self):
        if threading.current_thread().name=='snapshot-reader':self.reader_attempt.set()
        self.lock.acquire();return self
    def __exit__(self,*args):self.lock.release()

class RunSnapshot(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.folder=self.root/'RUN_fixture';self.folder.mkdir()
        self.lock=ObservedLock();self.jobs={};self.live_external=False
        def read(path,default=None):
            try:return json.loads(path.read_text(encoding='utf-8'))
            except FileNotFoundError:return default
        self.namespace={'Path':Path,'LOCK':self.lock,'JOBS':self.jobs,'local':lambda rel:self.root/rel.removeprefix('runs/'),'held':lambda path:self.live_external,'read_json':read}
        tree=ast.parse((ROOT/'runtime/app/server.py').read_text(encoding='utf-8'))
        functions=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('run_info','_run_info_locked')]
        exec(compile(ast.Module(body=functions,type_ignores=[]),'<actual server snapshot>','exec'),self.namespace)
    def write(self,name,value):(self.folder/name).write_text(json.dumps(value),encoding='utf-8')
    def info(self):return self.namespace['run_info']('RUN_fixture')
    def test_start_handoff_is_not_observed_half_committed(self):
        results=[];finished=threading.Event()
        def read():
            try:results.append(self.info())
            finally:finished.set()
        with self.lock:
            self.write('runtime.json',{'status':'loading'})
            reader=threading.Thread(target=read,name='snapshot-reader');reader.start()
            self.assertTrue(self.lock.reader_attempt.wait(2),'reader did not reach the producer lock')
            self.assertFalse(finished.is_set(),'reader crossed an unfinished producer transaction')
            self.jobs['RUN_fixture']={'process':Process()}
        reader.join(2);self.assertFalse(reader.is_alive());self.assertTrue(finished.is_set())
        self.assertEqual(results[0]['status'],'running')
    def test_terminal_summary_is_read_after_process_exit(self):
        self.write('runtime.json',{'status':'loading'})
        self.jobs['RUN_fixture']={'process':Process(0,lambda:self.write('summary.json',{'status':'completed','processed':64}))}
        self.assertEqual(self.info()['status'],'completed')
    def test_terminal_failure_is_read_after_process_exit(self):
        self.jobs['RUN_fixture']={'process':Process(1,lambda:self.write('failure.json',{'error':'synthetic failure'}))}
        self.assertEqual(self.info()['status'],'failed')
    def test_busy_exit_before_reaper_is_queued_without_mutating_files(self):
        self.write('runtime.json',{'status':'loading'});before=(self.folder/'runtime.json').read_bytes()
        self.jobs['RUN_fixture']={'process':Process(75)}
        self.assertEqual(self.info()['status'],'queued')
        self.assertEqual((self.folder/'runtime.json').read_bytes(),before)
        self.assertFalse((self.folder/'summary.json').exists())
    def test_real_missing_worker_is_still_interrupted(self):
        self.write('runtime.json',{'status':'loading'});self.assertEqual(self.info()['status'],'interrupted')
        self.jobs['RUN_fixture']={'process':Process(1)};self.assertEqual(self.info()['status'],'interrupted')
    def test_existing_states_and_reentrant_caller(self):
        self.write('runtime.json',{'status':'queued'});self.assertEqual(self.info()['status'],'queued')
        self.jobs['RUN_fixture']={'process':Process()};self.write('control.json',{'paused':True})
        with self.lock:self.assertEqual(self.info()['status'],'paused')
        self.write('summary.json',{'status':'completed'});self.assertEqual(self.info()['status'],'finalizing')
        self.jobs.clear();self.assertEqual(self.info()['status'],'completed')
    def test_external_ownership_and_invalid_identifier(self):
        self.live_external=True;self.write('runtime.json',{'status':'loading'})
        self.assertEqual(self.info()['status'],'running')
        with self.assertRaises(ValueError):self.namespace['run_info']('../RUN_fixture')

if __name__=='__main__':unittest.main()
