import io,json,hashlib,tempfile,unittest,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import releases as R

def manifest(c,v='1.2.3'):
    return {'schema':1,'component':c,'tag':'hub-'+R.PREFIX[c]+'-'+v,'version':v,'commit':'a'*40,'files':{n:{'size':3,'sha256':hashlib.sha256(b'new').hexdigest()} for n in R.COMPONENT_FILES[c]}}

class Components(unittest.TestCase):
    def test_discovery_and_identity(self):
        for c in R.COMPONENT_FILES:
            m=manifest(c)
            with patch.object(R,'request',return_value=io.BytesIO(m['tag'].encode())) as req,patch.object(R,'get_json',return_value=m) as get:
                self.assertEqual(R.component_release(c),m)
                self.assertIn('esp32-ota-stable' if c=='esp32' else c+'-stable',req.call_args.args[0])
                self.assertIn(m['tag'],get.call_args.args[0])
            with patch.object(R,'request',return_value=io.BytesIO(m['tag'].encode())),patch.object(R,'get_json',return_value=manifest('pc' if c!='pc' else 'esp32')):
                with self.assertRaises(ValueError):R.component_release(c)
    def test_versions_not_commit(self):
        self.assertFalse(R.update_available(manifest('pc'),'1.2.3'))
        self.assertFalse(R.update_available(manifest('pc'),'1.2.4'))
        self.assertTrue(R.update_available(manifest('pc','1.2.10'),'1.2.9'))
    def test_reject_wrong_asset_and_index(self):
        m=manifest('flasher');m['files']=manifest('manager')['files']
        with self.assertRaises(ValueError):R.validate_manifest(m,m['tag'])
        with patch.object(R,'request',return_value=io.BytesIO(b'../../bad')):
            with self.assertRaises(ValueError):R.component_release('esp32')
    def test_independent_failure_no_firmware_fallback(self):
        with patch.object(R,'request',side_effect=RuntimeError('UPDATE_HTTP_404')),patch.object(R,'latest_release') as old:
            with self.assertRaises(RuntimeError):R.component_release('esp32')
            old.assert_not_called()
            R.component_release('manager');old.assert_called_once()
    def test_temporary_backup_does_not_overwrite_previous(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);target=root/'old.exe';stage=root/'new.exe';previous=root/'old.exe.previous';rollback=root/'rollback'
            target.write_bytes(b'old');stage.write_bytes(b'new');previous.write_bytes(b'earlier')
            R.install_candidate(stage,target,hashlib.sha256(b'new').hexdigest(),backup_path=rollback)
            self.assertEqual(target.read_bytes(),b'new')
            self.assertEqual(rollback.read_bytes(),b'old')
            self.assertEqual(previous.read_bytes(),b'earlier')
    def test_dated(self):
        self.assertRegex(R.dated('检测更新'),r'^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}  检测更新$')
