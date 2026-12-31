"""Huawei migration contracts: separate update channels, release scope and signed mirror integrity."""
import ast,hashlib,importlib.util,io,json,os,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'desktop')]
import huawei_release as publication
import ota_mirror as mirror
import ota_package as ota

def huawei_updater():
    spec=importlib.util.spec_from_file_location('huawei_test_updater',ROOT/'desktop/releases.py')
    mod=importlib.util.module_from_spec(spec)
    fake=types.ModuleType('build_info');fake.CHANNEL='huawei';fake.COMMIT='a'*40;fake.VERSION='1.2.2'
    with patch.dict(sys.modules,{'build_info':fake}):spec.loader.exec_module(mod)
    return mod

class HuaweiSync(unittest.TestCase):
    def test_python_sources_compile(self):
        for directory in ('desktop','huawei','tools','runtime/app'):
            for path in (ROOT/directory).glob('*.py'):
                ast.parse(path.read_text('utf-8-sig'),filename=str(path))
    def test_component_versions_and_scope(self):
        self.assertEqual(set(publication.selected('all')),set(publication.FILES))
        self.assertEqual(publication.selected('manager'),['manager'])
        for value in ('main','manager,manager',''):
            with self.assertRaises(ValueError):publication.selected(value)
        publication.next_patch('1.2.1','1.2.2')
        for old,new in [('1.2.1','1.2.4'),('1.2.2','1.2.2'),('1.2.2','1.3.0')]:
            with self.assertRaises(ValueError):publication.next_patch(old,new)
    def test_huawei_component_discovery_and_cross_channel_rejection(self):
        r=huawei_updater()
        self.assertEqual(set(r.COMPONENT_FILES),set(publication.FILES))
        for component in publication.FILES:
            m={'schema':1,'component':component,'version':'1.2.2','commit':'a'*40,'tag':'huawei-'+r.PREFIX[component]+'-1.2.2',
               'files':{n:{'size':3,'sha256':hashlib.sha256(b'new').hexdigest()} for n in r.COMPONENT_FILES[component]}}
            with patch.object(r,'request',return_value=io.BytesIO(m['tag'].encode())) as req,patch.object(r,'get_json',return_value=m):
                self.assertEqual(r.component_release(component),m)
                self.assertIn('/huawei-',req.call_args.args[0])
            wrong=dict(m,tag=m['tag'].replace('huawei-','hub-',1))
            with self.assertRaises(ValueError):r.validate_manifest(wrong,wrong['tag'])
        self.assertFalse(r.update_available({'version':'1.2.2'},'1.2.3'))
    def test_unrelated_indexes_and_scope_are_not_modified(self):
        before={'unchanged':'main/latest'}
        with tempfile.TemporaryDirectory() as work:
            work=Path(work);(work/'FluxScope-Huawei-Manager.exe').write_bytes(b'MZsynthetic')
            with patch.dict(os.environ,{'GITHUB_REF':'refs/heads/huawei-cloud'}),patch.object(publication,'assert_current'),patch.object(publication,'snapshot',return_value=before),patch.object(publication,'prior_version',return_value='1.2.2'),patch.object(publication,'release') as release,patch.object(publication,'point') as point:
                publication.publish(['manager'],work,'jimjury/FluxScope-Hub','a'*40)
                self.assertEqual(release.call_count,1)
                self.assertEqual(point.call_args.args[1],'manager')
                self.assertEqual(point.call_count,1)
                self.assertEqual(release.call_args.args[1],'huawei-manager-1.2.3')
    def test_all_components_migration_keeps_legacy_bridge(self):
        with tempfile.TemporaryDirectory() as work:
            dist=Path(work)
            for names in publication.FILES.values():
                for name in names:(dist/name).write_bytes(b'MZfixture' if name.endswith('.exe') else b'fixture')
            (dist/'ota-enabled.txt').write_text('false')
            with patch.dict(os.environ,{'GITHUB_REF':'refs/heads/huawei-cloud','GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1'}),patch.object(publication,'assert_current'),patch.object(publication,'snapshot',return_value={'unchanged':True}),patch.object(publication,'version',return_value='1.2.2'),patch.object(publication,'prior_version',return_value='1.2.1'),patch.object(publication,'release') as release,patch.object(publication,'point') as point,patch.object(publication,'api',return_value=None),patch.object(publication,'gh') as gh:
                publication.publish(publication.selected('all'),dist,'jimjury/FluxScope-Hub','a'*40)
                self.assertEqual(release.call_count,6)
                self.assertEqual(point.call_count,5)
                legacy=json.loads((dist/'manifest.json').read_text())
                self.assertEqual(legacy['tag'],'huawei-123-1')
                self.assertEqual(set(legacy['files']),set().union(*(publication.FILES[c] for c in publication.FILES if c!='pc')))
                self.assertIn('huawei-stable',gh.call_args.args[0])
    def test_stale_and_wrong_branch_rejected_before_mutation(self):
        with patch.dict(os.environ,{'GITHUB_REF':'refs/heads/main'}),patch.object(publication,'release') as release:
            with self.assertRaises(ValueError):publication.publish(['manager'],Path('dist'),'jimjury/FluxScope-Hub','a'*40)
            release.assert_not_called()
        with patch.object(publication,'current_head',return_value='b'*40):
            with self.assertRaises(ValueError):publication.assert_current('jimjury/FluxScope-Hub','a'*40)
    def test_huawei_signed_mirror_and_failed_sync_preserves_cache(self):
        with tempfile.TemporaryDirectory() as work:
            work=Path(work);stage=work/'stage';stage.mkdir();web=work/'web'
            for name in ota.REQUIRED:
                p=web/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(name.encode())
            ota.build_bundle(web,stage/ota.ASSETS['web'])
            for profile in ('rndis','ncm'):(stage/ota.ASSETS[profile]).write_bytes(b'\xe9'+profile.encode())
            key=work/'private.pem';pub=work/'public.pem'
            subprocess.run(['openssl','ecparam','-name','prime256v1','-genkey','-noout','-out',str(key)],check=True)
            subprocess.run(['openssl','pkey','-in',str(key),'-pubout','-out',str(pub)],check=True)
            tag='huawei-fw-1.2.2';m=ota.manifest(stage,'1.2.2','a'*40,tag)
            (stage/'ota-manifest.json').write_text(json.dumps(m))
            ota.sign(stage,key)
            blobs={name:(stage/name).read_bytes() for name in mirror.FILES}
            def reader(url,limit):
                data=tag.encode() if url.endswith('/firmware-release.txt') else blobs[url.rsplit('/',1)[-1]]
                if len(data)>limit:raise ValueError('test size')
                return data
            target=work/'mirror'
            self.assertEqual(mirror.sync(target,reader,pub.read_bytes(),channel='huawei'),tag)
            import builtins
            original_import=builtins.__import__
            def no_crypto(name,*args,**kwargs):
                if name.startswith('cryptography'):raise ImportError('synthetic minimal controller')
                return original_import(name,*args,**kwargs)
            with patch('builtins.__import__',side_effect=no_crypto):
                mirror.verify_signature((stage/'ota-manifest.json').read_bytes(),(stage/'ota-manifest.sig').read_bytes(),pub.read_bytes())
                with self.assertRaises(subprocess.CalledProcessError):mirror.verify_signature(b'tampered manifest',(stage/'ota-manifest.sig').read_bytes(),pub.read_bytes())
            self.assertEqual(mirror.response(target,'/api/ota/firmware-release.txt'),tag.encode())
            self.assertIsNone(mirror.response(target,'/api/ota/'+tag+'/../private.pem'))
            old=(target/'firmware-release.txt').read_bytes()
            blobs['ota-manifest.sig']=b'broken-signature'
            with self.assertRaises(Exception):mirror.sync(target,reader,pub.read_bytes(),channel='huawei')
            self.assertEqual((target/'firmware-release.txt').read_bytes(),old)
            with self.assertRaises(ValueError):mirror.sync(work/'wrong',reader,pub.read_bytes(),channel='hub')
    def test_usb_fallback_discovery_preserves_channel_checks(self):
        import huawei_client as client,device_entry
        class Reply(io.BytesIO):
            def __enter__(self):return self
            def __exit__(self,*args):self.close()
        good=json.dumps({'protocol':'hub-5-huawei'}).encode()
        with patch.object(client.urllib.request,'build_opener') as build,patch.object(device_entry,'probe',return_value='http://192.168.11.1/'):
            build.return_value.open.side_effect=[OSError('fixed address missing'),Reply(good)]
            self.assertEqual(client.device_base(),'http://192.168.11.1')
            self.assertEqual(build.return_value.open.call_args.args[0],'http://192.168.11.1/api/device/status')
        with patch.object(client.urllib.request,'build_opener') as build,patch.object(device_entry,'probe',return_value='http://192.168.11.1/'):
            build.return_value.open.side_effect=[OSError('fixed address missing'),Reply(b'{"protocol":"hub-4"}')]
            with self.assertRaises(ValueError):client.device_base()
    def test_firmware_origin_trust_is_separate(self):
        code=(ROOT/'firmware/main/main.c').read_text()
        self.assertIn('strlcpy(request_ca,server_profiles[idx].ca',code)
        self.assertIn('.cert_pem=request_ca[0]?request_ca:NULL',code)
        self.assertIn('cloud_profile',code)  # migration of prior single-node CA
        self.assertIn('sv%cca',code)
        ota_code=(ROOT/'firmware/main/ota.c').read_text()
        self.assertIn('huawei-esp32-ota-stable',ota_code)
        self.assertIn('strncmp(tag,"huawei-fw-",10)',ota_code)
        self.assertIn('s_mirror_ca[0]&&s_mirror[0]&&!strcmp(origin,s_mirror)',ota_code)
        self.assertIn('config.cert_pem=s_mirror_ca;config.crt_bundle_attach=NULL',ota_code)
        self.assertNotIn('skip_cert_common_name_check=true',ota_code)
        self.assertIn('strcmp(hex,release.sha256)',ota_code)
    def test_split_data_worker_and_server(self):
        worker=(ROOT/'runtime/app/worker.py').read_text()
        server=(ROOT/'runtime/app/server.py').read_text()
        self.assertIn('from app.storage import ROOT, local',worker)
        self.assertIn("RunLock(ROOT / 'runs' / '.compute.lock')",worker)
        self.assertIn("str(CODE_ROOT/'app/worker.py')",server)
        self.assertIn('CODE_ROOT',server)
        self.assertIn('FLUXSCOPE_DATA_ROOT',(ROOT/'runtime/app/storage.py').read_text())
    def test_deployment_protects_other_services(self):
        text=(ROOT/'huawei/deploy.py').read_text()
        self.assertIn('CPUQuota=100%',text)
        self.assertIn('MemoryMax=768M',text)
        self.assertIn('MemoryMax=384M',text)
        self.assertIn('--port 18879',text)
        self.assertIn("'torch==2.15.0'",text)
        self.assertIn('mirror.sync(mirror_root,reader=reader,channel=',text)
        self.assertIn("'tools/ota_mirror.py'",text)
if __name__=='__main__':unittest.main()
