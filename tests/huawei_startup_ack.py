"""Exercise packaged startup acknowledgement and its real Windows OK dialog."""
import argparse,ctypes,json,os,subprocess,time,uuid
from ctypes import wintypes as W
from pathlib import Path
import psutil

def verify(exe,commit):
    exe=Path(exe).resolve();marker=exe.with_name('.'+exe.name+'.startup-test-'+uuid.uuid4().hex+'.json')
    env=dict(os.environ,FLUXSCOPE_UPDATE_ACK=str(marker),FLUXSCOPE_UPDATE_COMMIT=commit)
    process=subprocess.Popen([str(exe),'--smoke'],env=env)
    user=ctypes.WinDLL('user32',use_last_error=True)
    user.GetWindowTextW.argtypes=[W.HWND,W.LPWSTR,ctypes.c_int]
    user.GetWindowThreadProcessId.argtypes=[W.HWND,ctypes.POINTER(W.DWORD)]
    user.GetDlgItem.argtypes=[W.HWND,ctypes.c_int];user.GetDlgItem.restype=W.HWND
    user.PostMessageW.argtypes=[W.HWND,W.UINT,W.WPARAM,W.LPARAM]
    callback_type=ctypes.WINFUNCTYPE(W.BOOL,W.HWND,W.LPARAM)
    descendants=[];deadline=time.monotonic()+45
    try:
        while time.monotonic()<deadline:
            try:descendants=psutil.Process(process.pid).children(recursive=True)
            except psutil.NoSuchProcess:pass
            ids={process.pid,*[p.pid for p in descendants]}
            def close_confirmation(hwnd,param):
                pid=W.DWORD();user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
                if pid.value in ids:
                    text=ctypes.create_unicode_buffer(256);user.GetWindowTextW(hwnd,text,len(text))
                    if text.value=='更新软件':
                        button=user.GetDlgItem(hwnd,1)
                        if button:user.PostMessageW(button,0x00F5,0,0)
                return True
            callback=callback_type(close_confirmation);user.EnumWindows(callback,0)
            if marker.is_file() and process.poll() is not None:break
            if process.poll() is not None:raise RuntimeError('GUI exited without startup acknowledgement')
            time.sleep(.05)
        else:raise TimeoutError('Packaged startup acknowledgement/dialog did not finish')
        assert process.returncode==0,process.returncode
        assert json.loads(marker.read_text(encoding='utf8'))=={'commit':commit,'target':str(exe)}
    finally:
        marker.unlink(missing_ok=True)
        if process.poll() is None:
            for child in reversed(descendants):
                try:child.terminate()
                except psutil.NoSuchProcess:pass
            process.terminate();process.wait(timeout=10)
    print('PASS packaged startup acknowledgement and real confirmation:',exe.name,flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('exe');parser.add_argument('commit');args=parser.parse_args();verify(args.exe,args.commit)
