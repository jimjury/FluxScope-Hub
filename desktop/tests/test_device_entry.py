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
