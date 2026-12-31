"""Exercise the actual version-reading shell lines with Windows/Unix version files."""
import subprocess,tempfile,unittest,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class ReleaseVersionText(unittest.TestCase):
 def test_actual_sign_and_publish_scripts_normalize_text(self):
  for relative in ('.github/workflows/esp32-release.yml','tools/publish_esp32.sh'):
   script=(ROOT/relative).read_text()
   line=next(x.strip() for x in script.splitlines() if x.strip().startswith('v=$('))
   for data in (b'1.2.10\n',b'1.2.10\r\n',b'\xef\xbb\xbf1.2.10\r\n',b' 1.2.10 \r\n\r\n'):
    with self.subTest(script=relative,data=data),tempfile.TemporaryDirectory() as tmp:
     root=Path(tmp);(root/'firmware').mkdir();(root/'firmware/VERSION').write_bytes(data)
     result=subprocess.run(['bash','-eu','-c',line+'\nprintf %s "$v"'],cwd=root,text=True,capture_output=True,check=True)
     self.assertEqual(result.stdout,'1.2.10')
 def test_policy_still_rejects_skipped_or_invalid_versions(self):
  import sys
  sys.path.insert(0,str(ROOT/'tools'))
  from version_policy import validate
  validate('esp32','1.2.9','1.2.10')
  for value in ('1.2.11','1.2.10\r','1.2.10;echo bad'):
   with self.subTest(value=value),self.assertRaises(ValueError):validate('esp32','1.2.9',value)
if __name__=='__main__':unittest.main()
