import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import device_entry as D
class Test(unittest.TestCase):
    def test_presence(self):
        p=D.Presence();self.assertIsNone(p.feed(False));self.assertEqual(p.feed(True),'connected');self.assertIsNone(p.feed(True))
        for _ in range(8):self.assertIsNone(p.feed(None))
        self.assertTrue(p.online)
        self.assertIsNone(p.feed(False));self.assertIsNone(p.feed(False));self.assertIsNone(p.feed(True))
        self.assertIsNone(p.feed(False));self.assertIsNone(p.feed(False));self.assertEqual(p.feed(False),'disconnected');self.assertEqual(p.feed(True),'connected')
    def test_status(self):
        self.assertTrue(D.status_ok({'protocol':'hub-3','wifi':True,'cloud':False}))
        for data in ({},{'protocol':'other','wifi':True,'cloud':False},None,{'protocol':'hub-3','wifi':'true','cloud':False}):self.assertFalse(D.status_ok(data))
    def test_shortcut(self):
        with tempfile.TemporaryDirectory() as d:
            p=D.shortcut(Path(d)/'device.url');self.assertIn('URL=http://192.168.10.1/',p.read_text())
            with self.assertRaises(ValueError):D.shortcut(Path(d)/'device.exe')

    def test_alternate_usb_address_probe(self):
        from unittest.mock import patch,MagicMock
        from types import SimpleNamespace as N
        import psutil,json
        addresses={'wifi':[N(family=2,address='192.168.10.88')],
                   'usb':[N(family=2,address='192.168.11.2')]}
        opener=MagicMock()
        response=MagicMock()
        response.status=200
        response.read.return_value=json.dumps({'protocol':'hub-4','wifi':False,'cloud':False,'usb_ip':'192.168.11.1'}).encode()
        context=MagicMock();context.__enter__.return_value=response
        opener.open.side_effect=[OSError('default unavailable'),context]
        with patch.object(psutil,'net_if_stats',return_value={n:N(isup=True) for n in addresses}),patch.object(psutil,'net_if_addrs',return_value=addresses),patch.object(D.urllib.request,'build_opener',return_value=opener):
            self.assertEqual(D.probe(),'http://192.168.11.1/')
            self.assertEqual([x.args[0] for x in opener.open.call_args_list],['http://192.168.10.1/api/device/status','http://192.168.11.1/api/device/status'])
