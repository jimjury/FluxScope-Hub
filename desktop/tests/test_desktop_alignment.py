import unittest,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import native_layout as L

class WindowGeometry(unittest.TestCase):
    def test_initial_client_keeps_outer_margin_inside_taskbar_work_area(self):
        for area in ((0,0,1366,728),(0,40,1920,1080),(0,0,1024,720)):
            width,height,x,y=L.window_box(area,1120,860)
            self.assertGreaterEqual(x,area[0]);self.assertGreaterEqual(y,area[1]);self.assertLessEqual(x+width+16,area[2]);self.assertLessEqual(y+height+48,area[3])

class Alignment(unittest.TestCase):
    def test_shared_card_tracks_service_actions_footer_and_fonts(self):
        import manager as M
        import native_controls as N
        from tkinter import font as tkfont
        with tempfile.TemporaryDirectory() as d,patch.object(M.C,'ROOT',Path(d)),patch.object(M.S,'collect',return_value={'checked':1,'components':[]}):
            try:w=M.tk.Tk()
            except M.tk.TclError:self.skipTest('Native display unavailable')
            try:
                m=M.Manager(w);m.next_check=float('inf');w.maxsize(3000,2000);w.geometry('1120x860');m.tabs.select(m.maintenance_tab);w.update()
                cards=m.maintenance_cards
                for first,second in (('cache','model'),('software','mirror')):self.assertLessEqual(abs(cards[first].winfo_rooty()-cards[second].winfo_rooty()),2)
                self.assertLessEqual(abs(cards['cache'].winfo_height()-cards['model'].winfo_height()),2)
                self.assertLessEqual(abs(cards['software'].winfo_rooty()+cards['software'].winfo_height()-cards['security'].winfo_rooty()-cards['security'].winfo_height()),2)
                m.tabs.select(m.service_tab);w.update();m.service_canvas.yview_moveto(0);w.update()
                self.assertTrue(m.token_panel.winfo_ismapped());self.assertLessEqual(m.token_panel.winfo_rooty()+m.token_panel.winfo_height(),m.service_canvas.winfo_rooty()+m.service_canvas.winfo_height())
                buttons={b.cget('text'):b for b in m.buttons};a=buttons['检查本地 / 公网'];b=buttons['复制公网地址'];self.assertEqual(a.master,b.master);self.assertEqual(a.winfo_rooty(),b.winfo_rooty())
                w.geometry('1120x798');m.snapshot={'components':[{'component':'resource','state':'CURRENT'},{'component':'inference','state':'CURRENT'},{'component':'funnel','state':'ENABLED'}]};m.action_known=True;m.service_summary.set('资源服务：运行正常 · 推理服务：运行正常');m.update_controls()
                m.funnel_text.set('公网连通且身份一致\n上次公网核验 2026-12-27 18:00:00 · 公网连通且身份一致');w.update()
                self.assertLessEqual(b.winfo_rooty()+b.winfo_height(),m.service_canvas.winfo_rooty()+m.service_canvas.winfo_height())
                for child in m.task_panel.row.winfo_children():
                    if child.winfo_viewable():self.assertLessEqual(child.winfo_rooty()+child.winfo_height()+24,w.winfo_rooty()+w.winfo_height())
                self.assertEqual(tkfont.nametofont('TkTextFont',root=w).actual('size'),N.BODY_FONT[1]);self.assertEqual(tkfont.nametofont('TkDefaultFont',root=w).cget('family'),N.BODY_FONT[0]);self.assertEqual(tkfont.nametofont('TkTextFont',root=w).actual('family'),tkfont.nametofont('TkDefaultFont',root=w).actual('family'))
                def labels(parent):
                    result=[]
                    for child in parent.winfo_children():
                        if child.winfo_class()=='TLabel':result.append(child.cget('text'))
                        result.extend(labels(child))
                    return result
                self.assertEqual(labels(w).count('Funnel 公网'),1)
            finally:
                for timer in w.tk.call('after','info'):w.tk.call('after','cancel',timer)
                w.destroy()
