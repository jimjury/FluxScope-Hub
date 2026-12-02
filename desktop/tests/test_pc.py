import sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pc
import releases as R
class Tests(unittest.TestCase):
 def test_url(self):
  self.assertEqual(pc.normalize('example.test'), 'https://example.test')
  self.assertEqual(pc.normalize('https://example.test/pc.html'),'https://example.test')
  self.assertEqual(pc.normalize('http://127.0.0.1:8766'),'http://127.0.0.1:8766')
  for u in ('http://example.test','javascript:alert(1)','https://a:b@example.test','https://example.test/?token=secret','https://example.test/#secret','https://example.test/other','https://example.test:99999'):
   with self.assertRaises(ValueError):pc.normalize(u)
 def test_separate_manifest(self):
  m={'schema':1,'tag':'hub-123-1','commit':'a'*40,'files':{R.PC_NAME:{'size':10,'sha256':'b'*64}}}
  with patch.object(R,'get_json',return_value=m) as get:
   self.assertEqual(R.latest_pc_release(),m);get.assert_called_once_with(R.PC_MANIFEST)
   with self.assertRaises(ValueError):R.latest_release()

 def test_probe(self):
  import io,json
  good={'service':'FluxScope resource gateway','status':'ok','pc_workspace':True}
  with patch.object(pc.urllib.request,'build_opener') as op:
   op.return_value.open.return_value=io.BytesIO(json.dumps(good).encode())
   self.assertEqual(pc.probe('https://example.test'),good)
   self.assertEqual(op.return_value.open.call_args.args[0].full_url,'https://example.test/health')
