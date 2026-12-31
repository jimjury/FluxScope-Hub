"""Paragraphs use allocated native space, without forcing short fields wide."""
import os,sys,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tkinter as tk
from tkinter import ttk,font
import native_controls as N

@unittest.skipUnless(os.name=='nt','Native Windows controls')
class Labels(unittest.TestCase):
    def test_paragraph_tracks_allocated_width_across_resize(self):
        w=tk.Tk();w.maxsize(2000,1400)
        try:
            N.theme(w);card=ttk.Frame(w,padding=16);card.pack(fill='both',expand=True)
            paragraph=N.label(card,text='与设备 Flash 备份独立。新软件启动成功前保留临时回滚文件。');paragraph.pack(fill='x')
            short=N.label(card,text='串口');short.pack(anchor='w')
            for width in (760,380,900,380):
                w.geometry(f'{width}x240');end=time.monotonic()+3
                while True:
                    w.update_idletasks()
                    if w.winfo_width()==width and card.winfo_width()==width and paragraph.winfo_width()==width-32 and int(paragraph.cget('wraplength'))==width-34:break
                    if time.monotonic()>end:self.fail('Native label width did not settle')
                    w.tk.dooneevent(2)
                self.assertLessEqual(paragraph.winfo_x()+paragraph.winfo_width(),card.winfo_width())
                self.assertLess(short.winfo_width(),100)
                if width>=760:self.assertLessEqual(paragraph.winfo_reqheight(),font.Font(font=paragraph.cget('font')).metrics('linespace')*2+6)
        finally:w.destroy()
