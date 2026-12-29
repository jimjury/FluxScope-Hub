"""Native grouped controls, small offline icons and status feedback."""
import math
import tkinter as tk
from tkinter import ttk
from tkinter import font as tkfont

BG='#f3f6f3';FG='#203b30';MUTED='#687c6e'
BODY_FONT=('Microsoft YaHei UI',10)
TITLE_FONT=('Microsoft YaHei UI',17,'bold')
CARD_FONT=('Microsoft YaHei UI',11,'bold')

def theme(window,modern=False):
    style=ttk.Style(window);style.theme_use('clam')
    for name in ('TkDefaultFont','TkTextFont','TkMenuFont','TkHeadingFont','TkCaptionFont','TkSmallCaptionFont','TkIconFont','TkTooltipFont'):
        try:tkfont.nametofont(name,root=window).configure(family=BODY_FONT[0],size=BODY_FONT[1])
        except tk.TclError:pass
    style.configure('.',font=BODY_FONT)
    for name in ('TEntry','TCombobox','TButton','TLabel','Treeview'):style.configure(name,font=BODY_FONT)
    window.option_add('*TCombobox*Listbox.font',BODY_FONT)
    for name,color in [('TFrame',BG),('Card.TFrame','white')]:style.configure(name,background=color,bordercolor='#dce5db')
    style.configure('Card.TFrame',relief='solid',borderwidth=1)
    for name,color in [('TLabel',BG),('Card.TLabel','white'),('Muted.TLabel','white')]:style.configure(name,background=color,foreground=MUTED if name=='Muted.TLabel' else FG)
    style.configure('TButton',padding=(9,6),background='white',foreground=FG)
    style.map('TButton',foreground=[('disabled','#87958a')],background=[('disabled','#eef1ec'),('active','#eaf1e7')])
    style.configure('Accent.TButton',background='#1d6b50',foreground='white')
    style.map('Accent.TButton',background=[('disabled','#e9eee6'),('active','#15573f')],foreground=[('disabled','#7b8c76')])
    style.configure('Card.TCheckbutton',background='white',foreground=FG,padding=(0,4))
    style.configure('Treeview',rowheight=max(28,int(23*float(window.tk.call('tk','scaling')))))
    window.configure(bg=BG)
    if modern:
        import native_design
        native_design.apply(window,style)
    return style

def card(parent,title):
    frame=ttk.Frame(parent,padding=14,style='Card.TFrame')
    ttk.Label(frame,text=title,style='Card.TLabel',font=CARD_FONT).pack(anchor='w',pady=(0,9))
    body=ttk.Frame(frame,style='Card.TFrame');body.configure(relief='flat',borderwidth=0);body.pack(fill='both',expand=True)
    return frame,body

def label(parent,text='',variable=None,muted=False):
    widget=ttk.Label(parent,text=text,textvariable=variable,style='Muted.TLabel' if muted else 'Card.TLabel',justify='left',wraplength=280)
    def fit(event):
        if event.width<=20:return
        width=max(80,event.width-2)
        if int(widget.cget('wraplength'))!=width:widget.configure(wraplength=width)
    widget.bind('<Configure>',fit,add='+')
    return widget

def icon(window,name):
    cache=getattr(window,'_native_icons',None)
    if cache is None:cache={};window._native_icons=cache
    size=max(16,round(16*float(window.tk.call('tk','scaling'))/(96/72)))
    if (name,size) in cache:return cache[name,size]
    image=tk.PhotoImage(master=window,width=size,height=size)
    def dot(x,y):
        x=round(x*size/20);y=round(y*size/20)
        if 0<=x<size and 0<=y<size:image.put('#3d73bd' if getattr(window.winfo_toplevel(),'_fluxscope_modern',False) else '#356047',(x,y))
    def line(a,b):
        n=max(1,int(max(abs(b[0]-a[0]),abs(b[1]-a[1]))*size/10))
        for i in range(n+1):dot(a[0]+(b[0]-a[0])*i/n,a[1]+(b[1]-a[1])*i/n)
    if name=='refresh':
        points=[(10+7*math.cos(t),10+7*math.sin(t)) for t in [i*math.pi/80 for i in range(12,149)]]
        for a,b in zip(points,points[1:]):line(a,b)
        for a,b in [((17,3),(17,8)),((17,8),(12,8))]:line(a,b)
    else:
        shapes={'folder':[(2,6),(8,6),(10,8),(18,8),(17,17),(2,17),(2,4),(7,4),(9,6)],'copy':[(7,7),(17,7),(17,18),(7,18),(7,7),(3,7),(3,2),(13,2),(13,7)],'download':[(10,2),(10,13),(6,9),(10,13),(14,9)],'close':[(5,5),(15,15),(10,10),(15,5),(5,15)]}
        points=shapes.get(name,shapes['folder'])
        for a,b in zip(points,points[1:]):line(a,b)
    cache[name,size]=image;return image

def grouped(parent):
    frame=ttk.Frame(parent,style='Card.TFrame');frame.configure(relief='flat',borderwidth=0);return frame

def apply_state(widget,state):
    """Do not reset transient hover/pressed flags on each policy refresh."""
    configure_changed(widget,state=state)

def configure_changed(widget,**options):
    changed={key:value for key,value in options.items() if str(widget.cget(key))!=str(value)}
    if changed:widget.configure(**changed)

def set_value(variable,value):
    if variable.get()!=value:variable.set(value)
