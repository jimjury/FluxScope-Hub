import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
import common as C
import import_local_archive as I


class Protection(unittest.TestCase):
    def test_small_import_backups_and_conflicts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();runtime=root/'runtime';(runtime/'config').mkdir(parents=True)
            original={'models':[],'weights':[],'datasets':[]}
            (runtime/'config/catalog.json').write_text(json.dumps(original),encoding='utf-8')
            archive=root/'fixture.zip';cat=dict(original,datasets=[{'id':'fixture','path':'library/data.csv'}])
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('source/config/catalog.json',json.dumps(cat));z.writestr('source/library/data.csv','x\n1\n')
            before=hashlib.sha256(archive.read_bytes()).hexdigest()
            with patch.object(I,'ROOT',runtime):I.main(archive)
            self.assertTrue(list((runtime/'Archive').glob('import_*/catalog.json')))
            self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),before)
            (runtime/'library/data.csv').write_text('changed',encoding='utf-8')
            with patch.object(I,'ROOT',runtime),self.assertRaises(ValueError):I.main(archive)
            self.assertEqual((runtime/'library/data.csv').read_text(),'changed')

    def test_update_rollback_and_unsafe_zip(self):
        with tempfile.TemporaryDirectory() as d,patch.object(C,'port_open',return_value=False):
            root=Path(d).resolve();(root/'tools').mkdir();(root/'tools/start_vm.py').write_text('old=1\n')
            z=root/'source.zip'
            with zipfile.ZipFile(z,'w') as archive:
                for p in ('tools/start_vm.py','tools/share_vm.py','runtime/app/hub.py'):archive.writestr('repo/'+p,'new=1\n')
            real=C.atom
            def fail_once(path,data):
                if Path(path)==root/'tools/share_vm.py':raise OSError('fixture write failure')
                return real(path,data)
            with patch.object(C,'atom',side_effect=fail_once),self.assertRaises(OSError):C.apply_zip(root,z,'a'*40)
            self.assertEqual((root/'tools/start_vm.py').read_text(),'old=1\n')
            self.assertFalse((root/'private/installed-commit.txt').exists())
            with zipfile.ZipFile(z,'w') as archive:archive.writestr('repo/../private/key','bad')
            with self.assertRaises(ValueError):C.apply_zip(root,z,'b'*40)


if __name__=='__main__':unittest.main()
