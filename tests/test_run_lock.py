import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
from app.run_lock import RunLock, held

class LockTests(unittest.TestCase):
    def test_exclusive_and_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'worker.lock'
            code="import sys;sys.path.insert(0,sys.argv[1]);from app.run_lock import held;print(int(held(sys.argv[2])))"
            def child():
                return subprocess.check_output([sys.executable,'-c',code,str(ROOT/'runtime'),str(p)],text=True).strip()
            self.assertFalse(held(p))
            with RunLock(p):
                self.assertEqual(child(),'1')
            self.assertEqual(child(),'0')
    def test_process_death_releases_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'worker.lock'
            code="import sys,time;sys.path.insert(0,sys.argv[1]);from app.run_lock import RunLock;lock=RunLock(sys.argv[2]);assert lock.acquire();print('ready',flush=True);time.sleep(60)"
            # This stdlib-only child must be the lock-owning OS process, not a
            # Windows virtualenv launcher whose interpreter survives its death.
            proc=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-c',code,str(ROOT/'runtime'),str(p)],stdout=subprocess.PIPE,text=True)
            try:
                self.assertEqual(proc.stdout.readline().strip(),'ready')
                self.assertTrue(held(p))
            finally:
                proc.kill();proc.wait(timeout=10);proc.stdout.close()
            self.assertFalse(held(p))
if __name__=='__main__':
    unittest.main()
