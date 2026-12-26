"""Native vertical viewport for forms at small window sizes and larger fonts."""
import tkinter as tk
from tkinter import ttk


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
