"""Native vertical viewport for forms at small window sizes and larger fonts."""
import tkinter as tk
from tkinter import ttk

def window_box(area,width,height):
    left,top,right,bottom=area
    width=min(width,max(320,right-left-40));height=min(height,max(300,bottom-top-80))
    return width,height,left+max(12,(right-left-width)//2),top+16

def fit_window(window,width,height,min_width=850,min_height=680):
    area=(0,0,window.winfo_screenwidth(),window.winfo_screenheight())
    try:
        import ctypes
        from ctypes import wintypes
        rect=wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030,0,ctypes.byref(rect),0):area=(rect.left,rect.top,rect.right,rect.bottom)
    except (AttributeError,OSError):pass
    width,height,x,y=window_box(area,width,height)
    window.minsize(min(min_width,width),min(min_height,height));window.geometry(f'{width}x{height}+{x}+{y}')


def scrollable(parent,padding=14):
    outer=ttk.Frame(parent);canvas=tk.Canvas(outer,highlightthickness=0,borderwidth=0,background='#f3f6f3')
    bar=ttk.Scrollbar(outer,orient='vertical',command=canvas.yview);bar.pack(side='right',fill='y')
    canvas.configure(yscrollcommand=bar.set);canvas.pack(side='left',fill='both',expand=True)
    body=ttk.Frame(canvas,padding=padding);item=canvas.create_window(0,0,anchor='nw',window=body)
    body.bind('<Configure>',lambda event:canvas.configure(scrollregion=canvas.bbox('all')))
    def resize(event):
        canvas.itemconfigure(item,width=event.width)
        for child in body.winfo_children():
            if isinstance(child,ttk.Label) and child.cget('wraplength'):child.configure(wraplength=max(180,event.width-2*padding))
    canvas.bind('<Configure>',resize)
    def wheel(event):
        target=event.widget
        if target.winfo_class() in ('Text','TCombobox','Treeview'):return
        while target is not None:
            if target==body or target==canvas:
                canvas.yview_scroll(-int(event.delta/120) if getattr(event,'delta',0) else -1 if event.num==4 else 1,'units');return 'break'
            target=getattr(target,'master',None)
    top=outer.winfo_toplevel();top.bind('<MouseWheel>',wheel,add='+');top.bind('<Button-4>',wheel,add='+');top.bind('<Button-5>',wheel,add='+')
    return outer,body,canvas
