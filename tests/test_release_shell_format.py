"""Reject the actual Windows-CRLF release failure before build/sign/publication."""
import shutil,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class ReleaseShellFormat(unittest.TestCase):
    def test_release_scripts_have_unix_line_endings(self):
        scripts=sorted((ROOT/'tools').glob('*.sh'));self.assertTrue(scripts)
        for path in scripts:
            with self.subTest(path=path.name):self.assertNotIn(b'\r',path.read_bytes(),'Shell scripts must be committed with LF')
        self.assertIn('*.sh text eol=lf',(ROOT/'.gitattributes').read_text())
    def test_real_publisher_strict_mode_starts(self):
        # Execute only the real shebang/strict-mode prefix; never invoke GitHub or publish from a test.
        prefix=b''.join((ROOT/'tools/publish_esp32.sh').read_bytes().splitlines(keepends=True)[:2])
        result=subprocess.run([shutil.which('bash') or 'bash','-c',prefix.decode()],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
if __name__=='__main__':unittest.main()
