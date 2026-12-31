"""Portable GUI; bundled esptool runs in an isolated child of the same EXE."""
import os,sys,time,threading,queue,subprocess,hashlib,ctypes,io,traceback
from pathlib import Path
import releases as R
import download_network as NET
import device_entry as D
import task_feedback as F
import native_paint
import native_controls as N
import operation_view as OV
import re
import flasher_paths as FP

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

def run_engine(args,logfile,emit):
    args=[str(x) for x in args];emit('> esptool '+' '.join(args))
    if getattr(sys,'frozen',False):cmd=[sys.executable,'--engine',str(logfile),*args]
    else:cmd=[sys.executable,str(Path(__file__).resolve()),'--engine',str(logfile),*args]
    pos=logfile.stat().st_size if logfile.exists() else 0
    p=subprocess.Popen(cmd,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    while True:
        if logfile.exists():
            with logfile.open('r',encoding='utf-8',errors='replace') as inp:
                inp.seek(pos);s=inp.read();pos=inp.tell()
            if s:emit(s.rstrip())
        if p.poll() is not None:break
        time.sleep(.25)
    if p.returncode:raise RuntimeError('esptool 返回 '+str(p.returncode)+'；查看日志，不要继续烧录。')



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
    import flasher_view as V
    import control_state as P
    w=tk.Tk();w.withdraw()
    native_paint.reveal(w,lambda:R.confirm_update(w))
    profile=tk.StringVar(value='rndis');release=None;firmware_release=None;online_smoke='--smoke-online' in sys.argv
    port=tk.StringVar(value='');chip=tk.StringVar(value='esp32s3');baud=tk.StringVar(value='460800');size=tk.StringVar(value='16');addr=tk.StringVar(value='0x0');firm=tk.StringVar();backup=tk.BooleanVar(value=True);software_backup=tk.BooleanVar(value=True)
    status=tk.StringVar(value='请选择 COM 口和完整固件');engine_status=tk.StringVar(value='内置 esptool：尚未检测');update_status=tk.StringVar(value='本机软件：'+R.version_label()+' · 尚未检测更新')
    download_dir=tk.StringVar(value=FP.load());device_status=tk.StringVar(value='选择串口后可识别芯片。');firmware_status=tk.StringVar(value='正式固件：尚未检测');file_status=tk.StringVar(value='尚未选择完整 BIN');backup_status=tk.StringVar(value='执行前选择备份文件');readiness=tk.StringVar();watcher_status=tk.StringVar()
    events=queue.Queue();busy=False;buttons=[];fields=[];engine_ready=False;identity_required=False;firmware_unknown=False;downloaded={};backup_destination='';last_flash=False;last_watch_check=0;watcher_active=False
    logroot=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScopeFlasher'/'logs';logroot.mkdir(parents=True,exist_ok=True)
    logfile=logroot/(time.strftime('%Y%m%d-%H%M%S')+'-'+str(os.getpid())+'.log')
    def scan():
        if busy:return
        values=[p.device for p in serial.tools.list_ports.comports()]
        ports.configure(values=values)
        if port.get() not in values:port.set('COM12' if 'COM12' in values else (values[0] if values else ''))


    def choose():
        p=filedialog.askopenfilename(filetypes=[('BIN','*.bin'),('All','*.*')])
        if p:firm.set(p)


    def open_firmware_folder():
        try:
            if not firm.get():raise ValueError('请先选择或下载固件')
            R.open_folder(Path(firm.get()).parent)
        except Exception as ex:messagebox.showinfo('固件目录',str(ex))


    def choose_download_directory():
        if busy:return
        value=filedialog.askdirectory(title='选择固件下载目录',initialdir=download_dir.get() or str(Path.home()))
        if value:
            try:download_dir.set(FP.save(value));status.set('下载目录已保存，固件按版本分别存放')
            except Exception as ex:messagebox.showerror('下载目录',str(ex))

    def open_download_directory():
        try:
            folder=Path(download_dir.get()) if download_dir.get() else (R.cache(firmware_release) if firmware_release else Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope'/'updates')
            folder.mkdir(parents=True,exist_ok=True);R.open_folder(folder)
        except Exception as ex:messagebox.showinfo('下载目录',str(ex))

    def open_engine_directory():
        try:R.open_folder(FP.engine_directory())
        except Exception as ex:messagebox.showinfo('引擎目录',str(ex))

    def clear_log():
        log.configure(state='normal');log.delete('1.0','end');log.configure(state='disabled')


    def export_diagnostics():
        from diagnostics import export_bundle
        destination=filedialog.asksaveasfilename(defaultextension='.zip',initialfile='FluxScope-Flasher-diagnostics.zip',filetypes=[('ZIP','*.zip')])
        if destination:background('导出诊断包',lambda:(export_bundle(CS.registry().parent,destination,{'components':[dict(component='flasher',state='RUNNING',installed=R.VERSION,running=identity['version'])]}),F.Result('诊断包导出完成：'+destination,destination))[1])


    def command(args):
        def output(text):
            events.put(('log',text))
            percentages=re.findall(r'\(\s*(\d+)\s*%\)',text)
            if percentages and panel.active:
                value=min(100,int(percentages[-1]));events.put(('task_progress',(panel.id,('写入固件' if 'write_flash' in args else '读取备份')+f' {value}%',None,None)))
        return run_engine(args,logfile,output)
    def background(label,fn):
        nonlocal busy
        if busy:return
        busy=True;status.set(label);progress.start(12)
        task_id=panel.begin(label,{'检测更新':check_update,'下载固件':download_firmware,'连接诊断':diagnose_network}.get(label))
        update_controls()
        def worker():
            from diagnostics import emit,ACTION_PHASES,exception_fields
            phase=ACTION_PHASES.get(label,'operation');emit(CS.registry().parent,identity,phase,'OPERATION_STARTED')
            try:
                with F.reporting(lambda *args:events.put(('task_progress',(task_id,*args)))):result=fn()
                output=result.path if isinstance(result,F.Result) else None
                text=result.message if isinstance(result,F.Result) else result if isinstance(result,str) else label+'完成；详情见运行日志。'
                emit(CS.registry().parent,identity,phase,'OPERATION_OK');events.put(('task_result',(task_id,True,text,label not in ('检测烧录引擎','检测更新','连接诊断') and not online_smoke,output)));events.put(('done',text))
            except Exception as ex:
                emit(CS.registry().parent,identity,phase,'OPERATION_FAILED',**exception_fields(ex))
                events.put(('task_result',(task_id,False,'失败：'+str(ex)+'；请查看运行日志后重试。',not online_smoke)));events.put(('done','失败：'+str(ex)))
        threading.Thread(target=worker,daemon=True).start()


    def verify_engine():
        nonlocal engine_ready
        if busy:return
        engine_ready=False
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
            p=R.download(firmware_release,name,FP.destination(download_dir.get(),firmware_release) or R.cache(firmware_release));events.put(('firmware',str(p)));events.put(('log','固件 SHA256 校验通过：'+R.sha(p)[:12]));return '完整固件已下载：'+R.version_label(firmware_release)+' / '+profile.get()+'\nSHA256 校验通过。未烧录 ESP32。\n目录：'+str(p.parent)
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


    def run(kind):
        nonlocal busy
        if busy:return
        try:
            if not engine_ready:raise ValueError('请先检测烧录引擎')
            if identity_required and kind!='identify':raise ValueError('上次操作结果未知，请先重新识别芯片')
            if kind=='flash':
                reason=P.flash_reason(port.get(),chip.get(),size.get(),addr.get(),firm.get())
                if reason:raise ValueError(reason)
                if downloaded.get('path')==str(Path(firm.get()).resolve()) and (downloaded.get('profile')!=profile.get() or chip.get()!='esp32s3' or size.get()!='16' or int(addr.get(),0)!=0):raise ValueError('正式固件与 USB 模式、芯片、容量或地址不一致')
            if not port.get():raise ValueError('请选择串口')
            cap=int(size.get())*1024**2;offset=int(addr.get(),0);path=Path(firm.get())
            if kind=='flash':
                if not path.is_file() or path.suffix.lower()!='.bin':raise ValueError('请选择 BIN 文件')
                if offset<0 or offset%4096 or offset+path.stat().st_size>cap:raise ValueError('地址或文件大小超出 Flash')
                if not messagebox.askyesno('确认烧录',f'{port.get()} / {chip.get()} / {size.get()} MiB\n{path.name}\n地址 {addr.get()} / 写入波特率 {baud.get()}\n确认固件与芯片及地址匹配？'):return
            save=None
            if kind=='backup' or kind=='flash' and backup.get():
                save=filedialog.asksaveasfilename(initialfile=Path(backup_destination).name if backup_destination else 'ESP32_backup_'+time.strftime('%Y%m%d-%H%M%S')+'.bin',initialdir=str(Path(backup_destination).parent) if backup_destination else str(Path.home()),defaultextension='.bin')
                if not save:return
                if Path(save).resolve()==path.resolve():raise ValueError('备份路径不能覆盖待烧录文件')
                F.preflight(Path(save).parent,cap+16*1024**2)
            elif kind=='flash' and not messagebox.askyesno('无备份','跳过备份可能无法恢复原固件。继续？'):return
        except Exception as ex:messagebox.showerror('参数',str(ex));return
        base=['--chip',chip.get(),'-p',port.get()];rate=baud.get()
        busy=True;status.set('正在执行 '+kind);progress.start(12)
        task_id=panel.begin({'identify':'识别芯片','backup':'备份设备','flash':'烧录设备'}[kind])
        update_controls()
        def worker():
            phase='identify'
            try:
                events.put(('task_progress',(task_id,'识别目标芯片',None,None)));command(base+['-b','115200','flash_id'])
                if save:
                    phase='backup'
                    tmp=Path(save+'.partial')
                    if tmp.exists():raise RuntimeError('备份临时文件已存在，请选择其他文件名')
                    events.put(('task_progress',(task_id,'备份设备 Flash',None,None)));command(base+['-b','115200','read_flash','0x0',hex(cap),str(tmp)])
                    if not tmp.is_file() or tmp.stat().st_size!=cap:raise RuntimeError('备份长度不正确')
                    os.replace(tmp,save);events.put(('log','备份成功：'+save))
                if kind=='flash':
                    phase='write'
                    h=hashlib.sha256()
                    with path.open('rb') as inp:
                        for chunk in iter(lambda:inp.read(65536),b''):h.update(chunk)
                    events.put(('log','Firmware SHA256: '+h.hexdigest()))
                    events.put(('task_progress',(task_id,'写入并校验固件',None,None)));command(base+['-b',rate,'write_flash',hex(offset),str(path)])
                events.put(('serial_result',(kind,True,phase)))
                text={'identify':'芯片识别完成。','backup':'设备备份完成：'+str(save),'flash':'固件写入及引擎校验完成；烧录成功不代表设备启动与运行功能通过验收。'}[kind]
                events.put(('task_result',(task_id,True,text,kind!='identify')));events.put(('done',text))
            except Exception as ex:
                events.put(('serial_result',(kind,False,phase)))
                events.put(('task_result',(task_id,False,'失败：'+str(ex)+'；请查看运行日志后重试。',not online_smoke)));events.put(('done','失败：'+str(ex)))
        threading.Thread(target=worker,daemon=True).start()


    def watch_device():
        try:D.launch();status.set('设备插入提醒已开启；可最小化提醒窗口。')
        except Exception as e:messagebox.showinfo('设备入口',str(e))


    def make_shortcut():
        path=filedialog.asksaveasfilename(initialdir=str(Path.home()/'Desktop') if (Path.home()/'Desktop').is_dir() else str(Path.home()),initialfile='FluxScope设备网页.url',defaultextension='.url',filetypes=[('网页快捷方式','*.url')])
        if path:
            try:D.shortcut(path);status.set('网页快捷方式已创建。')
            except Exception as e:messagebox.showerror('快捷方式',str(e))


    def tick():
        nonlocal busy,engine_ready,identity_required,firmware_unknown,downloaded,last_flash,last_watch_check,watcher_active
        while True:
            try:k,s=events.get_nowait()
            except queue.Empty:break
            if k=='task_progress':panel.update(*s);continue
            if k=='task_result':panel.finish(*s);continue
            if k=='serial_result':
                kind,ok,phase=s
                if ok and kind=='identify':identity_required=False;device_status.set('芯片识别完成；固件运行功能仍需另行验收。')
                if ok and kind=='flash':identity_required=False;firmware_unknown=False;last_flash=True
                if not ok and (phase=='write' or kind=='identify'):identity_required=True;firmware_unknown=phase=='write';device_status.set('设备状态待核验，请重新连接并识别。')
                continue
            s=R.display_message(s)
            log.configure(state='normal');log.insert('end',R.dated(s)+'\n');
            if int(log.index('end-1c').split('.')[0])>2000:log.delete('1.0','201.0')
            log.see('end');log.configure(state='disabled')
            if k=='engine':engine_status.set(s);engine_ready=True
            if k=='update':update_status.set(s)
            if k=='firmware':
                downloaded={'path':str(Path(s).resolve()),'profile':'rndis' if Path(s).name=='FluxScope-Hub-rndis.bin' else 'ncm','version':firmware_release.get('version',firmware_release['tag'])};firm.set(s);chip.set('esp32s3');addr.set('0x0');size.set('16');last_flash=False
            if k=='exit':w.destroy();return
            if k=='done':
                busy=False;progress.stop();status.set(F.summary(s))
                update_controls()
        if time.monotonic()-last_watch_check>3 and not busy:
            last_watch_check=time.monotonic();watcher_active=D.watcher_running()
        update_controls();w.after(150,tick)


    def close():
        if busy:messagebox.showinfo('处理中','烧录期间不能关闭程序。');return
        if messagebox.askyesno('关闭烧录工具','当前没有设备操作。确认关闭烧录窗口？独立设备提醒如已开启将继续运行。'):w.destroy()

    def choose_backup():
        nonlocal backup_destination
        if busy:return
        path=filedialog.asksaveasfilename(initialfile='ESP32_backup_'+time.strftime('%Y%m%d-%H%M%S')+'.bin',defaultextension='.bin')
        if path:
            if firm.get() and Path(path).resolve()==Path(firm.get()).resolve():messagebox.showerror('备份位置','备份不能覆盖待烧录文件');return
            backup_destination=path;backup_status.set('执行前确认：'+Path(path).name)
    def update_controls():
        reason=P.flash_reason(port.get(),chip.get(),size.get(),addr.get(),firm.get())
        if not engine_ready:reason='请先检测内置烧录引擎'
        if identity_required:reason='设备状态待核验，请先重新识别芯片'
        try:selected=downloaded.get('path')==str(Path(firm.get()).resolve()) if firm.get() else False
        except (OSError,ValueError):selected=False
        if selected and not reason and (downloaded['profile']!=profile.get() or chip.get()!='esp32s3' or size.get()!='16' or int(addr.get(),0)!=0):reason='所选正式镜像与 USB 模式、芯片、容量或地址不一致'
        reasons={'flash':reason,'backup':'请先选择串口并检测引擎' if not port.get() or not engine_ready else '请先重新识别芯片' if identity_required else '',
                 'identify':'请先选择串口并检测引擎' if not port.get() or not engine_ready else '',
                 'download':'请先成功检测固件更新' if firmware_release is None else '',
                 'software':'请先关闭独立设备提醒窗口' if watcher_active else '没有已核验的软件更新' if release is None or not R.update_available(release) else '',
                 'folder':'请先选择或下载固件' if not firm.get() else '',
                 'watch':'设备提醒窗口已经运行' if watcher_active else ''}
        for b in buttons:
            key=getattr(b,'_action_key','')
            __import__('native_controls').apply_state(b,'disabled' if (busy and key not in ('clear','logs')) or reasons.get(key) else 'normal')
        for f in fields:N.apply_state(f,'disabled' if busy else 'readonly' if getattr(f,'_readonly',False) else 'normal')
        N.set_value(readiness,('处理中，参数与冲突操作已锁定。' if busy else reason or '条件已就绪，仍需核对并确认烧录。')+(' 上次写入完整性未确认。' if firmware_unknown else ''))
        N.set_value(firmware_status,'正式固件：'+(R.version_label(firmware_release) if firmware_release else '尚未检测'))
        N.set_value(file_status,('已核验 '+downloaded.get('version','')+' / '+downloaded.get('profile','') if selected else '手动文件，版本及来源需自行核对') if firm.get() else '尚未选择完整 BIN')
        N.set_value(watcher_status,'提醒窗口已开启；更新软件前请先在该窗口退出。' if watcher_active else 'USB 网页默认地址 http://192.168.10.1')
        for b in view['controls']['flash']:N.configure_changed(b,text='再次烧录' if last_flash else '开始烧录')
    variables={key:value for key,value in locals().copy().items() if key in ('profile','port','chip','baud','size','addr','firm','backup','software_backup','status','engine_status','update_status','device_status','firmware_status','file_status','backup_status','readiness','watcher_status','download_dir')}
    commands={'download_dir':choose_download_directory,'open_download_dir':open_download_directory,'engine_dir':open_engine_directory,'scan':scan,'identify':lambda:run('identify'),'backup':lambda:run('backup'),'flash':lambda:run('flash'),'engine':verify_engine,'manual':choose,'folder':open_firmware_folder,'updates':check_update,'download':download_firmware,'software':update_self,'network':network_settings,'diagnose':diagnose_network,'watch':watch_device,'shortcut':make_shortcut,'web':lambda:webbrowser.open('http://192.168.10.1'),'logs':lambda:os.startfile(logroot) if os.name=='nt' else None,'clear':clear_log,'export':export_diagnostics,'backup_path':choose_backup}
    view=V.build(w,variables,commands,buttons,fields)
    body=view['body'];tabs=view['tabs'];ports=view['ports'];profiles=view['profiles'];manual_button=view['manual_button'];folder_button=view['folder_button'];engine_button=view['engine_button'];check_button=view['check_button'];download_button=view['download_button'];diagnostic_button=view['diagnostic_button'];clear_button=view['clear_button'];log=view['log'];progress=view['progress']
    panel=OV.Panel(progress.master,progress,status,Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FluxScope/flasher-operations.json')
    for var in (profile,port,chip,baud,size,addr,firm,backup):var.trace_add('write',lambda *args:update_controls())
    w._fluxscope={'variables':variables,'commands':commands,'view':view,'events':events,'tick':tick,'refresh':update_controls,'logfile':logfile}
    w.protocol('WM_DELETE_WINDOW',close);scan();tick()
    if '--maintenance-smoke' in sys.argv:
        import maintenance_smoke
        w.geometry('850x730');tabs.select(view['logs_tab']);maintenance_smoke.schedule(w,diagnostic_button,'flasher',lambda:status.get(),lambda:not busy)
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
