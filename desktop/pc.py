"""Portable PC entry: native connection manager + existing web workspace in Edge app mode."""
import json,os,queue,re,subprocess,sys,threading,urllib.request,webbrowser
from pathlib import Path
from urllib.parse import urlsplit
import releases as R
APP='FluxScope-PC.exe'
def normalize(value):
    value=value.strip()
    if not value or any(c.isspace() or ord(c)<32 for c in value):raise ValueError('请输入有效的服务器地址')
    if '://' not in value:value='https://'+value
    u=urlsplit(value)
    if u.scheme not in ('https','http') or not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('','/','/pc.html','/workspace.html','/resources.html','/compute.html'):raise ValueError('请输入服务器根地址，不要附带令牌或其他参数')
    if u.scheme=='http' and u.hostname not in ('localhost','127.0.0.1','::1'):raise ValueError('远程服务器必须使用 HTTPS')
    if not re.fullmatch(r'[A-Za-z0-9.:-]+',u.hostname):raise ValueError('服务器地址格式不正确')
    if u.port is not None and not 1<=u.port<=65535:raise ValueError('端口无效')
    return u.scheme+'://'+u.netloc
def probe(origin):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**kw):return None
    op=urllib.request.build_opener(NoRedirect())
    with op.open(urllib.request.Request(normalize(origin)+'/health',headers={'Accept':'application/json'}),timeout=10) as r:
        s=json.loads(r.read(8192))
    if s.get('service')!='FluxScope resource gateway' or s.get('status')!='ok':raise ValueError('不是可用的 FluxScope 服务器')
    if not s.get('pc_workspace'):raise ValueError('请在服务器端应用最新源码并重启资源服务')
    return s
def open_workspace(origin,route='/pc.html',app=True):
    if route not in ('/pc.html','/resources.html','/compute.html'):raise ValueError('无效页面')
    url=normalize(origin)+route
    if app and os.name=='nt':
        for folder in (os.environ.get('ProgramFiles(x86)'),os.environ.get('ProgramFiles'),os.environ.get('LOCALAPPDATA')):
            if folder:
                edge=Path(folder)/'Microsoft/Edge/Application/msedge.exe'
                if edge.is_file():
                    subprocess.Popen([str(edge),'--app='+url],env=R.child_env());return
    if not webbrowser.open(url):raise RuntimeError('浏览器未打开，请复制地址手动访问')
def config_path():return Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope'/'pc-address.json'
def saved():
    try:return normalize(json.loads(config_path().read_text(encoding='utf-8'))['address'])
    except (OSError,ValueError,KeyError,TypeError):return ''
def remember(origin):
    p=config_path();p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps({'address':normalize(origin)}),encoding='utf-8');os.replace(tmp,p)
