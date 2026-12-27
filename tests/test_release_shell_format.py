"""Reject the actual Windows-CRLF release failure before build/sign/publication."""
import shutil,subprocess,unittest,tempfile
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
    def test_desktop_publisher_reads_lf_crlf_and_no_final_newline(self):
        # Execute the real publisher's version-reading expression, never its
        # GitHub/tag/upload commands. Windows-created version files are valid
        # inputs; strict version and consecutive-patch checks remain separate.
        line=next(x for x in (ROOT/'tools/publish_desktop.sh').read_text().splitlines() if x.startswith('v='))
        for component,version in (('manager','1.2.12'),('flasher','1.2.7'),('pc','1.2.4')):
            for ending in (b'\n',b'\r\n',b''):
                with self.subTest(component=component,ending=ending),tempfile.TemporaryDirectory() as folder:
                    target=Path(folder)/'desktop/versions'/component;target.parent.mkdir(parents=True)
                    target.write_bytes(version.encode('ascii')+ending)
                    result=subprocess.run([shutil.which('bash') or 'bash','-c',f'c={component}\n'+line+'\nprintf "%s" "$v"'],cwd=folder,capture_output=True,text=True)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertEqual(result.stdout,version)
if __name__=='__main__':unittest.main()

