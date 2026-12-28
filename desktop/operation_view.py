"""Native, compact task feedback; all methods run on Tk's UI thread."""
import time,uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
import task_feedback as F

def progress_overlay(window,anchor):
    """A task-only surface inside a reserved footer lane, never over the workspace."""
    reserve=ttk.Frame(anchor)
    surface=ttk.Frame(reserve,padding=14,style='Card.TFrame')
    caption=ttk.Label(surface,style='Card.TLabel',wraplength=400,justify='left');caption.pack(fill='x',pady=(0,10))
    progress=ttk.Progressbar(surface,mode='indeterminate');progress.pack(fill='x')
    progress._feedback_anchor=anchor;progress._feedback_surface=surface;progress._feedback_caption=caption;progress._feedback_reserve=reserve
    def position(event=None):
        if event is not None and event.widget is not reserve:return
        if not reserve.winfo_manager():return
        width=min(460,max(100,reserve.winfo_width()-8))
        caption.configure(wraplength=max(140,width-30))
        surface.place(relx=.5,y=4,anchor='n',width=width)
        height=max(80,surface.winfo_reqheight()+8)
        if reserve.winfo_reqheight()!=height:reserve.configure(height=height)
    def show():
        peers=[child for child in anchor.winfo_children() if child is not reserve and child.winfo_manager()=='pack']
        reserve.pack(fill='x',**({'before':peers[0]} if peers else {}));position()
    def hide():surface.place_forget();reserve.pack_forget()
    progress._feedback_show=show;progress._feedback_hide=hide
    reserve.bind('<Configure>',position,add='+')
    surface.bind('<Configure>',lambda event:position(),add='+')
    return progress

class Panel:
    def __init__(self,parent,progress,status,path):
        self.progress=progress;self.status=status;self.path=Path(path);self.id=None;self.active=False;self.retry=None
        anchor=getattr(progress,'_feedback_anchor',parent)
        self.row=ttk.Frame(anchor);self.row.pack(fill='x',pady=(6,8),**({'before':progress} if progress.winfo_manager()=='pack' and anchor is parent else {}))
        self.detail=tk.StringVar();label=ttk.Label(self.row,textvariable=self.detail,wraplength=850);label.pack(side='left',fill='x',expand=True);label.bind('<Configure>',lambda e:label.configure(wraplength=max(80,e.width-2)))
        if hasattr(progress,'_feedback_caption'):progress._feedback_caption.configure(textvariable=self.detail)
        self.retry_button=ttk.Button(self.row,text='重试',command=self.retry_action,state='disabled');self.retry_button.pack(side='right',padx=(8,0))
        ttk.Button(self.row,text='操作记录',command=self.show_history).pack(side='right',padx=(8,0))
        self.output=None;self.folder_button=ttk.Button(self.row,text='打开目录',command=self.open_output)
        self.row.after(500,self.tick)
    def begin(self,name,retry=None):
        self.id=uuid.uuid4().hex;self.name=name;self.start=time.monotonic();self.active=True;self.retry=retry;self.transfer=None;self.phase=name;self.last_progress=None
        self.output=None;self.folder_button.pack_forget();self.status.set(name+'…');self.retry_button.configure(state='disabled');self.progress.configure(mode='indeterminate');self.progress.start(12);self.tick_text()
        if hasattr(self.progress,'_feedback_show'):self.progress._feedback_show()
        return self.id
    def update(self,identity,text,current=None,total=None):
        if identity!=self.id or not self.active:return
        if self.phase!=text:self.transfer=None
        self.phase=text
        if total and current is not None:
            now=time.monotonic()
            if self.transfer is None:self.transfer=(now,current)
            elapsed=now-self.transfer[0];amount=max(0,current-self.transfer[1]);speed=amount/elapsed if elapsed>=2 else 0
            self.progress.stop();self.progress.configure(mode='determinate',maximum=total,value=min(current,total))
            self.last_progress=f'{100*min(current,total)/total:.0f}% · {current/1024**2:.1f}/{total/1024**2:.1f} MiB'
            if speed>0:self.last_progress+=f' · {speed/1024**2:.1f} MiB/s · 预计剩余 {max(0,(total-current)/speed):.0f}秒'
        else:
            self.last_progress=None;self.progress.stop();self.progress.configure(mode='indeterminate');self.progress.start(12)
        self.tick_text()
    def tick_text(self):
        if self.active:self.detail.set(self.phase+' · '+((self.last_progress+' · ') if self.last_progress else '')+f'已用 {time.monotonic()-self.start:.0f}秒')
    def tick(self):
        self.tick_text();self.row.after(500,self.tick)
    def finish(self,identity,ok,text,notify=False,path=None):
        if identity!=self.id or not self.active:return
        self.active=False;self.progress.stop();self.progress.configure(mode='determinate',maximum=100,value=100 if ok else 0)
        if hasattr(self.progress,'_feedback_hide'):self.progress._feedback_hide()
        elif hasattr(self.progress,'_feedback_surface'):self.progress._feedback_surface.place_forget()
        elapsed=time.monotonic()-self.start;self.status.set(F.summary(text));self.detail.set(self.name+' · '+('成功' if ok else '失败')+f' · 耗时 {elapsed:.1f}秒')
        self.retry_button.configure(state='normal' if not ok and self.retry else 'disabled')
        if ok and path:
            output=Path(path);self.output=output.parent if output.is_file() else output;self.folder_button.pack(side='right',padx=(8,0))
        try:F.record(self.path,dict(time=time.strftime('%Y-%m-%d %H:%M:%S'),action=self.name,status='成功' if ok else '失败',result=text,elapsed=round(elapsed,1)))
        except OSError:self.detail.set(self.detail.get()+' · 操作记录保存失败，请查看磁盘权限')
        if notify:(messagebox.showinfo if ok else messagebox.showerror)(self.name,text,parent=self.row.winfo_toplevel())
    def open_output(self):
        if self.output:
            try:
                import releases
                releases.open_folder(self.output)
            except (OSError,ValueError) as error:messagebox.showerror('打开目录',str(error),parent=self.row.winfo_toplevel())
    def retry_action(self):
        if not self.active and self.retry:self.retry()
    def show_history(self):
        if getattr(self,'history_window',None) is not None and self.history_window.winfo_exists():self.history_window.lift();return
        rows=F.history(self.path);w=tk.Toplevel(self.row);self.history_window=w;w.title('操作记录');w.geometry('720x420');w.transient(self.row.winfo_toplevel())
        frame=ttk.Frame(w,padding=12);frame.pack(fill='both',expand=True)
        text=tk.Text(frame,wrap='word',font=('Microsoft YaHei UI',10));scroll=ttk.Scrollbar(frame,command=text.yview);scroll.pack(side='right',fill='y');text.configure(yscrollcommand=scroll.set);text.pack(fill='both',expand=True)
        text.insert('1.0','\n\n'.join(f"{r.get('time','')}  {r.get('action','')} · {r.get('status','')}\n{r.get('result','')}" for r in reversed(rows)) or '暂无操作记录');text.configure(state='disabled');w.bind('<Escape>',lambda e:w.destroy())
        w.update_idletasks();parent=self.row.winfo_toplevel();w.geometry('+%d+%d'%(max(0,parent.winfo_rootx()+(parent.winfo_width()-w.winfo_width())//2),max(0,parent.winfo_rooty()+(parent.winfo_height()-w.winfo_height())//2)))