def main():
    if R.special_mode():return
    import component_status as D
    identity=D.start('pc')
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    import native_controls as N
    import native_design as design
    import native_layout as L
    w=tk.Tk();w.title('FluxScope / '+('华为云电脑工作台' if R.CHANNEL=='huawei' else '电脑工作台'));N.theme(w,modern=True);L.fit_window(w,720,600,min_width=530,min_height=340)
    header=ttk.Frame(w,padding=(18,16,18,12));header.pack(fill='x')
    title=ttk.Label(header,text='FluxScope / 电脑工作台',font=N.TITLE_FONT);title.pack(side='left');design.brand(header,title)
    ttk.Label(header,text='V'+R.VERSION).pack(side='right')
    status=tk.StringVar(value='请输入 HTTPS 地址。无需 ESP32。')
    foot=ttk.Frame(w,padding=(18,8,18,14));foot.pack(side='bottom',fill='x')
    feedback=ttk.Label(foot,textvariable=status,wraplength=640,justify='left');feedback.pack(fill='x')
    feedback.bind('<Configure>',lambda e:feedback.configure(wraplength=max(180,e.width-2)))
    viewport,p,canvas=L.scrollable(w,18);viewport.pack(fill='both',expand=True)
    def card(title):
        outer,body=N.card(p,title);outer.pack(fill='x',pady=(0,12));return body
    connection=card('连接服务器')
    ttk.Label(connection,text='云端服务器地址').pack(anchor='w')
    address=tk.StringVar(value=saved());entry=ttk.Entry(connection,textvariable=address);entry.pack(fill='x',pady=(6,10))
    row=ttk.Frame(connection);row.pack(fill='x');buttons=[];q=queue.Queue();busy=False;release=None
    def button(parent,label,fn,accent=False):
        b=ttk.Button(parent,text=label,command=fn,style='Accent.TButton' if accent else 'TButton');b.pack(side='left',padx=(0,6),pady=3);buttons.append(b);return b
    def work(label,fn,done=None):
        nonlocal busy
        if busy:return
        busy=True;status.set(label+'中…');entry.configure(state='disabled')
        for b in buttons:b.configure(state='disabled')
        def run():
            from diagnostics import emit,ACTION_PHASES,exception_fields
            phase=ACTION_PHASES.get(label,'operation');emit(D.registry().parent,identity,phase,'OPERATION_STARTED')
            try:
                result=fn();emit(D.registry().parent,identity,phase,'OPERATION_OK');q.put((True,result,done))
            except Exception as e:
                emit(D.registry().parent,identity,phase,'OPERATION_FAILED',**exception_fields(e))
                q.put((False,R.display_message(e),None))
        threading.Thread(target=run,daemon=True).start()
    def connect(route=None,app=True):
        try:origin=normalize(address.get())
        except ValueError as e:status.set(str(e));return
        def fn():probe(origin);return origin
        def done(v):
            address.set(v);remember(v);status.set('服务器连接成功')
            if route:open_workspace(v,route,app)
        work('检测连接',fn,done)
    test=button(row,'检测连接',connect);openbtn=button(row,'打开工作台',lambda:connect('/pc.html'),True);button(row,'浏览器打开',lambda:connect('/pc.html',False))
    destinations=card('资源与推理')
    row=ttk.Frame(destinations);row.pack(fill='x');button(row,'云端资源',lambda:connect('/resources.html'));button(row,'云端推理',lambda:connect('/compute.html'))
    def copy():
        try:w.clipboard_clear();w.clipboard_append(normalize(address.get())+'/');status.set('已复制访问地址')
        except ValueError as e:status.set(str(e))
    button(row,'复制地址',copy)
    maintenance=card('软件与诊断')
    row=ttk.Frame(maintenance);row.pack(fill='x')
    def check():
        nonlocal release
        release=None
        def done(v):
            nonlocal release
            release=v;status.set(R.dated('本机 '+R.version_label()+' / 发布 '+R.version_label(v)+(' · 有可用更新' if R.update_available(v) else ' · 已是最新版本')))
        work('检测更新',lambda:R.component_release('pc'),done)
    def update():
        if not release:status.set('请先检测更新');return
        if not R.update_available(release):status.set('已是最新版本');return
        if messagebox.askyesno('更新软件','下载并校验最新完整版本，保留旧版备份？'):
            work('更新软件',lambda:R.start_update(release,APP),lambda _:w.destroy())
    checkbtn=button(row,'检测更新',check);updatebtn=button(row,'更新软件',update);updatebtn.configure(state='disabled')
    def export():
        from diagnostics import export_bundle
        destination=filedialog.asksaveasfilename(defaultextension='.zip',initialfile='FluxScope-PC-diagnostics.zip',filetypes=[('ZIP','*.zip')])
        if destination:work('导出诊断包',lambda:export_bundle(D.registry().parent,destination,{'components':[dict(component='pc',state='RUNNING',installed=R.VERSION,running=identity['version'])]}),lambda _:status.set('诊断包已导出'))
    diagnostic_button=button(row,'导出诊断包',export)
    N.label(maintenance,text='版本：'+R.version_label(),muted=True).pack(fill='x',pady=(8,0))
    design.finish(w)
    def tick():
        nonlocal busy
        try:
            ok,v,done=q.get_nowait();busy=False;entry.configure(state='normal')
            for b in buttons:b.configure(state='normal')
            if ok and done:
                try:done(v)
                except Exception as e:status.set(R.display_message(e))
            elif not ok:status.set(v)
        except queue.Empty:pass
        if not busy:N.apply_state(updatebtn,'normal' if release and R.update_available(release) else 'disabled')
        w.after(100,tick)
    w.protocol('WM_DELETE_WINDOW',lambda:None if busy else w.destroy())
    if '--maintenance-smoke' in sys.argv:
        import maintenance_smoke
        w.geometry('530x340');maintenance_smoke.schedule(w,diagnostic_button,'pc',lambda:status.get(),lambda:not busy)
    elif '--smoke' in sys.argv:w.after(500,w.destroy)
    elif '--smoke-pc' in sys.argv:
        # Actual connection button and open button callbacks, without launching external browser.
        from unittest.mock import patch
        origin='https://example.test';address.set(origin);calls=[];phase=0
        def fake_open(*a):calls.append(a)
        mocks=[patch(__name__+'.probe',return_value={'status':'ok'}),patch(__name__+'.remember'),patch(__name__+'.open_workspace',side_effect=fake_open),patch.object(R,'component_release',return_value={'commit':'other','version':'99.0.0'})]
        for m in mocks:m.start()
        openbtn.invoke()
        def finish():
            nonlocal phase
            if busy:w.after(100,finish);return
            if phase==0 and status.get()=='服务器连接成功' and calls==[(origin,'/pc.html',True)]:
                phase=1;checkbtn.invoke();w.after(100,finish);return
            ok=phase==1 and '有可用更新' in status.get() and release is not None
            Path(sys.argv[sys.argv.index('--smoke-pc')+1]).write_text('PASS' if ok else 'FAIL',encoding='ascii')
            w.destroy()
        w.after(100,finish)
    tick();w.mainloop()
if __name__=='__main__':main()
