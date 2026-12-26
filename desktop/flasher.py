"""Portable GUI; bundled esptool runs in an isolated child of the same EXE."""
import os,sys,time,threading,queue,subprocess,hashlib,ctypes,io,traceback
from pathlib import Path
import releases as R
import download_network as NET
import device_entry as D

def engine():
    # Windowed PyInstaller executables have no stdout by default. Use a private
    # log file rather than inheriting console handles; the GUI tails this file.
    log=Path(sys.argv[2]);args=sys.argv[3:]
    with log.open('a',encoding='utf-8',buffering=1) as out:
        sys.stdout=sys.stderr=out;sys.stdin=io.StringIO('')
        try:
            import esptool
            esptool.main(args)
            return 0
        except SystemExit as e:return int(e.code or 0) if isinstance(e.code,(int,type(None))) else 1
        except BaseException:
            traceback.print_exc(file=out);return 1

def main():
    if len(sys.argv)>2 and sys.argv[1]=='--engine':raise SystemExit(engine())
    if R.special_mode():return
    if '--watch-device' in sys.argv or '--watch-smoke' in sys.argv:D.main();return
    import component_status as CS
    identity=CS.start('flasher')
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    import serial.tools.list_ports
    import webbrowser
    if os.name=='nt':
        dll=ctypes.WinDLL('kernel32',use_last_error=True);dll.CreateMutexW.restype=ctypes.c_void_p
        mutex=dll.CreateMutexW(None,False,'Local\\FluxScopeFlasherHub4')
        if ctypes.get_last_error()==183:ctypes.windll.user32.MessageBoxW(None,'烧录工具已运行。','FluxScope',0x40);return
    w=tk.Tk();w.title('FluxScope / ESP32 固件烧录');w.geometry('960x830');w.minsize(850,730);w.configure(bg='#f3f6f3')
    style=ttk.Style();style.theme_use('clam');style.configure('.',font=('Microsoft YaHei UI',10));style.configure('TFrame',background='#f3f6f3');style.configure('TLabel',background='#f3f6f3',foreground='#183b2c');style.configure('TButton',padding=6);style.configure('Accent.TButton',background='#17694d',foreground='white')
    body=ttk.Frame(w,padding=20);body.pack(fill='both',expand=True)
    ttk.Label(body,text='ESP32 固件烧录工作台',font=('Microsoft YaHei UI',19,'bold')).pack(anchor='w',pady=(0,14))
    engine_status=tk.StringVar(value='内置 esptool：尚未检测');ttk.Label(body,textvariable=engine_status).pack(anchor='w',pady=(0,6))
    update_status=tk.StringVar(value='本机软件：'+R.version_label()+' · 尚未检测更新');ttk.Label(body,textvariable=update_status).pack(anchor='w')
    updater=ttk.Frame(body);updater.pack(fill='x',pady=7)
    profile=tk.StringVar(value='rndis');release=None;firmware_release=None;online_smoke='--smoke-online' in sys.argv
    form=ttk.Frame(body);form.pack(fill='x')
    port=tk.StringVar(value='');chip=tk.StringVar(value='esp32s3');baud=tk.StringVar(value='460800');size=tk.StringVar(value='16');addr=tk.StringVar(value='0x0');firm=tk.StringVar();backup=tk.BooleanVar(value=True);software_backup=tk.BooleanVar(value=True)
    status=tk.StringVar(value='请选择 COM 口和合并固件');events=queue.Queue();busy=False;buttons=[];fields=[]
    def scan():
        values=[p.device for p in serial.tools.list_ports.comports()]
        ports.configure(values=values)
        if port.get() not in values:port.set('COM12' if 'COM12' in values else (values[0] if values else ''))
    def field(label,var,row,col,values=None):
        ttk.Label(form,text=label).grid(row=row,column=col,sticky='w',padx=4)
        widget=ttk.Combobox(form,textvariable=var,values=values,state='readonly',width=16) if values else ttk.Entry(form,textvariable=var,width=16)
        widget.grid(row=row+1,column=col,sticky='w',padx=4,pady=(2,10));fields.append(widget);return widget
    ports=field('串口',port,0,0,['']);ports.configure(state='normal')
    field('芯片',chip,0,1,['esp32s3','esp32','esp32s2','esp32c3','esp32c6'])
    field('波特率',baud,0,2,['115200','230400','460800','921600'])
    field('Flash 容量 MiB',size,2,0,['4','8','16','32'])
    field('烧录地址',addr,2,1)
    ttk.Label(form,text='固件（合并 BIN）').grid(row=4,column=0,sticky='w',padx=4)
    file_row=ttk.Frame(body);file_row.pack(fill='x',pady=4)
    e=ttk.Entry(file_row,textvariable=firm,width=45);e.pack(side='left',fill='x',expand=True,padx=(4,8));fields.append(e)
    def choose():
        p=filedialog.askopenfilename(filetypes=[('BIN','*.bin'),('All','*.*')])
        if p:firm.set(p)
    def button(parent,text,cmd,accent=False,grid=None):
        b=ttk.Button(parent,text=text,command=cmd,style='Accent.TButton' if accent else 'TButton')
        if grid:b.grid(row=grid[0],column=grid[1],sticky='w',padx=4)
        else:b.pack(side='left',padx=(0,8))
        buttons.append(b);return b
    manual_button=button(file_row,'手动选择 BIN',choose);button(form,'刷新串口',scan,grid=(1,3))
    def open_firmware_folder():
        try:
            if not firm.get():raise ValueError('请先选择或下载固件')
            R.open_folder(Path(firm.get()).parent)
        except Exception as ex:messagebox.showinfo('固件目录',str(ex))
    folder_button=button(file_row,'打开目录',open_firmware_folder)
    check=ttk.Checkbutton(body,text='烧录前备份完整 Flash（备份失败即停止）',variable=backup);check.pack(anchor='w',pady=4);fields.append(check)
    software_check=ttk.Checkbutton(body,text='更新软件后保留旧版 EXE 备份',variable=software_backup);software_check.pack(anchor='w',pady=4);fields.append(software_check)
    actions=ttk.Frame(body);actions.pack(fill='x',pady=5)
    log=tk.Text(body,bg='#182821',fg='#d8eee1',insertbackground='white',wrap='word',font=('Consolas',10),state='disabled');log.pack(fill='both',expand=True,pady=6)
    logbar=ttk.Frame(body);logbar.pack(fill='x',before=log)
    ttk.Label(logbar,text='运行日志').pack(side='left')
    def clear_log():
        log.configure(state='normal');log.delete('1.0','end');log.configure(state='disabled')
    clear_button=ttk.Button(logbar,text='清空显示',command=clear_log);clear_button.pack(side='right')
    def export_diagnostics():
        from diagnostics import export_bundle
        destination=filedialog.asksaveasfilename(defaultextension='.zip',initialfile='FluxScope-Flasher-diagnostics.zip',filetypes=[('ZIP','*.zip')])
        if destination:background('导出诊断包',lambda:export_bundle(CS.registry().parent,destination,{'components':[dict(component='flasher',state='RUNNING',installed=R.VERSION,running=identity['version'])]}))
    diagnostic_button=ttk.Button(logbar,text='导出诊断包',command=export_diagnostics);diagnostic_button.pack(side='right',padx=8);buttons.append(diagnostic_button)
    ttk.Label(body,textvariable=status,wraplength=850).pack(anchor='w')
    progress=ttk.Progressbar(body,mode='indeterminate');progress.pack(fill='x',pady=5)
    logroot=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScopeFlasher'/'logs';logroot.mkdir(parents=True,exist_ok=True)
    logfile=logroot/(time.strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid())+'.log')
    def command(args):
        args=[str(x) for x in args];events.put(('log','> esptool '+' '.join(args)))
        if getattr(sys,'frozen',False):cmd=[sys.executable,'--engine',str(logfile),*args]
        else:cmd=[sys.executable,str(Path(__file__).resolve()),'--engine',str(logfile),*args]
        pos=logfile.stat().st_size if logfile.exists() else 0
        p=subprocess.Popen(cmd,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        while True:
            if logfile.exists():
                with logfile.open('r',encoding='utf-8',errors='replace') as inp:
                    inp.seek(pos);s=inp.read();pos=inp.tell()
                if s:events.put(('log',s.rstrip()))
            if p.poll() is not None:break
            time.sleep(.25)
        if p.returncode:raise RuntimeError('esptool 返回 '+str(p.returncode)+'；查看日志，不要继续烧录。')
    def background(label,fn):
        nonlocal busy
        if busy:return
        busy=True;status.set(label);progress.start(12)
        for b in buttons+fields:b.configure(state='disabled')
        def worker():
            from diagnostics import emit,ACTION_PHASES,exception_fields
            phase=ACTION_PHASES.get(label,'operation');emit(CS.registry().parent,identity,phase,'OPERATION_STARTED')
            try:
                fn();emit(CS.registry().parent,identity,phase,'OPERATION_OK');events.put(('done',label+'完成'))
            except Exception as ex:
                emit(CS.registry().parent,identity,phase,'OPERATION_FAILED',**exception_fields(ex))
                events.put(('done','失败：'+str(ex)))
        threading.Thread(target=worker,daemon=True).start()
    def verify_engine():
        def fn():
            command(['version']);events.put(('engine','内置 esptool 4.14.0 · 引擎检测通过（无需外部 Python）'))
        background('检测烧录引擎',fn)
    def check_update():
        def fn():
            nonlocal release,firmware_release
            release=None;firmware_release=None
            try:
                release=R.component_release('flasher')
                events.put(('update','软件：本机 '+R.version_label()+' / 发布 '+R.version_label(release)+(' · 有可用更新' if R.update_available(release) else ' · 无需更新')))
            except Exception as ex:events.put(('update','软件检测失败：'+str(ex)))
            try:
                firmware_release=R.component_release('esp32')
                events.put(('log','最新固件：'+R.version_label(firmware_release)))
            except Exception as ex:events.put(('log','固件检测失败：'+str(ex)))
            if release is None or firmware_release is None:raise RuntimeError('部分更新入口检测失败，请查看日志后重试')
            if online_smoke:return
            try:
                board=NET.device_status()
                events.put(('log','设备固件：'+board.get('version',board.get('build_sha','旧版未提供版本'))))
            except Exception:events.put(('log','未连接 USB 网页，无法读取设备固件版本；不影响下载。'))
        background('检测更新',fn)
    def download_firmware():
        if firmware_release is None:messagebox.showinfo('更新','请先成功检测固件更新');return
        name='FluxScope-Hub-'+profile.get()+'.bin'
        def fn():
            p=R.download(firmware_release,name,R.cache(firmware_release));events.put(('firmware',str(p)));events.put(('log','固件 SHA256 校验通过：'+R.sha(p)[:12]))
        background('下载固件',fn)
    def update_self():
        if D.watcher_running():messagebox.showinfo('更新','请先关闭 FluxScope 设备入口提醒窗口，更新后可重新开启。');return
        if release is None:messagebox.showinfo('更新','请先检测更新');return
        if not R.update_available(release):messagebox.showinfo('更新','当前软件已是该发布版本');return
        keep=software_backup.get()
        if messagebox.askyesno('更新软件','下载、校验并替换当前 EXE 后重新启动？'+('保留旧版备份。' if keep else '成功后不保留旧版备份。')+'不会烧录 ESP32。'):
            def fn():
                R.start_update(release,'FluxScope-ESP32-Flasher.exe',keep);events.put(('exit',''))
            background('更新烧录器',fn)
    network_row=ttk.Frame(body);network_row.pack(fill='x',before=form,pady=5)
    def network_settings():
        dialog=tk.Toplevel(w);dialog.title('下载连接设置');dialog.transient(w)
        try:cfg=NET.load()
        except RuntimeError:cfg={'mode':'auto','proxy':''}
        mode=tk.StringVar(value=NET.LABELS[cfg['mode']]);proxy=tk.StringVar(value=cfg['proxy']);transfer=tk.StringVar(value=str(cfg.get('transfer_timeout',600)))
        ttk.Label(dialog,text='仅影响 FluxScope 下载，不修改系统代理。自动优先环境代理，其次 Windows 静态代理。',wraplength=550).pack(padx=16,pady=10)
        ttk.Combobox(dialog,textvariable=mode,values=list(NET.LABELS.values()),state='readonly',width=20).pack(pady=5)
        ttk.Label(dialog,text='手动地址（填写这台电脑实际使用的代理地址；PAC 可使用此项）').pack(padx=16,pady=5)
        ttk.Entry(dialog,textvariable=proxy,width=60).pack(padx=16,pady=5)
        ttk.Label(dialog,text='大文件下载超时（60–3600 秒，默认 600；失败保留断点）').pack(padx=16,pady=5)
        ttk.Entry(dialog,textvariable=transfer,width=20).pack(pady=5)
        def save_network():
            try:NET.save({'mode':next(k for k,v in NET.LABELS.items() if v==mode.get()),'proxy':proxy.get(),'transfer_timeout':transfer.get()})
            except Exception as e:messagebox.showerror('连接设置',str(e),parent=dialog);return
            status.set('下载连接已保存，请点击连接诊断或重新检测更新');dialog.destroy()
        ttk.Button(dialog,text='保存',command=save_network).pack(pady=12)
    def diagnose_network():
        def fn():
            _,route,_=NET.route(R.LATEST_MANIFEST);events.put(('log','下载连接方式：'+route))
            started=time.monotonic();manifest=R.component_release('esp32')
            events.put(('log','稳定清单读取成功：'+manifest['tag']+'；耗时 '+str(round(time.monotonic()-started,1))+' 秒。清单成功不代表大文件传输一定成功。'))
        background('连接诊断',fn)
    button(network_row,'下载连接设置',network_settings);button(network_row,'连接诊断',diagnose_network)
    ttk.Label(network_row,text='失败时请先诊断连接；无需关闭安全校验').pack(side='left')
    check_button=button(updater,'检测更新',check_update,True);check_button.configure(width=10)
    profiles=ttk.Combobox(updater,textvariable=profile,values=['rndis','ncm'],state='readonly',width=8);profiles.pack(side='left',padx=4);fields.append(profiles)
    download_button=button(updater,'下载最新固件',download_firmware)
    button(updater,'更新软件',update_self)
    engine_button=button(updater,'检测引擎',verify_engine)
    def run(kind):
        nonlocal busy
        if busy:return
        try:
            if not port.get():raise ValueError('请选择串口')
            cap=int(size.get())*1024**2;offset=int(addr.get(),0);path=Path(firm.get())
            if kind=='flash':
                if not path.is_file() or path.suffix.lower()!='.bin':raise ValueError('请选择 BIN 文件')
                if offset<0 or offset%4096 or offset+path.stat().st_size>cap:raise ValueError('地址或文件大小超出 Flash')
                if not messagebox.askyesno('确认烧录',f'{port.get()} / {chip.get()} / {size.get()} MiB\n{path.name}\n地址 {addr.get()}\n确认固件与芯片及地址匹配？'):return
            save=None
            if kind=='backup' or kind=='flash' and backup.get():
                save=filedialog.asksaveasfilename(initialfile='ESP32_backup_'+time.strftime('%Y%m%d-%H%M%S')+'.bin',defaultextension='.bin')
                if not save:return
                if Path(save).resolve()==path.resolve():raise ValueError('备份路径不能覆盖待烧录文件')
            elif kind=='flash' and not messagebox.askyesno('无备份','跳过备份可能无法恢复原固件。继续？'):return
        except Exception as ex:messagebox.showerror('参数',str(ex));return
        base=['--chip',chip.get(),'-p',port.get()];rate=baud.get()
        busy=True;status.set('正在执行 '+kind);progress.start(12)
        for b in buttons+fields:b.configure(state='disabled')
        def worker():
            try:
                command(base+['-b','115200','flash_id'])
                if save:
                    tmp=Path(save+'.partial')
                    if tmp.exists():raise RuntimeError('备份临时文件已存在，请选择其他文件名')
                    command(base+['-b','115200','read_flash','0x0',hex(cap),str(tmp)])
                    if not tmp.is_file() or tmp.stat().st_size!=cap:raise RuntimeError('备份长度不正确')
                    os.replace(tmp,save);events.put(('log','备份成功：'+save))
                if kind=='flash':
                    h=hashlib.sha256()
                    with path.open('rb') as inp:
                        for chunk in iter(lambda:inp.read(65536),b''):h.update(chunk)
                    events.put(('log','Firmware SHA256: '+h.hexdigest()))
                    command(base+['-b',rate,'write_flash',hex(offset),str(path)])
                events.put(('done','操作完成；烧录成功不代表硬件运行测试通过。'))
            except Exception as ex:events.put(('done','失败：'+str(ex)))
        threading.Thread(target=worker,daemon=True).start()
    button(actions,'识别芯片',lambda:run('identify'));button(actions,'仅备份',lambda:run('backup'));button(actions,'开始烧录',lambda:run('flash'),True);button(actions,'设备网页',lambda:webbrowser.open('http://192.168.10.1'));button(actions,'日志目录',lambda:os.startfile(logroot) if os.name=='nt' else None)
    entry_row=ttk.Frame(body);entry_row.pack(fill='x',before=log,pady=(0,4))
    def watch_device():
        try:D.launch();status.set('设备插入提醒已开启；可最小化提醒窗口。')
        except Exception as e:messagebox.showinfo('设备入口',str(e))
    def make_shortcut():
        path=filedialog.asksaveasfilename(initialdir=str(Path.home()/'Desktop') if (Path.home()/'Desktop').is_dir() else str(Path.home()),initialfile='FluxScope设备网页.url',defaultextension='.url',filetypes=[('网页快捷方式','*.url')])
        if path:
            try:D.shortcut(path);status.set('网页快捷方式已创建。')
            except Exception as e:messagebox.showerror('快捷方式',str(e))
    button(entry_row,'设备插入提醒',watch_device);button(entry_row,'创建网页快捷方式',make_shortcut)
    ttk.Label(entry_row,text='USB 连接后打开 / 复制地址').pack(side='left')
    def tick():
        nonlocal busy
        while True:
            try:k,s=events.get_nowait()
            except queue.Empty:break
            s=R.display_message(s)
            log.configure(state='normal');log.insert('end',R.dated(s)+'\n');
            if int(log.index('end-1c').split('.')[0])>2000:log.delete('1.0','201.0')
            log.see('end');log.configure(state='disabled')
            if k=='engine':engine_status.set(s)
            if k=='update':update_status.set(s)
            if k=='firmware':firm.set(s);chip.set('esp32s3');addr.set('0x0');size.set('16')
            if k=='exit':w.destroy();return
            if k=='done':
                busy=False;progress.stop();status.set(s)
                for b in buttons+fields:b.configure(state='normal')
                profiles.configure(state='readonly')
        w.after(150,tick)
    def close():
        if busy:messagebox.showinfo('处理中','烧录期间不能关闭程序。');return
        w.destroy()
    w.protocol('WM_DELETE_WINDOW',close);scan();tick()
    if '--maintenance-smoke' in sys.argv:
        import maintenance_smoke
        w.geometry('850x730');maintenance_smoke.schedule(w,diagnostic_button,'flasher',lambda:status.get(),lambda:not busy)
    elif online_smoke:
        # Real Tk button callbacks, live public GitHub, no physical serial I/O.
        deadline=time.monotonic()+180;phase=0
        def smoke_step():
            nonlocal phase
            try:
                if time.monotonic()>deadline:raise RuntimeError('online button test timeout')
                if busy:w.after(150,smoke_step);return
                if phase==0:
                    w.geometry('850x730');w.update_idletasks()
                    assert check_button.cget('text')=='检测更新'
                    assert check_button.winfo_width()>=check_button.winfo_reqwidth()
                    assert check_button.winfo_rootx()+check_button.winfo_width()<=w.winfo_rootx()+w.winfo_width()
                    assert all('github' not in str(b.cget('text')).lower() for b in buttons)
                    assert not any('PORTABLE FLASHER' in str(c.cget('text')) for c in body.winfo_children() if isinstance(c,ttk.Label))
                    phase=1;engine_button.invoke()
                elif phase==1:
                    assert '检测通过' in engine_status.get(),status.get()
                    phase=2;check_button.invoke()
                elif phase==2:
                    assert release and firmware_release and '发布 ' in update_status.get(),status.get()
                    assert 'github' not in (log.get('1.0','end')+status.get()+update_status.get()).lower()
                    phase=3;download_button.invoke()
                elif phase==3:
                    path=Path(firm.get());assert path.is_file(),status.get()
                    assert R.sha(path)==firmware_release['files']['FluxScope-Hub-rndis.bin']['sha256']
                    firm.set('');original=filedialog.askopenfilename
                    try:
                        filedialog.askopenfilename=lambda **kw:str(path)
                        manual_button.invoke()
                        assert Path(firm.get())==path,'manual file selection failed'
                    finally:filedialog.askopenfilename=original
                    original_open=R.open_folder;opened=[]
                    try:
                        R.open_folder=lambda p:opened.append(p);folder_button.invoke();assert opened==[path.parent]
                        clear_button.invoke();assert not log.get('1.0','end').strip()
                    finally:R.open_folder=original_open
                    assert ports.winfo_width()<300 and manual_button.winfo_width()<300
                    print_result('PASS: embedded engine, live check button, download button, SHA256, manual selection');return
                w.after(150,smoke_step)
            except Exception as e:print_result('FAIL: '+str(e))
        def print_result(result):
            Path(sys.argv[sys.argv.index('--smoke-online')+1]).write_text(result,encoding='utf-8');w.destroy()
        w.after(350,smoke_step)
    elif '--smoke' in sys.argv:w.after(1000,w.destroy)
    else:w.after(350,verify_engine)
    w.mainloop()
if __name__=='__main__':main()
