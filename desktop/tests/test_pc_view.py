"""PC presentation keeps its real controls reachable at the original minimum size."""
import os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pc

class PCView(unittest.TestCase):
 def test_original_actions_scroll_and_persistent_hover(self):
  import tkinter as tk
  from tkinter import ttk
  import component_status as D
  original=tk.Tk
  result=[]
  def create():
   try:w=original()
   except tk.TclError:self.skipTest('Native display unavailable')
   w.withdraw()
   def verify():
    try:
     def children(node):
      for c in node.winfo_children():
       yield c
       yield from children(c)
     controls={str(c.cget('text')):c for c in children(w) if isinstance(c,ttk.Button)}
     self.assertEqual(set(controls),{'检测连接','打开工作台','浏览器打开','云端资源','云端推理','复制地址','检测更新','更新软件','导出诊断包'})
     self.assertTrue(controls['更新软件'].instate(['disabled']))
     style=ttk.Style(w);button=controls['检测连接'];button.state(['active'])
     self.assertEqual(style.lookup('TButton','background',button.state()),'#dce8f8')
     for size in ['530x340','720x600']:
      w.geometry(size);w.deiconify();w.update()
      canvas=next(c for c in children(w) if isinstance(c,tk.Canvas) and not getattr(c,'_fluxscope_logo',False))
      for fraction in (0,1):
       canvas.yview_moveto(fraction);w.update()
       for c in controls.values():
        self.assertGreaterEqual(c.winfo_rootx(),w.winfo_rootx())
        self.assertLessEqual(c.winfo_rootx()+c.winfo_width(),w.winfo_rootx()+w.winfo_width())
      export=controls['导出诊断包']
      self.assertLessEqual(export.winfo_rooty()+export.winfo_height(),canvas.winfo_rooty()+canvas.winfo_height())
     result.append(True)
    finally:
     for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
     w.destroy()
   w.after(150,verify);return w
  with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'LOCALAPPDATA':folder}),patch.object(pc.R,'special_mode',return_value=False),patch.object(D,'start',return_value={'version':pc.R.VERSION}),patch('tkinter.Tk',side_effect=create),patch.object(sys,'argv',['pc.py']):
   pc.main()
  self.assertEqual(result,[True])

 def test_update_hover_survives_controller_ticks(self):
  import tkinter as tk
  from tkinter import ttk
  from types import SimpleNamespace
  import component_status as D
  import diagnostics
  original=tk.Tk;result=[]
  with tempfile.TemporaryDirectory() as folder:
   def create():
    try:w=original()
    except tk.TclError:self.skipTest('Native display unavailable')
    w.withdraw();attempts=[0]
    def visit(node):
     for c in node.winfo_children():
      yield c
      yield from visit(c)
    def close():
     for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
     w.destroy()
    def finish(button):
     result.append(button.instate(['active']) and not button.instate(['disabled']));close()
    def poll():
     controls={str(c.cget('text')):c for c in visit(w) if isinstance(c,ttk.Button)}
     if not attempts[0]:controls['检测更新'].invoke()
     attempts[0]+=1
     if not controls['更新软件'].instate(['disabled']):
      controls['更新软件'].state(['active']);w.after(300,lambda:finish(controls['更新软件']))
     elif attempts[0]<100:w.after(25,poll)
     else:result.append(False);close()
    w.after(150,poll);return w
   with patch.dict(os.environ,{'LOCALAPPDATA':folder}),patch.object(pc.R,'special_mode',return_value=False),patch.object(pc.R,'component_release',return_value={'version':'99.0.0','tag':'test-only'}),patch.object(D,'start',return_value={'version':pc.R.VERSION}),patch.object(D,'registry',return_value=SimpleNamespace(parent=Path(folder))),patch.object(diagnostics,'emit'),patch('tkinter.Tk',side_effect=create),patch.object(sys,'argv',['pc.py']):
    pc.main()
  self.assertEqual(result,[True],'Periodic PC state refresh erased hover on an enabled update button')

if __name__=='__main__':unittest.main()
