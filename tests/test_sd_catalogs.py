import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('sd_catalogs',Path(__file__).resolve().parents[1]/'tools/sd_catalogs.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class IndexedCatalogs(unittest.TestCase):
    def test_all_groups_and_pages_reachable(self):
        items=[]
        for i in range(706):
            items.append({'id':f'm{i}','kind':'model','name':'GRU 权重',
                          'path':f'models/m{i}.flux.json','bytes':10,'sha256':'a'*64,
                          'metadata':{'collection':'Panasonic' if i<34 else 'LG','model_name':'GRU · 自定义输入'}})
        for i in range(116):
            items.append({'id':f'd{i}','kind':'dataset','name':'测试数据','input_kind':'normalized',
                          'path':f'datasets/d{i}.csv','bytes':10,'sha256':'b'*64,
                          'metadata':{'dataset_name':'LG' if i%2 else 'Panasonic'}})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);index=module.write_catalogs(root,items)
            self.assertGreater(len(index),3)
            reached=set()
            for page in index:
                raw=(root/page['path']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(),page['sha256'])
                self.assertLessEqual(len(raw),65536)
                resources=json.loads(raw)['resources'];self.assertLessEqual(len(resources),128)
                reached.update(r['id'] for r in resources)
            self.assertEqual(reached,{r['id'] for r in items})
            manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
            self.assertEqual({p['group'] for p in manifest['catalogs'] if p['kind']=='model'},{'Panasonic','LG'})
            with self.assertRaises(ValueError):module.write_catalogs(root,items)

    def test_duplicate_ids_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):module.write_catalogs(tmp,[{'id':'x'},{'id':'x'}])

    def test_task_pages_do_not_mix_experiments(self):
        rows=[{'id':task+str(i),'kind':kind,'name':'resource','input_kind':'normalized','path':f'datasets/{task}{i}.csv' if kind=='dataset' else f'models/{task}{i}.flux.json','bytes':1,'sha256':'a'*64,'metadata':{'task_profile':task,'collection':'same group'}} for task in ('soc','soh','rul') for i,kind in enumerate(('dataset','model'))]
        with tempfile.TemporaryDirectory() as tmp:
            pages=module.write_catalogs(tmp,rows)
            self.assertEqual(len(pages),6)
            for p in pages:
                contents=json.loads((Path(tmp)/p['path']).read_bytes())['resources']
                self.assertEqual({r['metadata']['task_profile'] for r in contents},{p['task_profile']})

if __name__=='__main__':unittest.main()
