from pathlib import Path
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
import zipfile
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from sd_catalogs import write_catalogs
from upgrade_sd_index import package

class UpgradeSDIndex(unittest.TestCase):
    def test_only_verified_index_is_written_and_source_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'card';root.mkdir();(root/'models').mkdir();file=root/'models/m.flux.json';file.write_bytes(b'original')
            row={'id':'m','kind':'model','name':'original','path':'models/m.flux.json','bytes':8,'sha256':hashlib.sha256(b'original').hexdigest(),'metadata':{'task_profile':'soh'}}
            write_catalogs(root,[row]);before={p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()}
            output=Path(tmp)/'patch.zip';result=package(root,output)
            self.assertEqual(result['resources'],1)
            self.assertEqual(before,{p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()})
            with zipfile.ZipFile(output) as z:
                self.assertFalse(any('/models/' in n or '/datasets/' in n or '/results/' in n for n in z.namelist()))
                index=json.loads(z.read('fluxscope/manifest.json'))
                self.assertEqual(index['catalogs'][0]['task_profile'],'soh')
            file.write_bytes(b'modified')
            with self.assertRaises(ValueError):package(root,Path(tmp)/'changed.zip')
            self.assertFalse((Path(tmp)/'changed.zip').exists())

if __name__=='__main__':unittest.main()
