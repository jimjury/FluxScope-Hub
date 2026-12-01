import unittest,tempfile,hashlib,sys,urllib.error
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import releases as R
class ReleaseTests(unittest.TestCase):
    def test_manifest(self):
        tag='hub-123-1';m={'schema':1,'tag':tag,'commit':'a'*40,'files':{n:{'size':3,'sha256':'b'*64} for n in R.NAMES}}
        self.assertEqual(R.validate_manifest(m,tag),m)
        m['files'].pop(R.NAMES[0])
        with self.assertRaises(ValueError):R.validate_manifest(m,tag)
    def test_404_diagnostic(self):
        url='https://api.github.com/repos/'+R.REPO+'/releases/latest'
        with patch.object(R.urllib.request,'urlopen',side_effect=urllib.error.HTTPError(url,404,'Not Found',{},None)):
            with self.assertRaisesRegex(RuntimeError,'UPDATE_HTTP_404'):R.latest_release()
    def test_install(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);old=root/'current.exe';new=root/'candidate.exe';old.write_bytes(b'old');new.write_bytes(b'new')
            with self.assertRaises(ValueError):R.install_candidate(new,old,'0'*64)
            self.assertEqual(old.read_bytes(),b'old')
            b=R.install_candidate(new,old,hashlib.sha256(b'new').hexdigest())
            self.assertEqual(old.read_bytes(),b'new');self.assertEqual(b.read_bytes(),b'old')
if __name__=='__main__':unittest.main()
