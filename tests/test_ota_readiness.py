"""Actual gateway HTTP; generated signed fixture, never a physical OTA claim."""
from pathlib import Path
import sys,json,tempfile,threading,unittest,urllib.request,urllib.error,hashlib,os,errno
from unittest.mock import patch
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import ota_package as ota
import ota_mirror as mirror
import share_vm as server
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

def fixture(root,version='1.2.27'):
    tag='hub-fw-'+version;cache=root/'private/ota-mirror';dist=cache/tag;dist.mkdir(parents=True)
    web=root/'web'
    for name in ota.REQUIRED:
        p=web/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'generated test resource')
    ota.build_bundle(web,dist/ota.ASSETS['web'])
    for profile in ('rndis','ncm'):(dist/ota.ASSETS[profile]).write_bytes(b'\xe9generated-'+profile.encode())
    raw=json.dumps(ota.manifest(dist,version,'a'*40,tag)).encode()
    (dist/'ota-manifest.json').write_bytes(raw)
    (dist/'ota-manifest.sig').write_bytes(ec.generate_private_key(ec.SECP256R1()).sign(raw,ec.ECDSA(hashes.SHA256())))
    (cache/'firmware-release.txt').write_bytes(tag.encode())
    return cache,tag,{name:(dist/name).read_bytes() for name in mirror.FILES}

