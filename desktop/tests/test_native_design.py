"""Approved presentation uses original variables, callbacks and state locks."""
import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tkinter as tk
import manager as M
import native_controls as N

class Design(unittest.TestCase):
 def test_repaint_requires_component_opt_in(self):
  import native_design as D
  w=tk.Tk()
  try:
   D.finish(w);w.update();self.assertFalse(hasattr(w,'_fluxscope_paint_guard'))
   D.finish(w,repaint=True);w.update();self.assertTrue(hasattr(w,'_fluxscope_paint_guard'))
  finally:w.destroy()
 def test_project_disclosure_retains_real_draft_and_controller(self):
  with tempfile.TemporaryDirectory() as d,patch.object(M.C,'ROOT',Path(d)),patch.object(M.S,'collect',return_value={'checked':1,'components':[]}):
   try:w=tk.Tk()
   except tk.TclError:self.skipTest('Native display unavailable')
   try:
    m=M.Manager(w);m.next_check=float('inf');w.update()
    original=m.path_entry;value=str(Path(d)/'original project');m.path.set(value)
    m.config_toggle.invoke();w.update();self.assertFalse(m.config_panel.winfo_manager())
    m.config_toggle.invoke();w.update();self.assertIs(original,m.path_entry);self.assertEqual(m.path.get(),value)
    self.assertTrue(m.config_panel.winfo_manager());self.assertTrue(w._fluxscope_modern)
    self.assertEqual(str(m.tabs.tab(m.service_tab,'text')),'服务与连接')
    m.device_settings();w.update()
    dialog=next(x for x in w.winfo_children() if isinstance(x,tk.Toplevel))
    self.assertEqual(dialog.cget('background'),'#f5f7fa');dialog.destroy()
   finally:
    for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
    w.destroy()
 def test_modern_theme_is_explicit_and_legacy_style_still_available(self):
  try:w=tk.Tk()
  except tk.TclError:self.skipTest('Native display unavailable')
  try:
   N.theme(w);self.assertFalse(getattr(w,'_fluxscope_modern',False))
   s=N.theme(w,modern=True);self.assertEqual(s.lookup('Accent.TButton','background'),'#3d73bd')
   for state in ((),('readonly',),('readonly','focus'),('focus',)):
    self.assertEqual(s.lookup('TCombobox','foreground',state),'#233349')
   self.assertEqual(s.lookup('TCombobox','foreground',('readonly','disabled')),'#8793a5')
   self.assertEqual(N.BODY_FONT,('Microsoft YaHei UI',10))
  finally:w.destroy()
