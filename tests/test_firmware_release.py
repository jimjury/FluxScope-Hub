import sys, tempfile, unittest, struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from firmware_release import verify_images
import ota_package as ota

class FirmwareReleaseTests(unittest.TestCase):
    def test_independent_tag_identity(self):
        ota.validate_identity('1.3.0','a'*40,'hub-fw-1.3.0')
        for tag in ('hub-fw-1.2.2','hub-fw-1.3.0/evil','../hub-fw-1.3.0'):
            with self.assertRaises(ValueError):
                ota.validate_identity('1.3.0','a'*40,tag)
    def test_full_image_and_ota_identity(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            key=b'-----BEGIN PUBLIC KEY-----\nfixture\n-----END PUBLIC KEY-----'
            (p/'pub.pem').write_bytes(key)
            for profile in ('rndis','ncm'):
                app=bytearray(512);app[0]=0xe9
                struct.pack_into('<I',app,32,0xabcd5432)
                app[48:53]=b'1.3.0';app[80:93]=b'fluxscope_hub'
                app[128:128+len(key)]=key
                app[256:296]=b'a'*40
                app[300:300+len(profile)]=profile.encode()
                (p/ota.ASSETS[profile]).write_bytes(app)
                full=bytearray(0x620001);full[0]=0xe9;full[0x20000:0x20000+len(app)]=app
                (p/f'FluxScope-Hub-{profile}.bin').write_bytes(full)
            self.assertEqual(len(verify_images(p,'1.3.0','a'*40,p/'pub.pem')),2)
            for version,commit in [('1.3.1','a'*40),('1.3.0','b'*40)]:
                with self.assertRaises(ValueError):verify_images(p,version,commit,p/'pub.pem')
            (p/ota.ASSETS['rndis']).write_bytes(b'bad')
            with self.assertRaises(ValueError):verify_images(p,'1.3.0','a'*40,p/'pub.pem')
    def test_scoped_release_contract(self):
        whole=(ROOT/'.github/workflows/publish-hub.yml').read_text()
        scoped=(ROOT/'.github/workflows/esp32-release.yml').read_text()
        script=(ROOT/'tools/publish_esp32.sh').read_text()
        device=(ROOT/'firmware/main/ota.c').read_text()
        self.assertIn("paths: ['VERSION']",whole)
        self.assertIn("paths: ['firmware/VERSION'",scoped)
        self.assertIn("--latest=false",script)
        self.assertIn('source_tag="v$v"',script)
        self.assertIn('git tag "$source_tag" "$GITHUB_SHA"',script)
        self.assertIn('git push --atomic origin "refs/tags/$tag" "refs/tags/$source_tag"',script)
        self.assertNotIn('dist/FluxScope-Manager.exe',script)
        self.assertIn('cmp "dist/$asset" "$d/download/$asset"',script)
        self.assertLess(script.index('cmp "dist/$asset"'),script.index('git push origin "$new:refs/heads/esp32-ota-stable"'))
        self.assertIn('strcmp(release->tag,tag)',device)
        self.assertNotIn('/releases/latest/download/ota-manifest',device)

if __name__=='__main__':unittest.main()
