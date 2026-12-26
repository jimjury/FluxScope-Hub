import json,sys,tempfile,unittest,urllib.request,threading,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import ota_package as ota
import ota_mirror as mirror
import share_vm
class Mirror(unittest.TestCase):
    def test_atomic_verified_payload_and_http_allowlist(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);web=root/'web';dist=root/'dist';dist.mkdir()
            for n in ota.REQUIRED:
                p=web/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'fixture')
            ota.build_bundle(web,dist/ota.ASSETS['web'])
            for k in ('rndis','ncm'):(dist/ota.ASSETS[k]).write_bytes(b'\xe9'+k.encode())
            tag='hub-fw-1.2.4'
            (dist/'ota-manifest.json').write_text(json.dumps(ota.manifest(dist,'1.2.4','a'*40,tag)))
            priv=root/'private.pem';pub=root/'public.pem'
            subprocess.run(['openssl','ecparam','-name','prime256v1','-genkey','-noout','-out',str(priv)],check=True)
            subprocess.run(['openssl','pkey','-in',str(priv),'-pubout','-out',str(pub)],check=True)
            ota.sign(dist,priv);ota.verify(dist,pub)
            def reader(url,limit):return tag.encode() if url==mirror.INDEX else (dist/url.rsplit('/',1)[1]).read_bytes()
            cache=root/'private'/'ota-mirror';self.assertEqual(mirror.sync(cache,reader,pub.read_bytes()),tag)
            self.assertEqual(mirror.sync(cache,reader,pub.read_bytes()),tag)
            self.assertEqual(ota.verify(cache/tag,pub)['tag'],tag)
            self.assertEqual(mirror.inspect_local(cache,pub.read_bytes()),tag)
            signature=cache/tag/'ota-manifest.sig';original=signature.read_bytes()
            signature.write_bytes(b'\x30'+b'x'*10)
            with self.assertRaises(Exception):mirror.inspect_local(cache,pub.read_bytes())
            signature.write_bytes(original)
            payload=cache/tag/ota.ASSETS['rndis'];original=payload.read_bytes();payload.write_bytes(b'\xe9bad')
            with self.assertRaises(ValueError):mirror.inspect_local(cache,pub.read_bytes())
            payload.write_bytes(original)
            self.assertEqual(mirror.inspect_local(cache,pub.read_bytes()),tag)
            # Exercise the actual gateway route, not a mocked HTTP reply.
            old=share_vm.ROOT;share_vm.ROOT=root
            srv=share_vm.ReadServer(('127.0.0.1',0),'x'*40,({'models':[],'weights':[],'datasets':[]},{}))
            t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
            try:
                origin='http://127.0.0.1:'+str(srv.server_port)
                with urllib.request.urlopen(origin+'/api/ota/firmware-release.txt') as r:self.assertEqual(r.read(),tag.encode())
                for n in mirror.FILES:
                    with urllib.request.urlopen(origin+'/api/ota/'+tag+'/'+n) as r:self.assertEqual(r.read(),(dist/n).read_bytes())
                for path in ('/api/ota/'+tag+'/private.pem','/api/ota/../private.pem','/api/ota/'+tag+'/../private.pem','/api/resources'):
                    with self.assertRaises(urllib.error.HTTPError):urllib.request.urlopen(origin+path)
            finally:srv.shutdown();srv.server_close();t.join();share_vm.ROOT=old
            (dist/ota.ASSETS['rndis']).write_bytes(b'\xe9corrupt')
            with self.assertRaises(ValueError):mirror.sync(cache,reader,pub.read_bytes())
            self.assertEqual((cache/'firmware-release.txt').read_text(),tag)
            self.assertEqual(ota.verify(cache/tag,pub)['tag'],tag)
            (dist/ota.ASSETS['rndis']).write_bytes((cache/tag/ota.ASSETS['rndis']).read_bytes())
            (dist/'ota-manifest.sig').write_bytes(b'\x30'+b'x'*10)
            with self.assertRaises(Exception):mirror.sync(cache,reader,pub.read_bytes())
            with self.assertRaises(ValueError):mirror.sync(cache,lambda u,l:b'hub-fw-1.2.3')
    def test_firmware_contract(self):
        code=(ROOT/'firmware/main/ota.c').read_text();page=(ROOT/'firmware/main/health.html').read_text()
        self.assertIn('fetch_release_from(session,index,base,&mirror)',code)
        self.assertIn('fetch_release_from(session,OTA_INDEX_URL,OTA_RELEASE_BASE,release)',code)
        self.assertIn('alternate_source()',code)
        self.assertIn('signature_ok(buffer,ctx.received,sig,sc.received)',code)
        self.assertNotIn('V1.2.1 首次启用 OTA',page)
if __name__=='__main__':unittest.main()
