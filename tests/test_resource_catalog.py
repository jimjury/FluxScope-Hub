import importlib.util
import json
from pathlib import Path
import subprocess
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('resource_catalog',ROOT/'tools/resource_catalog.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
encode=lambda value:json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()

class CatalogContract(unittest.TestCase):
    def test_summary_does_not_expose_files_or_experimental_arrays(self):
        catalog={'models':[{'id':'m','original_id':'m','name':'CNN','task_profile':{'id':'soh','label':'SOH'}}],
                 'weights':[{'id':'w','model_id':'m','files':{'path':'private/checkpoint.pt'},'groups':[{'points':[1]*1000}]}],
                 'datasets':[{'id':'d','task_profile':{'id':'future'},'features':[1]*1000,'files':{'path':'private/data.csv'}}]}
        rows=module.summaries(catalog)
        self.assertEqual(rows[-1]['task_profile'],'soh')
        self.assertEqual(rows[-1]['model_name'],'CNN')
        self.assertEqual(rows[0]['task_profile'],'future')
        self.assertFalse(any(k in row for row in rows for k in ('files','features','groups')))
        self.assertNotIn('private/',encode(rows).decode())

    def test_ten_thousand_long_names_remain_bounded_and_complete(self):
        rows=[{'id':str(i),'name':'长实验名'*35+str(i),'category':'weights'} for i in range(10000)]
        parts=module.chunks(rows,encode)
        self.assertEqual([x for part in parts for x in part],rows)
        self.assertTrue(all(len(part)<=200 and len(encode(part))<=48*1024 for part in parts))
        self.assertEqual(module.chunks([],encode),[[]])

    def test_profile_semantics_match_browser_and_python(self):
        values=[{'id':'legacy','kind':'dataset'}, {'task_profile':'soh'}, {'task_profile':{'id':'soh'}}, {'task_profile':{'id':'rul'}}, {'task_profile':{'id':'?'}}, {'metadata':{'task_profile':'soh'},'kind':'model'}, {'id':'legacy-model','features':['V']}, {'task_profile':{}}, {'task_profile':42}, {'task_profile':[]}, {'task_profile':{'id':None}}, {'task_profile':None,'metadata':{'task_profile':'soh'}}, {'task_profile':'soh','metadata':None}]
        source=(ROOT/'runtime/browser/resource-catalog.js').read_text(encoding='utf-8')
        program='global.window=global;'+source+';process.stdout.write(JSON.stringify('+json.dumps(values)+'.map(x=>FluxCatalog.profile(x))));'
        result=subprocess.run(['node','-e',program],check=True,capture_output=True,text=True)
        expected=['soc','soh','soh','rul','unclassified','soh','soc','unclassified','unclassified','unclassified','unclassified','soc','soh']
        self.assertEqual([module.profile(x) for x in values],expected)
        self.assertEqual(json.loads(result.stdout),expected)

if __name__=='__main__':unittest.main()
