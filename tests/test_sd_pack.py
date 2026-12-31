import importlib.util,json,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('sd_pack',ROOT/'tools/prepare_sd_card.py')
pack=importlib.util.module_from_spec(spec);spec.loader.exec_module(pack)
class Pack(unittest.TestCase):
 def test_real_example_and_dedup(self):
  with tempfile.TemporaryDirectory() as tmp:
   output=Path(tmp)/'ready'
   items=pack.prepare(output,[ROOT/'runtime/site/demo/processed.csv']*2,[ROOT/'runtime/site/demo/model.flux.json']*2)
   self.assertEqual(len(items),2)
   manifest=json.loads((output/'fluxscope/manifest.json').read_text())
   for item in manifest['resources']:
    path=output/'fluxscope'/item['path']
    self.assertEqual(pack.digest(path),item['sha256'])
    self.assertLessEqual(len(item['id']),64)
   with self.assertRaises(ValueError):pack.prepare(output,[],[])
 def test_invalid_inputs_leave_no_output(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);bad=root/'bad.csv';bad.write_text('a,a\n1,2\n')
   with self.assertRaises(ValueError):pack.prepare(root/'ready',[bad],[])
   self.assertFalse((root/'ready').exists())
   bad.write_text('a,b\n1\n')
   with self.assertRaises(ValueError):pack.prepare(root/'ready',[bad],[])
 def test_row_limit_and_wrong_model(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);data=root/'many.csv';data.write_text('a\n'+'1\n'*100001)
   with self.assertRaises(ValueError):pack.check_data(data)
   model=root/'model.flux.json';model.write_text('{"format":"pt"}')
   with self.assertRaises(ValueError):pack.prepare(root/'ready',[],[model])
 def test_source_files_unchanged_and_raw_role(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);data=root/'input.csv';data.write_text('a,b\n1,2\n')
   before=data.read_bytes();items=pack.prepare(root/'ready',[data],[],kind='raw')
   self.assertEqual(data.read_bytes(),before);self.assertEqual(items[0]['input_kind'],'raw')
if __name__=='__main__':unittest.main()
