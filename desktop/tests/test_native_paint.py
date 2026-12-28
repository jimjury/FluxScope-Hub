import sys,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tkinter as tk
from tkinter import ttk
import native_paint as P

class Repaint(unittest.TestCase):
 def setUp(self):
  self.w=tk.Tk();self.w.geometry('520x360');self.w.update()
 def tearDown(self):
  if self.w.winfo_exists():self.w.destroy()
 def test_coalesces_events_without_polling_or_reentrant_updates(self):
  paint=Mock();guard=P.Guard(self.w,paint)
  for _ in range(1000):guard.request()
  self.w.update();self.assertEqual(paint.call_count,1);self.assertIsNone(guard.pending)
  self.w.update();self.assertEqual(paint.call_count,1)
  child=ttk.Frame(self.w);guard.mapped(SimpleNamespace(widget=child));self.w.update();self.assertEqual(paint.call_count,1)
 def test_real_notebook_restore_and_dialog_leave_values_and_actions_unchanged(self):
  tabs=ttk.Notebook(self.w);tabs.pack(fill='both',expand=True);a=ttk.Frame(tabs);b=ttk.Frame(tabs);tabs.add(a,text='A');tabs.add(b,text='B')
  value=tk.StringVar(value='original draft');entry=ttk.Entry(a,textvariable=value);entry.pack();calls=[]
  choice=tk.StringVar(value='30分钟');combo=ttk.Combobox(a,textvariable=choice,values=['关闭','30分钟'],state='readonly');combo.pack()
  exposes=[];combo.bind('<Expose>',lambda event:exposes.append((event.width,event.height)),add='+')
  button=ttk.Button(a,text='danger',state='disabled',command=lambda:calls.append(1));button.pack()
  guard=P.install(self.w);self.assertIs(P.install(self.w),guard)
  for _ in range(20):
   tabs.select(b);self.w.update();tabs.select(a);self.w.update()
   dialog=tk.Toplevel(self.w);ttk.Label(dialog,text='close').pack();self.w.update();dialog.destroy();self.w.update()
   self.w.withdraw();self.w.update();self.w.deiconify();self.w.update()
  self.assertEqual(value.get(),'original draft');self.assertEqual(calls,[]);self.assertTrue(button.instate(['disabled']))
  self.assertEqual(choice.get(),'30分钟');self.assertTrue(combo.instate(['readonly']));self.assertTrue(exposes)
  self.assertFalse(hasattr(self.w,'_fluxscope_paint_error'));self.assertIsNone(guard.pending)
 def test_hidden_and_destroyed_windows_are_not_painted(self):
  self.w.withdraw();paint=Mock();g=P.Guard(self.w,paint);self.w.update();paint.assert_not_called()
  self.w.deiconify();self.w.update();self.assertGreater(paint.call_count,0)
  g.request();self.w.destroy();self.assertTrue(g.closed);self.assertIsNone(g.pending)
  # Make tearDown safe after an intentionally destroyed interpreter.
  self.w=Mock();self.w.winfo_exists.return_value=False
 def test_native_failure_keeps_tk_usable_and_records_diagnostic(self):
  g=P.Guard(self.w,Mock(side_effect=OSError('controlled paint failure')));self.w.update()
  self.assertEqual(self.w._fluxscope_paint_error,'OSError');self.assertIsNone(g.pending)
  marker=[];self.w.after_idle(lambda:marker.append(True));self.w.update();self.assertEqual(marker,[True])
 def test_startup_ready_callback_follows_real_mapping(self):
  self.w.withdraw();calls=[];P.reveal(self.w,lambda:calls.append(self.w.winfo_viewable()))
  self.assertEqual(calls,[]);self.w.update();self.assertEqual(calls,[1])
 def test_child_toplevel_destroy_repaints_its_owner(self):
  paint=Mock();g=P.Guard(self.w,paint);self.w.update()
  child=tk.Toplevel(self.w);ttk.Label(child,text='dialog').pack();self.w.update();paint.reset_mock()
  child.destroy();self.w.update();self.assertGreaterEqual(paint.call_count,1)
  self.assertIsNone(g.pending)
 def test_dialog_style_settles_before_repaint_and_closed_dialog_callback_is_safe(self):
  import native_design as D
  D.finish(self.w,repaint=True);self.w.update();guard=P.install(self.w);paint=Mock();guard.painter=paint
  child=tk.Toplevel(self.w);draft=tk.StringVar(value='dialog draft')
  entry=ttk.Entry(child,textvariable=draft);entry.pack();self.w.update()
  self.assertEqual(child.cget('background'),D.BG);paint.assert_called()
  self.assertEqual(draft.get(),'dialog draft')
  child.destroy();self.w.update();self.assertIsNone(guard.pending)
  # Closing between Map and its idle styling must not touch a stale widget.
  child=tk.Toplevel(self.w);D.finish(self.w);child.destroy();self.w.update()
  self.assertFalse(hasattr(self.w,'_fluxscope_paint_error'))

if __name__=='__main__':unittest.main()
