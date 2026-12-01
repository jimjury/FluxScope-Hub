import unittest,tempfile,zipfile,sys,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import common as C
class Test(unittest.TestCase):
    def test_update_protection(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'private').mkdir();(root/'private/read-token.txt').write_text('old');(root/'runtime/config').mkdir(parents=True);(root/'runtime/config/catalog.json').write_text('local')
            z=root/'source.zip'
            with zipfile.ZipFile(z,'w') as f:
                for p in ('tools/start_vm.py','tools/share_vm.py','runtime/app/hub.py'):f.writestr('repo/'+p,'x=1\n')
                f.writestr('repo/runtime/config/catalog.json','overwrite')
                f.writestr('repo/private/read-token.txt','overwrite')
                f.writestr('repo/runtime/library/data.csv','overwrite')
            with patch.object(C,'port_open',return_value=False):
                b,n=C.apply_zip(root,z,'a'*40);self.assertEqual(n,3)
                self.assertEqual((root/'private/read-token.txt').read_text(),'old')
                self.assertEqual((root/'runtime/config/catalog.json').read_text(),'local')
                self.assertFalse((root/'runtime/library/data.csv').exists())
                self.assertTrue((b/'manifest.json').is_file())
    def test_rotation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(C,'port_open',return_value=False):
                a=C.rotate(root);b=C.rotate(root)
                self.assertNotEqual(a,b);self.assertEqual(C.token(root),b)
            with patch.object(C,'port_open',return_value=True):
                with self.assertRaises(RuntimeError):C.rotate(root)
    def test_service_identity(self):
        with tempfile.TemporaryDirectory() as d:
            r=Path(d)
            self.assertTrue(C.owned_service(r,['python.exe','-B','tools/start_vm.py'],r))
            self.assertTrue(C.owned_service(r,['python.exe','main.py'],r/'runtime'))
            self.assertFalse(C.owned_service(r,['python.exe','main.py'],r/'other'))
            self.assertFalse(C.owned_service(r,['other.exe','tools/start_vm.py'],r))
    def test_path_policy(self):
        for p in ('runtime/config/catalog.json','private/read-token.txt','runtime/library/a.csv','runtime/runs/a','tools/../private/key','cloud/.env','desktop/a.exe'):
            self.assertFalse(C.allowed_source(p),p)
        self.assertTrue(C.allowed_source('tools/share_vm.py'))
if __name__=='__main__':unittest.main()
