"""Optional Windows device entry helper; no driver, network or system policy changes."""
import json,os,sys,subprocess,urllib.request,ipaddress,threading,queue,webbrowser
from pathlib import Path
URL='http://192.168.10.1/'
MUTEX='Local\\FluxScopeDeviceEntry'
RUN_KEY=r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_NAME='FluxScopeDeviceEntry'
def status_ok(data):
    return isinstance(data,dict) and isinstance(data.get('protocol'),str) and data['protocol'].startswith('hub-') and type(data.get('wifi')) is bool and type(data.get('cloud')) is bool
def probe():
    # Do not use a system proxy, follow redirects, or scan arbitrary addresses.
    try:
        import psutil
        stats=psutil.net_if_stats()
        if not any(stats.get(name) and stats[name].isup and a.family==2 and a.address!='192.168.10.1' and ipaddress.ip_address(a.address) in ipaddress.ip_network('192.168.10.0/24') for name,aa in psutil.net_if_addrs().items() for a in aa):return False
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        with opener.open(URL+'api/device/status',timeout=2) as r:
            return r.status==200 and status_ok(json.loads(r.read(8192)))
    except Exception:return None  # status temporarily unavailable, not proof of USB disconnect
class Presence:
    def __init__(self):self.online=False;self.misses=0
    def feed(self,ready):
        if ready is None:return None
        if ready:
            self.misses=0
            if not self.online:self.online=True;return 'connected'
        else:
            self.misses+=1
            if self.online and self.misses>=3:self.online=False;return 'disconnected'
        return None
def command(quiet=False):
    args=[sys.executable,'--watch-device'] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).with_name('flasher.py').resolve()),'--watch-device']
    return args+(['--quiet-watch'] if quiet else [])
def watcher_running():
    if os.name!='nt':return False
    import ctypes
    dll=ctypes.WinDLL('kernel32',use_last_error=True);dll.OpenMutexW.restype=ctypes.c_void_p
    handle=dll.OpenMutexW(0x00100000,False,MUTEX)
    if not handle:return False
    dll.CloseHandle(ctypes.c_void_p(handle));return True
def launch():
    if watcher_running():raise RuntimeError('设备提醒已运行，请查看任务栏中的 FluxScope 设备入口。')
    env=os.environ.copy();env['PYINSTALLER_RESET_ENVIRONMENT']='1'
    subprocess.Popen(command(),env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
def shortcut(path):
    p=Path(path)
    if p.suffix.lower()!='.url':raise ValueError('请选择 .url 快捷方式')
    p.write_text('[InternetShortcut]\nURL='+URL+'\n',encoding='ascii');return p
def auto_enabled():
    if os.name!='nt':return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,RUN_KEY) as k:return winreg.QueryValueEx(k,RUN_NAME)[0]==subprocess.list2cmdline(command(True))
    except OSError:return False
def set_auto(on):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,RUN_KEY) as k:
        if on:winreg.SetValueEx(k,RUN_NAME,0,winreg.REG_SZ,subprocess.list2cmdline(command(True)))
        else:
            try:winreg.DeleteValue(k,RUN_NAME)
            except FileNotFoundError:pass
def main():
    import tkinter as tk
    from tkinter import ttk,messagebox
    if os.name=='nt':
        import ctypes
        dll=ctypes.WinDLL('kernel32',use_last_error=True);dll.CreateMutexW.restype=ctypes.c_void_p
        handle=dll.CreateMutexW(None,False,MUTEX)
        if not handle or ctypes.get_last_error()==183:return
    w=tk.Tk();w.title('FluxScope · 设备入口');w.geometry('430x230');w.resizable(False,False)
    style=ttk.Style();style.theme_use('clam');style.configure('.',font=('Microsoft YaHei UI',10));style.configure('Accent.TButton',background='#17694d',foreground='white',padding=7)
    panel=ttk.Frame(w,padding=16);panel.pack(fill='both',expand=True)
    ttk.Label(panel,text='FluxScope 设备入口',font=('Microsoft YaHei UI',17,'bold')).pack(anchor='w')
    status=tk.StringVar(value='等待 USB 网页连接…');ttk.Label(panel,textvariable=status).pack(anchor='w',pady=6)
    ttk.Label(panel,text=URL).pack(anchor='w')
    row=ttk.Frame(panel);row.pack(fill='x',pady=8)
    ttk.Button(row,text='打开网页',style='Accent.TButton',command=lambda:webbrowser.open(URL)).pack(side='left')
    def copy():
        w.clipboard_clear();w.clipboard_append(URL)
    ttk.Button(row,text='复制地址',command=copy).pack(side='left',padx=8)
    ttk.Button(row,text='最小化等待',command=w.iconify).pack(side='left')
    auto=tk.BooleanVar(value=auto_enabled())
    def change():
        try:
            if auto.get() and not messagebox.askyesno('开机提醒','允许本程序在当前 Windows 用户登录后运行，检测设备网页并提示？',parent=w):auto.set(False);return
            set_auto(auto.get())
        except Exception as e:messagebox.showerror('启动设置',str(e),parent=w);auto.set(auto_enabled())
    ttk.Checkbutton(panel,text='登录 Windows 后自动检测（可取消）',variable=auto,command=change).pack(anchor='w')
    ttk.Label(panel,text='关闭本窗口即停止检测；不自动打开浏览器。',foreground='#53695c').pack(anchor='w',pady=3)
    q=queue.Queue();presence=Presence();inflight=False
    def tick():
        nonlocal inflight
        try:
            ready=q.get_nowait();inflight=False;change=presence.feed(ready)
            if change=='connected':
                status.set('设备已连接 · 点击打开网页');w.deiconify();w.lift();w.attributes('-topmost',True);w.after(1200,lambda:w.attributes('-topmost',False))
            elif change=='disconnected':status.set('设备已断开 · 等待重新连接')
        except queue.Empty:pass
        if not inflight:
            inflight=True;threading.Thread(target=lambda:q.put(probe()),daemon=True).start()
        w.after(2500,tick)
    if '--watch-smoke' in sys.argv:w.after(700,w.destroy)
    else:
        if '--quiet-watch' in sys.argv:w.iconify()
        tick()
    w.mainloop()
