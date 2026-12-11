import io,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import manager as M
import releases as R

class SourceChannel(unittest.TestCase):
 def test_static_source_index_and_invalid_values(self):
  with patch.object(R,'request',return_value=io.BytesIO(b'b'*40+b'\n')) as request:
   self.assertEqual(R.source_release(),'b'*40)
   url=request.call_args.args[0];self.assertIn('/source-stable/release.txt?',url);self.assertNotIn('api.github.com',url)
  for raw in (b'a'*39,b'../../main',b'x'*200,b'\xff',b'old-release'):
   with patch.object(R,'request',return_value=io.BytesIO(raw)),self.assertRaises(ValueError):R.source_release()
 def make_manager(self,root):
  m=M.Manager.__new__(M.Manager);m.note=Mock();m.action=lambda name,fn,*args:fn(root,'unused');return m
 def test_source_does_not_use_manager_or_legacy_commit(self):
  with tempfile.TemporaryDirectory() as d:
   m=self.make_manager(Path(d))
   with patch.object(R,'component_release',return_value={'commit':'a'*40,'version':'1.2.4'}),patch.object(R,'source_release',return_value='b'*40),patch.object(R,'latest_release') as old:
    m.check_update();self.assertEqual(m.latest_sha,'b'*40);old.assert_not_called()
 def test_failure_does_not_fake_source_success_or_block_software_result(self):
  with tempfile.TemporaryDirectory() as d:
   m=self.make_manager(Path(d))
   with patch.object(R,'component_release',return_value={'commit':'a'*40,'version':'1.2.4'}),patch.object(R,'source_release',side_effect=RuntimeError('source unavailable')),self.assertRaisesRegex(RuntimeError,'源码'):
    m.check_update()
   self.assertEqual(m.latest_sha,'');self.assertEqual(m.release['commit'],'a'*40)
   with patch.object(R,'component_release',side_effect=RuntimeError('software unavailable')),patch.object(R,'source_release',return_value='b'*40),self.assertRaisesRegex(RuntimeError,'软件'):
    m.check_update()
   self.assertEqual(m.latest_sha,'b'*40);self.assertIsNone(m.release)

if __name__=='__main__':unittest.main()
