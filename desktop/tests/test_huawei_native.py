"""Actual Huawei Tk controls with disposable state; no SSH or production settings."""
import os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'desktop'),str(ROOT/'tools')]

@unittest.skipUnless(sys.platform=='win32' or os.environ.get('DISPLAY'),'Native display required')
class HuaweiNative(unittest.TestCase):
    def test_tabs_scroll_and_shared_access_context(self):
        import tkinter as tk
        import huawei_manager as H
        from access_registry import Registry
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);registry=Registry(root/'access.db')
            class Backend:
                def read_snapshot(self):return registry.snapshot(),True
            with patch.dict(os.environ,LOCALAPPDATA=directory),patch.object(H,'RemoteRegistry',return_value=Backend()) as connection,patch.object(H.Manager,'check_release'),patch.object(sys,'argv',['huawei-native-test']):
                w=tk.Tk()
                try:
                    m=H.Manager(w);w.geometry('1000x650+10+10')
                    def pump(seconds=.15):
                        until=time.monotonic()+seconds
                        while time.monotonic()<until:w.update();time.sleep(.005)
                    pump()
                    self.assertEqual([m.tabs.tab(t,'text') for t in m.tabs.tabs()],['云端部署 / 资源','访问管理','本地推理 / 设备','更新中心','诊断日志'])
                    self.assertGreater(m.remote_canvas.bbox('all')[3],m.remote_canvas.winfo_height())
                    m.remote_canvas.yview_moveto(1);pump()
                    self.assertGreater(m.remote_canvas.yview()[0],0)
                    m.tabs.select(m.access_panel.frame);pump(.6)
                    self.assertFalse(m.access_panel.supported);connection.assert_not_called()
                    self.assertIn('填写服务器',m.access_panel.info.get())
                    self.assertIn('disabled',m.access_panel.pairing_button.state());self.assertIn('disabled',m.access_panel.policy_button.state())
                    m.host.set('192.0.2.10');m.fp.set('SHA256:'+'A'*43);pump(.6)
                    self.assertTrue(m.access_panel.supported)
                    old=m.path.get();m.host.set('192.0.2.20');pump(.6)
                    self.assertNotEqual(old,m.path.get());self.assertEqual(m.access_panel.root,Path(m.path.get()).resolve())
                    m.fp.set('SHA256:'+'A'*43)
                    def descendants(widget):
                        for child in widget.winfo_children():yield child;yield from descendants(child)
                    pairing=next(x for x in descendants(m.access_panel.frame) if x.winfo_class()=='TButton' and x.cget('text')=='打开配对页面')
                    with patch.object(H.messagebox,'askyesno',return_value=False),patch.object(H.webbrowser,'open') as opened:
                        pairing.invoke();opened.assert_not_called()
                    with patch.object(H.messagebox,'askyesno',return_value=True),patch.object(H.webbrowser,'open') as opened:
                        pairing.invoke();opened.assert_called_once_with('https://192.0.2.20:8766/access.html')
                    m.tabs.select(m.service_tab);m.remote_canvas.yview_moveto(0);pump()
                    self.assertGreaterEqual(m.remote_canvas.winfo_width(),900)
                finally:w.destroy()

if __name__=='__main__':unittest.main()
