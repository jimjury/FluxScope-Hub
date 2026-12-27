"""Smoke fixture cleanup must survive a transient Windows cwd handle."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
from coordinated_smoke import cleanup_temporary

class CoordinatedCleanup(unittest.TestCase):
    def test_persistent_permission_error_has_a_deadline(self):
        temporary=Mock();temporary.cleanup.side_effect=PermissionError('fixture remains open')
        now=[0.0]
        with self.assertRaises(PermissionError):
            cleanup_temporary(temporary,clock=lambda:now[0],sleep=lambda delay:now.__setitem__(0,now[0]+delay))
        self.assertGreaterEqual(now[0],3)
        self.assertLess(now[0],3.1)

    def test_other_errors_are_not_suppressed(self):
        temporary=Mock();temporary.cleanup.side_effect=OSError('unrelated failure')
        with self.assertRaises(OSError):cleanup_temporary(temporary)
        temporary.cleanup.assert_called_once()

    @unittest.skipUnless(os.name=='nt','Windows cwd handles prevent directory removal')
    def test_actual_child_holds_fixture_directory_until_exit(self):
        temporary=tempfile.TemporaryDirectory();directory=Path(temporary.name)
        child=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-c',
            'import sys; print("ready",flush=True); sys.stdin.buffer.read(1)'],cwd=directory,
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        timer=None
        try:
            self.assertEqual(child.stdout.readline().strip(),b'ready')
            with self.assertRaises(PermissionError):temporary.cleanup()
            def release():
                child.stdin.write(b'x');child.stdin.flush()
            timer=threading.Timer(.2,release);timer.start()
            cleanup_temporary(temporary)
            self.assertFalse(directory.exists())
            self.assertEqual(child.wait(timeout=5),0)
        finally:
            if timer:timer.join(timeout=5)
            if child.poll() is None:child.kill();child.wait(timeout=5)
            for stream in (child.stdin,child.stdout,child.stderr):stream.close()
            temporary.cleanup()

if __name__=='__main__':unittest.main()
