"""User-visible state regression for field-reported native controls."""
import json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tkinter as tk
from tkinter import ttk
import native_controls as N
import operation_view as O
import flasher_paths as P

class FieldReview(unittest.TestCase):
 def window(self):
  try:w=tk.Tk()
  except tk.TclError:self.skipTest('Native display unavailable')
  self.addCleanup(self.destroy,w);N.theme(w,modern=True);w.geometry('760x420');return w
 def destroy(self,w):
  for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
  w.destroy()
 def test_hover_survives_policy_refresh_and_disabled_blocks_action(self):
  w=self.window();calls=[];b=ttk.Button(w,text='刷新串口',command=lambda:calls.append(1));b.pack(padx=20,pady=20);w.update();b.event_generate('<Enter>');w.update()
  self.assertTrue(b.instate(['active']));style=ttk.Style(w);hover=style.lookup('TButton','background',b.state())
  for _ in range(50):N.apply_state(b,'normal');w.update()
  self.assertTrue(b.instate(['active']));self.assertEqual(style.lookup('TButton','background',b.state()),hover)
  self.assertNotEqual(style.lookup('TButton','background'),style.lookup('Card.TFrame','background'))
  N.apply_state(b,'disabled');b.invoke();self.assertFalse(calls);self.assertNotEqual(style.lookup('TButton','foreground',['disabled']),style.lookup('TButton','foreground',['!disabled']))
  N.apply_state(b,'normal');b.invoke();self.assertEqual(calls,[1])
 def test_progress_only_during_matching_task_and_remains_compact(self):
  w=self.window();anchor=ttk.Frame(w);anchor.pack(side='bottom',fill='x');content=ttk.Frame(w);content.pack(fill='both',expand=True);progress=O.progress_overlay(w,anchor)
  with tempfile.TemporaryDirectory() as d:
   panel=O.Panel(progress.master,progress,tk.StringVar(w),Path(d)/'history.json');w.update();self.assertFalse(progress._feedback_surface.winfo_ismapped())
   first=panel.begin('下载固件');w.update();self.assertTrue(progress._feedback_surface.winfo_ismapped());self.assertLess(progress.winfo_width(),w.winfo_width()*.8);panel.update(first,'下载',50,100);self.assertEqual(progress.cget('value'),50)
   for size in ['760x420','560x620','1000x730']:
    w.geometry(size);panel.update(first,'正在核对完整固件与网页镜像的一致性及下载摘要，完成后可继续操作',50,100);w.update();surface=progress._feedback_surface;reserve=progress._feedback_reserve
    self.assertGreaterEqual(surface.winfo_rooty(),content.winfo_rooty()+content.winfo_height())
    self.assertGreaterEqual(surface.winfo_rooty(),reserve.winfo_rooty());self.assertLessEqual(surface.winfo_rooty()+surface.winfo_height(),reserve.winfo_rooty()+reserve.winfo_height())
    self.assertAlmostEqual(surface.winfo_rootx()+surface.winfo_width()/2,reserve.winfo_rootx()+reserve.winfo_width()/2,delta=1)
   second=panel.begin('核对摘要');panel.finish(first,True,'旧回调');w.update();self.assertTrue(panel.active);self.assertTrue(progress._feedback_surface.winfo_ismapped())
   panel.finish(second,False,'校验失败');w.update();self.assertFalse(progress._feedback_surface.winfo_ismapped());self.assertFalse(progress._feedback_reserve.winfo_ismapped());self.assertIn('失败',panel.detail.get());self.assertEqual(len(json.loads(panel.path.read_text(encoding='utf-8'))),1)
 def test_download_folder_persists_and_versions_do_not_overwrite(self):
  with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'LOCALAPPDATA':d}):
   folder=Path(d)/'chosen';folder.mkdir();self.assertEqual(P.load(),'');self.assertEqual(P.save(folder),str(folder.resolve()));self.assertEqual(P.load(),str(folder.resolve()))
   one=P.destination(P.load(),{'version':'1.2.33'});two=P.destination(P.load(),{'version':'1.2.34'});self.assertNotEqual(one,two);self.assertEqual(one.parent,folder.resolve());self.assertFalse(one.exists());self.assertIsNone(P.destination('',{}));self.assertRaises(ValueError,P.destination,str(folder),{'version':'../escape'})
   self.assertTrue(P.engine_directory().is_dir())

if __name__=='__main__':unittest.main()
