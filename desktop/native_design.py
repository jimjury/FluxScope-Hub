"""Approved light desktop presentation; no service, file or device actions."""
import tkinter as tk
from tkinter import ttk
import native_controls as N
import native_paint
BG='#f5f7fa';INK='#233349';BLUE='#3d73bd';LINE='#dfe5ee';MUTED='#687991'
def apply(w, s):
 w._fluxscope_modern=True
 for name in ('TFrame','TLabel','TNotebook','TCheckbutton'):s.configure(name,background=BG,foreground=INK)
 s.configure('Card.TFrame',background='white',bordercolor=LINE)
 s.configure('Inner.TFrame',background='white',borderwidth=0)
 s.configure('Card.TLabel',background='white',foreground=INK);s.configure('Muted.TLabel',foreground=MUTED,background='white')
 s.configure('Card.TCheckbutton',background='white',foreground=INK)
 s.configure('TButton',background='#f0f4f9',foreground=INK,bordercolor='#bdcadd',padding=(10,6),width=0,focusthickness=1,focuscolor=BLUE)
 s.map('TButton',background=[('disabled','#edf1f6'),('pressed','#cfddf0'),('active','#dce8f8')],foreground=[('disabled','#8793a5'),('!disabled',INK)],bordercolor=[('disabled','#dce2eb'),('active',BLUE),('!disabled','#bdcadd')])
 s.configure('Accent.TButton',background=BLUE,foreground='white',bordercolor=BLUE)
 s.map('Accent.TButton',background=[('disabled','#dbe4f0'),('pressed','#294f86'),('active','#315f9e')],foreground=[('disabled','#7b899b'),('!disabled','white')],bordercolor=[('disabled','#cbd6e4'),('!disabled',BLUE)])
 s.configure('TEntry',fieldbackground='white',foreground=INK,bordercolor=LINE,padding=7)
 s.configure('TCombobox',fieldbackground='white',foreground=INK,bordercolor=LINE,padding=6,arrowsize=17,arrowcolor=MUTED)
 # clam defaults readonly+focus text to white; our light field must override
 # that state as well as normal text, otherwise focused values disappear.
 s.map('TCombobox',foreground=[('disabled','#8793a5'),('!disabled',INK)],fieldbackground=[('readonly','white')],selectbackground=[('readonly','#eaf1fb')],selectforeground=[('readonly',INK)])
 s.configure('TNotebook',tabmargins=(0,0,0,12),borderwidth=0)
 s.configure('TNotebook.Tab',padding=(18,11),background=BG,foreground=MUTED,borderwidth=0)
 s.map('TNotebook.Tab',background=[('selected','#e7effa')],foreground=[('selected',BLUE)])
 s.configure('Treeview',background='white',fieldbackground='white',foreground=INK,bordercolor=LINE,rowheight=38)
 s.configure('Treeview.Heading',background='#edf2f8',foreground=MUTED,padding=(10,10),relief='flat',font=N.BODY_FONT)
 s.map('Treeview',background=[('selected','#e7effa')],foreground=[('selected',INK)])
 s.configure('TProgressbar',background=BLUE,troughcolor='#e4eaf2',borderwidth=0)
 for name in ('TButton','TEntry','TCombobox'):s.configure(name,lightcolor=LINE,darkcolor=LINE,bordercolor=LINE,relief='solid',borderwidth=1)
 s.configure('Accent.TButton',lightcolor=BLUE,darkcolor=BLUE,bordercolor=BLUE)
 s.configure('TNotebook',lightcolor=BG,darkcolor=BG,bordercolor=BG)
 s.configure('TNotebook.Tab',lightcolor=BG,darkcolor=BG,bordercolor=BG,relief='flat')
 w.configure(bg=BG);return s

def restyle(parent,inside=False):
 for c in parent.winfo_children():
  card=inside or isinstance(c,ttk.Frame) and str(c.cget('style'))=='Card.TFrame'
  if inside and isinstance(c,ttk.Frame) and not c.cget('style'):c.configure(style='Inner.TFrame')
  if inside and isinstance(c,ttk.Label) and not c.cget('style'):c.configure(style='Card.TLabel')
  if isinstance(c,tk.Canvas) and not getattr(c,'_fluxscope_logo',False):c.configure(bg=BG)
  if isinstance(c,tk.Text):c.configure(bg='#f8fafd',fg=INK,insertbackground=INK,highlightbackground=LINE)
  restyle(c,card)

def finish(w,*,repaint=False):
    restyle(w)
    if repaint:native_paint.install(w)
    if getattr(w,'_fluxscope_design_observer',False):return
    w._fluxscope_design_observer=True
    def mapped(event):
        if isinstance(event.widget,tk.Toplevel):
            dialog=event.widget
            dialog.configure(bg=BG)
            if getattr(w,'_fluxscope_paint_guard',None) is not None:
                try:native_paint.native_surface.prepare(dialog)
                except (tk.TclError,OSError) as error:dialog._fluxscope_surface_error=type(error).__name__
            def settled():
                if dialog.winfo_exists():
                    restyle(dialog)
                    guard=getattr(w,'_fluxscope_paint_guard',None)
                    if guard is not None:guard.request()
            w.after_idle(settled)
    w.bind_class('Toplevel','<Map>',mapped,add='+')

def brand(frame,label):
    logo=tk.Canvas(frame,width=30,height=30,bg=BLUE,highlightthickness=0)
    logo._fluxscope_logo=True
    logo.create_line(3,16,8,16,11,7,16,24,20,12,24,16,28,16,fill='white',width=2)
    logo.pack(side='left',before=label,padx=(0,12))
