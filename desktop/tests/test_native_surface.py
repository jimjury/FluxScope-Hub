"""Real Windows surface attributes and change-only rendering contracts."""
import sys,os,ctypes,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import tkinter as tk
from tkinter import ttk
from ctypes import wintypes as W
import native_surface as S
import native_controls as N

@unittest.skipUnless(os.name=='nt','Windows surface')
class Surface(unittest.TestCase):
 def setUp(self):
  self.w=tk.Tk();self.w.withdraw();self.addCleanup(self.w.destroy)
  self.u=ctypes.WinDLL('user32',use_last_error=True)
  self.u.GetAncestor.argtypes=[W.HWND,W.UINT];self.u.GetAncestor.restype=W.HWND
  self.get=self.u.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p)==8 else self.u.GetWindowLongW
  self.get.argtypes=[W.HWND,ctypes.c_int];self.get.restype=ctypes.c_ssize_t
 def test_surface_is_opaque_persistent_and_does_not_enable_composited_tree(self):
  self.assertTrue(S.prepare(self.w));h=self.u.GetAncestor(self.w.winfo_id(),2)
  alpha=ctypes.c_ubyte();flags=W.DWORD();color=W.DWORD()
  self.u.GetLayeredWindowAttributes.argtypes=[W.HWND,ctypes.POINTER(W.DWORD),ctypes.POINTER(ctypes.c_ubyte),ctypes.POINTER(W.DWORD)]
  self.u.GetLayeredWindowAttributes.restype=W.BOOL
  for _ in range(4):
   self.w.deiconify();self.w.update();self.assertTrue(S.prepare(self.w))
   self.assertTrue(self.u.GetLayeredWindowAttributes(h,ctypes.byref(color),ctypes.byref(alpha),ctypes.byref(flags)))
   self.assertEqual(alpha.value,255);self.assertEqual(flags.value,2)
   self.assertFalse(self.get(h,-20)&0x02000000)
   self.assertEqual(float(self.w.attributes('-alpha')),1.0)
   self.w.iconify();self.w.update()
 def test_respects_existing_transparency_policy(self):
  self.w.attributes('-alpha',.75);self.assertFalse(S.prepare(self.w))
  self.assertAlmostEqual(float(self.w.attributes('-alpha')),.75)
 def test_failed_setup_restores_original_style(self):
  h=self.u.GetAncestor(self.w.winfo_id(),2);before=self.get(h,-20)
  put=self.u.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p)==8 else self.u.SetWindowLongW
  api=SimpleNamespace(GetAncestor=self.u.GetAncestor,SetLayeredWindowAttributes=Mock(return_value=False))
  setattr(api,'GetWindowLongPtrW' if ctypes.sizeof(ctypes.c_void_p)==8 else 'GetWindowLongW',self.get)
  setattr(api,'SetWindowLongPtrW' if ctypes.sizeof(ctypes.c_void_p)==8 else 'SetWindowLongW',put)
  with patch.object(S.ctypes,'WinDLL',return_value=api):self.assertRaises(OSError,S.prepare,self.w)
  self.assertEqual(self.get(h,-20),before);self.assertFalse(hasattr(self.w,'_fluxscope_surface_hwnd'))
 def test_same_value_does_not_run_trace_or_reconfigure_widget(self):
  v=tk.StringVar(self.w,value='unchanged');writes=[];v.trace_add('write',lambda *args:writes.append(v.get()))
  entry=ttk.Entry(self.w,textvariable=v);entry.pack();self.w.deiconify();self.w.update()
  with patch.object(entry,'configure',wraps=entry.configure) as configure:
   for _ in range(100):N.set_value(v,'unchanged');N.apply_state(entry,'normal')
   configure.assert_not_called();self.assertEqual(writes,[])
   N.set_value(v,'new');N.apply_state(entry,'disabled')
   self.assertEqual(writes,['new']);self.assertTrue(entry.instate(['disabled']));self.assertEqual(configure.call_count,1)

if __name__=='__main__':unittest.main()
