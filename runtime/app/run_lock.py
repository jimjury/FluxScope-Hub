"""OS-backed worker ownership, released automatically on process exit."""
from pathlib import Path
import os

class RunLock:
    def __init__(self, path):
        self.path=Path(path)
        self.file=None
    def acquire(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        f=self.path.open('a+b')
        try:
            if f.seek(0,2)==0:
                f.write(b'\0');f.flush()
            f.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            f.close()
            return False
        self.file=f
        return True
    def close(self):
        if self.file is None:return
        f=self.file;self.file=None
        try:
            f.seek(0)
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_UN)
        finally:f.close()
    def __enter__(self):
        if not self.acquire():raise RuntimeError('WORKER_LOCK_BUSY')
        return self
    def __exit__(self,*_):self.close()

def held(path):
    lock=RunLock(path)
    if not lock.acquire():return True
    lock.close()
    return False