class Readiness(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.cache,self.tag,self.files=fixture(self.root);(self.root/'private/service-logs').mkdir()
        self.srv=server.ReadServer(('127.0.0.1',0),'test-only-'+'a'*40,({'models':[],'weights':[],'datasets':[]},{}),self.root/'private/service-metrics.json',ota_root=self.cache)
        self.thread=threading.Thread(target=self.srv.serve_forever,daemon=True);self.thread.start();self.base='http://127.0.0.1:'+str(self.srv.server_port)
        self.http=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def tearDown(self):self.srv.shutdown();self.srv.server_close();self.thread.join();self.tmp.cleanup()
    def get(self,path):
        try:
            with self.http.open(self.base+path,timeout=5) as r:return r.status,r.read()
        except urllib.error.HTTPError as error:
            with error:return error.code,error.read()
    def index(self):return self.get('/api/ota/firmware-release.txt')
    def diagnostic(self):return json.loads((self.root/'private/service-logs/ota-status.json').read_text(encoding='utf-8'))
    def test_each_missing_file_blocks_discovery_and_recovers_without_restart(self):
        for name,raw in self.files.items():
            with self.subTest(file=name):
                p=self.cache/self.tag/name;p.unlink()
                status,body=self.index();self.assertEqual(status,503);self.assertEqual(json.loads(body)['error'],'OTA_FILE_UNREADABLE')
                self.assertNotIn(str(self.root).encode(),body)
                health=json.loads(self.get('/health')[1]);self.assertEqual(health['status'],'ok');self.assertFalse(health['ota']['ready'])
                self.assertEqual(self.diagnostic()['detail']['file'],name)
                p.write_bytes(raw);self.assertEqual(self.index(),(200,self.tag.encode()));self.assertTrue(self.diagnostic()['state']['ready'])
                for file,expected in self.files.items():self.assertEqual(self.get('/api/ota/'+self.tag+'/'+file),(200,expected))
    def test_hash_corruption_and_invalid_signature_shape_block_index(self):
        for name in ota.ASSETS.values():
            with self.subTest(file=name):
                p=self.cache/self.tag/name;raw=p.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:])
                self.assertEqual(json.loads(self.index()[1])['error'],'OTA_PAYLOAD_MISMATCH');self.assertEqual(self.index()[0],503)
                p.write_bytes(raw);self.assertEqual(self.index()[0],200)
        p=self.cache/self.tag/'ota-manifest.sig';p.write_bytes(b'not-der-signature');self.assertEqual(json.loads(self.index()[1])['error'],'OTA_SIGNATURE_FORMAT')
    def test_malformed_manifest_and_index_and_forbidden_routes(self):
        p=self.cache/self.tag/'ota-manifest.json';p.write_bytes(b'{broken')
        self.assertEqual(json.loads(self.index()[1])['error'],'OTA_MANIFEST_INVALID');p.write_bytes(self.files[p.name])
        p.write_bytes(b'['*1500+b']'*1500);self.assertEqual(json.loads(self.index()[1])['error'],'OTA_MANIFEST_INVALID');p.write_bytes(self.files[p.name])
        with patch.object(server.json,'loads',side_effect=RecursionError):
            with self.assertRaisesRegex(server.MirrorUnavailable,'OTA_MANIFEST_INVALID'):self.srv.ota.inspect()
        pointer=self.cache/'firmware-release.txt';pointer.write_bytes(b'../secret')
        self.assertEqual(json.loads(self.index()[1])['error'],'OTA_INDEX_INVALID');pointer.write_bytes(self.tag.encode())
        for path in ('/api/ota/'+self.tag+'/private.pem','/api/ota/'+self.tag+'/../private.pem','/api/ota/hub-fw-1.2.1/ota-manifest.json'):
            self.assertEqual(self.get(path)[0],404)
    def test_fresh_checks_diagnostics_bounded_and_no_cached_success(self):
        self.assertEqual(self.index()[0],200)
        p=self.cache/self.tag/'ota-manifest.json'
        for _ in range(12):
            p.unlink();self.assertEqual(self.index()[0],503)
            prior=(self.root/'private/service-logs/ota-status.json').read_bytes();self.assertEqual(self.index()[0],503);self.assertEqual(prior,(self.root/'private/service-logs/ota-status.json').read_bytes())
            p.write_bytes(self.files[p.name]);self.assertEqual(self.index()[0],200)
        d=self.diagnostic();self.assertEqual(len(d['events']),20);self.assertEqual(d['pid'],os.getpid());self.assertEqual(d['modules']['gateway']['file'],str(Path(server.__file__).resolve()))
        self.assertNotIn('root',json.loads(self.get('/health')[1])['ota'])
        self.assertEqual(d['events'][-1]['loaded_code_sha256'],d['loaded_code_sha256']);self.assertEqual(d['events'][-1]['modules'],d['modules'])
    def test_two_servers_keep_their_own_context_after_global_root_changes(self):
        with tempfile.TemporaryDirectory() as other:
            root=Path(other);cache,tag,files=fixture(root,'1.2.28');old=server.ROOT
            try:
                server.ROOT=root
                second=server.ReadServer(('127.0.0.1',0),'x'*40,({'models':[],'weights':[],'datasets':[]},{}))
                t=threading.Thread(target=second.serve_forever,daemon=True);t.start()
                server.ROOT=root/'unrelated'
                self.assertEqual(self.index(),(200,self.tag.encode()))
                with self.http.open('http://127.0.0.1:'+str(second.server_port)+'/api/ota/firmware-release.txt') as response:self.assertEqual(response.read(),tag.encode())
            finally:
                server.ROOT=old
                if 'second' in locals():second.shutdown();second.server_close();t.join()
    def test_permission_error_and_file_change_preserve_specific_reason(self):
        with patch.object(Path,'open',side_effect=PermissionError(errno.EACCES,'denied')):
            with self.assertRaises(server.MirrorUnavailable) as failure:self.srv.ota.read_file(self.tag,'ota-manifest.json')
        self.assertEqual(failure.exception.detail['errno'],errno.EACCES)
        with patch.object(Path,'resolve',side_effect=PermissionError(errno.EACCES,'root denied')):
            gate=server.OTAGateway(self.cache)
            with self.assertRaisesRegex(server.MirrorUnavailable,'OTA_FILE_UNREADABLE'):gate.read_file(self.tag,'ota-manifest.json')
        p=self.cache/self.tag/'ota-manifest.json';s=p.stat()
        before=SimpleNamespace(st_mode=s.st_mode,st_size=s.st_size,st_mtime_ns=s.st_mtime_ns,st_ctime_ns=s.st_ctime_ns)
        after=SimpleNamespace(**dict(before.__dict__,st_mtime_ns=s.st_mtime_ns+1))
        with patch.object(os,'fstat',side_effect=[before,after]):
            with self.assertRaisesRegex(server.MirrorUnavailable,'OTA_FILE_CHANGED'):self.srv.ota.read_file(self.tag,p.name)
    def test_malformed_private_diagnostics_do_not_break_healthy_mirror(self):
        p=self.root/'private/service-logs/ota-status.json'
        for raw in (b'null',b'[]',b'{"events":null}',b'{broken',b'['*1500+b']'*1500,b' '*131073):
            p.write_bytes(raw);self.srv.ota_last=None
            self.assertEqual(self.index(),(200,self.tag.encode()));self.assertEqual(len(self.diagnostic()['events']),1)
        p.write_bytes(b' '*131073);self.srv.ota_last=None
        with patch.object(Path,'read_text',side_effect=AssertionError('oversized diagnostics must not be read')):self.assertEqual(self.index(),(200,self.tag.encode()))

if __name__=='__main__':unittest.main()
