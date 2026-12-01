"""Portable GUI; bundled esptool runs in an isolated child of the same EXE."""
import os,sys,time,threading,queue,subprocess,hashlib,ctypes,io,traceback
from pathlib import Path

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
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    import serial.tools.list_ports
    import webbrowser
    if os.name=='nt':
        dll=ctypes.WinDLL('kernel32',use_last_error=True);dll.CreateMutexW.restype=ctypes.c_void_p
        mutex=dll.CreateMutexW(None,False,'Local\\FluxScopeFlasherHub4')
        if ctypes.get_last_error()==183:ctypes.windll.user32.MessageBoxW(None,'烧录工具已运行。','FluxScope',0x40);return
    w=tk.Tk();w.title('FluxScope / ESP32 Flasher');w.geometry('920x760');w.minsize(790,660);w.configure(bg='#f3f6f3')
    style=ttk.Style();style.theme_use('clam');style.configure('.',font=('Microsoft YaHei UI',10));style.configure('TFrame',background='#f3f6f3');style.configure('TLabel',background='#f3f6f3',foreground='#183b2c');style.configure('TButton',padding=8);style.configure('Accent.TButton',background='#17694d',foreground='white')
    body=ttk.Frame(w,padding=20);body.pack(fill='both',expand=True)
    ttk.Label(body,text='ESP32 固件烧录工作台',font=('Microsoft YaHei UI',23,'bold')).pack(anchor='w')
    ttk.Label(body,text='FLUXSCOPE   /   PORTABLE FLASHER   /   ESPTOOL').pack(anchor='w',pady=(0,16))
    form=ttk.Frame(body);form.pack(fill='x')
    port=tk.StringVar(value='');chip=tk.StringVar(value='esp32s3');baud=tk.StringVar(value='460800');size=tk.StringVar(value='16');addr=tk.StringVar(value='0x0');firm=tk.StringVar();backup=tk.BooleanVar(value=True)
    status=tk.StringVar(value='请选择 COM 口和合并固件');events=queue.Queue();busy=False;buttons=[];fields=[]
    def scan():
        values=[p.device for p in serial.tools.list_ports.comports()]
        ports.configure(values=values)
        if port.get() not in values:port.set('COM12' if 'COM12' in values else (values[0] if values else ''))
    def field(label,var,row,col,values=None):
        ttk.Label(form,text=label).grid(row=row,column=col,sticky='w',padx=4)
        widget=ttk.Combobox(form,textvariable=var,values=values,state='readonly') if values else ttk.Entry(form,textvariable=var)
        widget.grid(row=row+1,column=col,sticky='ew',padx=4,pady=(2,10));form.columnconfigure(col,weight=1);fields.append(widget);return widget
    ports=field('01 串口',port,0,0,['']);ports.configure(state='normal')
    field('芯片',chip,0,1,['esp32s3','esp32','esp32s2','esp32c3','esp32c6'])
    field('波特率',baud,0,2,['115200','230400','460800','921600'])
    field('Flash 容量 MiB',size,2,0,['4','8','16','32'])
    field('烧录地址',addr,2,1)
    ttk.Label(form,text='02 固件（合并 BIN）').grid(row=4,column=0,sticky='w',padx=4)
    e=ttk.Entry(form,textvariable=firm);e.grid(row=5,column=0,columnspan=2,sticky='ew',padx=4,pady=4);fields.append(e)
    def choose():
        p=filedialog.askopenfilename(filetypes=[('BIN','*.bin'),('All','*.*')])
        if p:firm.set(p)
    def button(parent,text,cmd,accent=False,grid=None):
        b=ttk.Button(parent,text=text,command=cmd,style='Accent.TButton' if accent else 'TButton')
        if grid:b.grid(row=grid[0],column=grid[1],sticky='ew',padx=4)
        else:b.pack(side='left',padx=(0,8))
        buttons.append(b)
    button(form,'选择固件',choose,grid=(5,2));button(form,'刷新串口',scan,grid=(3,2))
    check=ttk.Checkbutton(body,text='烧录前备份完整 Flash（备份失败即停止）',variable=backup);check.pack(anchor='w',pady=10);fields.append(check)
    actions=ttk.Frame(body);actions.pack(fill='x',pady=5)
    log=tk.Text(body,bg='#182821',fg='#d8eee1',insertbackground='white',wrap='word',font=('Consolas',10),state='disabled');log.pack(fill='both',expand=True,pady=10)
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
    def tick():
        nonlocal busy
        while True:
            try:k,s=events.get_nowait()
            except queue.Empty:break
            log.configure(state='normal');log.insert('end',s+'\n');log.see('end');log.configure(state='disabled')
            if k=='done':
                busy=False;progress.stop();status.set(s)
                for b in buttons+fields:b.configure(state='normal')
        w.after(150,tick)
    def close():
        if busy:messagebox.showinfo('处理中','烧录期间不能关闭程序。');return
        w.destroy()
    w.protocol('WM_DELETE_WINDOW',close);scan();tick()
    if '--smoke' in sys.argv:w.after(1000,w.destroy)
    w.mainloop()
if __name__=='__main__':main()
