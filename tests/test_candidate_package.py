"""Exercise the actual unsigned USB candidate container and immutable RC identity."""
import contextlib,io,json,struct,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import candidate_package as candidate
import ota_package as ota

class CandidatePackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        web=self.root/'web'
        for name in ota.REQUIRED:
            p=web/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(name.encode())
        ota.build_bundle(web,self.root/'FluxScope-Hub-web.bin')
        for number,profile in enumerate(('ncm','rndis')):
            app=bytearray(512);app[0]=0xe9;struct.pack_into('<I',app,32,0xabcd5432)
            for offset,value in ((48,b'1.2.33'),(80,b'fluxscope_hub'),(160,b'a'*40),(240,b'OTA_DISABLED_NO_TRUST_KEY')):
                app[offset:offset+len(value)]=value
            app[400]=number
            full=bytearray(0x620001);full[0]=0xe9;full[0x20000:0x20000+len(app)]=app
            (self.root/f'FluxScope-Hub-{profile}.bin').write_bytes(full)
            (self.root/f'FluxScope-Hub-{profile}-ota.bin').write_bytes(app)
    def tearDown(self):self.tmp.cleanup()
    def package(self,tag='hub-fw-1.2.33-rc.2'):
        with contextlib.redirect_stdout(io.StringIO()):return candidate.package(self.root,'1.2.33','a'*40,tag)
    def test_rc2_emits_only_complete_usb_pair_and_checksums(self):
        result=self.package();self.assertEqual(result['tag'],'hub-fw-1.2.33-rc.2')
        self.assertEqual(result['installation'],'full-usb-only')
        self.assertEqual(set(result['files']),{'FluxScope-Hub-ncm.bin','FluxScope-Hub-rndis.bin'})
        self.assertEqual(json.loads((self.root/'candidate-manifest.json').read_text())['commit'],'a'*40)
        self.assertFalse((self.root/'ota-manifest.json').exists())
        self.assertEqual(len((self.root/'SHA256SUMS.txt').read_text().splitlines()),3)
    def test_previous_rc_remains_valid_but_other_identities_are_rejected(self):
        self.assertEqual(self.package('hub-fw-1.2.33-rc.1')['channel'],'candidate')
        for tag in ('hub-fw-1.2.33','hub-fw-1.2.32-rc.2','hub-fw-1.2.33-rc.02','hub-fw-1.2.33-rc.3'):
            with self.subTest(tag=tag),self.assertRaises(ValueError):self.package(tag)
    def test_mismatched_application_and_identical_profiles_are_rejected(self):
        path=self.root/'FluxScope-Hub-ncm-ota.bin';original=path.read_bytes();corrupt=bytearray(original);corrupt[400]^=1;path.write_bytes(corrupt)
        with self.assertRaises(ValueError):self.package()
        path.write_bytes(original)
        for suffix in ('.bin','-ota.bin'):
            (self.root/('FluxScope-Hub-rndis'+suffix)).write_bytes((self.root/('FluxScope-Hub-ncm'+suffix)).read_bytes())
        with self.assertRaises(ValueError):self.package()
    def test_corrupt_web_bundle_is_rejected(self):
        path=self.root/'FluxScope-Hub-web.bin';raw=path.read_bytes();path.write_bytes(raw[:-1])
        with self.assertRaises(ValueError):self.package()

if __name__=='__main__':unittest.main()
