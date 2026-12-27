"""Real Windows geometry and keyboard/menu routes, including larger native fonts."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import manager as M


@unittest.skipUnless(os.name=='nt','Native Windows controls')
class NativeLayout(unittest.TestCase):
    def test_compact_window_larger_fonts_and_status_scroll(self):
        for scale in (1.333333,2.0):
            with self.subTest(scale=scale),patch.object(M.Manager,'restart') as restart:
                w=M.tk.Tk();w.tk.call('tk','scaling',scale)
                try:
                    manager=M.Manager(w);manager.next_check=float('inf');w.geometry('850x680');manager.tabs.select(manager.service_tab);w.update()
                    for index in range(9):manager.system_table.insert('','end',values=('component','1.2.7','1.2.6','RESTART_REQUIRED'))
                    manager.system_table.yview_moveto(1);w.update()
                    self.assertTrue(manager.system_table.bbox(manager.system_table.get_children()[-1]))
                    for button in manager.buttons:
                        if button.winfo_viewable():
                            self.assertGreaterEqual(button.winfo_width(),button.winfo_reqwidth(),button.cget('text'))
                            self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),w.winfo_rootx()+w.winfo_width(),button.cget('text'))
                    self.assertFalse(any(c.winfo_class()=='TMenubutton' for c in manager.buttons))
                    manager.action_known=True;manager.snapshot={'components':[{'component':k,'state':'CURRENT' if k!='funnel' else 'DISABLED'} for k in ('resource','inference','funnel')]};manager.update_controls()
                    next(b for b in manager.buttons if getattr(b,'_action_key','')=='restart').invoke();restart.assert_called_once()
                    for tab,canvas in ((manager.maintenance_tab,manager.maintenance_canvas),(manager.tabs.tabs()[0],manager.setup_canvas)):
                        manager.tabs.select(tab);w.update();canvas.yview_moveto(1);w.update()
                        self.assertTrue(canvas.winfo_ismapped());self.assertGreater(canvas.winfo_height(),100)
                        for button in manager.buttons:
                            ancestor=button.master
                            while ancestor is not None and ancestor!=canvas:ancestor=getattr(ancestor,'master',None)
                            if ancestor==canvas and button.winfo_viewable():
                                self.assertGreaterEqual(button.winfo_width(),button.winfo_reqwidth(),button.cget('text'))
                                self.assertLessEqual(button.winfo_rootx()+button.winfo_width(),w.winfo_rootx()+w.winfo_width(),button.cget('text'))
                    manager.tabs.select(manager.diagnostic_tab);w.update()
                    export=next(b for b in manager.buttons if getattr(b,'_action_key','')=='export')
                    self.assertTrue(export.winfo_ismapped());self.assertGreater(export.winfo_height(),10)
                    self.assertLessEqual(export.winfo_rooty()+export.winfo_height(),w.winfo_rooty()+w.winfo_height())
                finally:
                    for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
                    w.destroy()
