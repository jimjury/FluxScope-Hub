import unittest,tempfile,hashlib,sys,urllib.error,io
from unittest.mock import patch,Mock
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import releases as R
class ReleaseTests(unittest.TestCase):
    def test_partial_200_is_a_transfer_failure(self):
        with patch.object(R.subprocess,'run',return_value=Mock(returncode=28,stdout='200')):
            with self.assertRaisesRegex(RuntimeError,'UPDATE_NETWORK'):R.request(R.LATEST_MANIFEST)
    def test_binary_download_has_a_longer_bounded_timeout_and_hash_check(self):
        raw=b'executable fixture';tag='hub-123-1'
        manifest={'schema':1,'tag':tag,'commit':'a'*40,'files':{n:{'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()} for n in R.NAMES}}
        def fetch(url,path,timeout):path.write_bytes(raw)
        with tempfile.TemporaryDirectory() as d,patch.object(R.NET,'fetch_file',side_effect=fetch) as request:
            p=R.download(manifest,'FluxScope-Manager.exe',d);self.assertEqual(p.read_bytes(),raw)
            self.assertGreaterEqual(request.call_args.kwargs['timeout'],180);self.assertLessEqual(request.call_args.kwargs['timeout'],600)
    def test_manifest(self):
        tag='hub-123-1';m={'schema':1,'tag':tag,'commit':'a'*40,'files':{n:{'size':3,'sha256':'b'*64} for n in R.NAMES}}
        self.assertEqual(R.validate_manifest(m,tag),m)
        m['files'].pop(R.NAMES[0])
        with self.assertRaises(ValueError):R.validate_manifest(m,tag)
    def test_404_diagnostic(self):
        url=R.LATEST_MANIFEST
        with patch.object(R.subprocess,'run',return_value=Mock(returncode=22,stdout='404')), patch.object(R.urllib.request,'urlopen',side_effect=urllib.error.HTTPError(url,404,'Not Found',{},None)):
            with self.assertRaisesRegex(RuntimeError,'UPDATE_HTTP_404'):R.latest_release()
    def test_latest_needs_no_api(self):
        tag='hub-123-1'
        manifest={'schema':1,'tag':tag,'commit':'a'*40,'files':{n:{'size':3,'sha256':'b'*64} for n in R.NAMES}}
        with patch.object(R,'get_json',return_value=manifest) as get:
            self.assertEqual(R.latest_release(),manifest)
            get.assert_called_once_with('https://github.com/'+R.REPO+'/releases/latest/download/manifest.json')
        for bad in ('../../evil','hub-123-1/extra','',None):
            with patch.object(R,'get_json',return_value={**manifest,'tag':bad}):
                with self.assertRaises(ValueError):R.latest_release()
    def test_rate_limit_diagnostic(self):
        url=R.LATEST_MANIFEST
        with patch.object(R.subprocess,'run',return_value=Mock(returncode=22,stdout='403')), patch.object(R.urllib.request,'urlopen',side_effect=urllib.error.HTTPError(url,403,'Forbidden',{},None)):
            with self.assertRaisesRegex(RuntimeError,'UPDATE_HTTP_403'):R.latest_release()
    def test_neutral_update_message(self):
        raw='GitHub HTTP 403；https://github.com/jimjury/FluxScope-Hub/releases/latest/download/manifest.json'
        shown=R.display_message(raw)
        self.assertNotIn('github',shown.lower());self.assertIn('HTTP 403',shown)
        self.assertEqual(R.display_message('UPDATE_HASH: 校验失败'),'UPDATE_HASH: 校验失败')
    def test_skip_intermediate_releases(self):
        raw=b'latest full executable';tag='hub-999-1'
        latest={'schema':1,'tag':tag,'commit':'f'*40,'files':{n:{'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()} for n in R.NAMES}}
        with patch.object(R,'COMMIT','a'*40),patch.object(R,'get_json',return_value=latest) as get:
            selected=R.latest_release()
            get.assert_called_once_with(R.LATEST_MANIFEST)
            self.assertNotEqual(selected['commit'],R.COMMIT)
            with tempfile.TemporaryDirectory() as d:
                root=Path(d);old=root/'old.exe';old.write_bytes(b'old version')
                def fetch(url,path,timeout):
                    self.assertIn('/releases/download/'+tag+'/',url);path.write_bytes(raw)
                with patch.object(R.NET,'fetch_file',side_effect=fetch),patch.object(R,'request',return_value=io.BytesIO(raw)):
                    staged=R.download(selected,'FluxScope-Manager.exe',root/'staged')
                backup=R.install_candidate(staged,old,latest['files']['FluxScope-Manager.exe']['sha256'])
                self.assertEqual(old.read_bytes(),raw);self.assertEqual(backup.read_bytes(),b'old version')
    def test_semver_manifest_migration(self):
        files={n:{'size':3,'sha256':'b'*64} for n in R.NAMES}
        for tag in ('hub-123-1','v1.2.0'):
            m={'schema':1,'tag':tag,'version':'1.2.0','commit':'a'*40,'files':files}
            self.assertEqual(R.validate_manifest(m,tag),m);self.assertEqual(R.version_label(m),'V1.2.0')
        with self.assertRaises(ValueError):R.validate_manifest(dict(m,version='1.02.0'),tag)
        with self.assertRaises(ValueError):R.validate_manifest(dict(m,version='1.2.1'),tag)
    def test_install(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);old=root/'current.exe';new=root/'candidate.exe';old.write_bytes(b'old');new.write_bytes(b'new')
            with self.assertRaises(ValueError):R.install_candidate(new,old,'0'*64)
            self.assertEqual(old.read_bytes(),b'old')
            b=R.install_candidate(new,old,hashlib.sha256(b'new').hexdigest())
            self.assertEqual(old.read_bytes(),b'new');self.assertEqual(b.read_bytes(),b'old')
if __name__=='__main__':unittest.main()
