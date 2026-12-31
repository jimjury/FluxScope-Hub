"""Huawei/main integration regressions; only synthetic data and disposable state."""
import base64,importlib.util,json,sys,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'huawei'),str(ROOT/'desktop')]
from share_vm import OTAGateway,MirrorUnavailable
import ota_mirror
from access_admin import dispatch
from huawei_access import RemoteRegistry

class HuaweiLatest(unittest.TestCase):
    def test_later_release_does_not_republish_migration_bridge(self):
        import huawei_release as publication
        with tempfile.TemporaryDirectory() as directory:
            dist=Path(directory)
            for names in publication.FILES.values():
                for name in names:(dist/name).write_bytes(b'MZfixture' if name.endswith('.exe') else b'fixture')
            (dist/'ota-enabled.txt').write_text('false')
            with patch.dict(os.environ,GITHUB_REF='refs/heads/huawei-cloud'),patch.object(publication,'assert_current'),patch.object(publication,'snapshot',return_value={'main':'unchanged'}),patch.object(publication,'prior_version',return_value='1.2.2'),patch.object(publication,'release') as release,patch.object(publication,'point') as point,patch.object(publication,'api') as api,patch.object(publication,'gh') as gh:
                publication.publish(publication.selected('all'),dist,'jimjury/FluxScope-Hub','a'*40)
                self.assertEqual(release.call_count,5);self.assertEqual(point.call_count,5)
                api.assert_not_called();gh.assert_not_called();self.assertFalse((dist/'manifest.json').exists())

    def test_pending_publication_is_independent_of_changed_version_files(self):
        import huawei_release as publication
        with patch.object(publication,'prior_version',return_value='1.2.2'):
            self.assertEqual(publication.pending_components(['manager','esp32'],'repo'),['manager','esp32'])
        with patch.object(publication,'prior_version',return_value='1.2.3'):
            self.assertEqual(publication.pending_components(['manager'],'repo'),[])
        with patch.object(publication,'prior_version',return_value='1.2.1'):
            with self.assertRaises(ValueError):publication.pending_components(['manager'],'repo')

    def test_usb_producer_protocol_matches_huawei_consumer(self):
        import re
        source=(ROOT/'firmware/main/main.c').read_text(encoding='utf8')
        handler=source.split('static esp_err_t status_handler(',1)[1].split('static esp_err_t ',1)[0]
        protocol=re.search(r'cJSON_AddStringToObject\(j,"protocol","([^"]+)"\)',handler).group(1)
        client=(ROOT/'desktop/huawei_client.py').read_text(encoding='utf8')
        self.assertEqual(protocol,'hub-5-huawei');self.assertIn("status.get('protocol')!='"+protocol+"'",client)

    def test_channel_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'firmware-release.txt').write_text('hub-fw-1.2.43')
            self.assertEqual(OTAGateway(root).current_tag(),'hub-fw-1.2.43')
            with self.assertRaises(MirrorUnavailable):OTAGateway(root,'huawei').current_tag()
            (root/'firmware-release.txt').write_text('huawei-fw-1.2.3')
            self.assertEqual(OTAGateway(root,'huawei').current_tag(),'huawei-fw-1.2.3')
            with self.assertRaises(MirrorUnavailable):OTAGateway(root).current_tag()
            self.assertIsNone(OTAGateway(root,'huawei').route('/api/ota/hub-fw-1.2.43/ota-manifest.json'))
            with self.assertRaises(ValueError):ota_mirror.sync(root,reader=lambda *_:b'hub-fw-1.2.43',channel='huawei')

    def test_ssh_registry_preserves_optimistic_lock_and_scopes(self):
        with tempfile.TemporaryDirectory() as temp:
            state=Path(temp);(state/'runtime').mkdir()
            def call(method,*args,**kwargs):return dispatch(state,dict(method=method,args=list(args),kwargs=kwargs))
            invite=call('invite')
            from access_registry import Registry,AccessError
            r=Registry(state/'runtime/access-control.sqlite3')
            pairing=r.pair(invite['invitation'],'Android synthetic client','192.0.2.20')
            cid=pairing['client'];call('approve',cid,{'resource':None,'compute':None},0)
            tokens=r.claim(pairing['pairing'],pairing['claim_secret'])['tokens']
            self.assertTrue(call('compatibility')['required'])
            self.assertEqual(r.authenticate(tokens['resource'],'resource')['client'],cid)
            with self.assertRaises(AccessError):call('change',cid,'pause',0,scope='resource')
            client=next(x for x in call('snapshot')['clients'] if x['id']==cid)
            call('change',cid,'pause',client['version'],scope='resource')
            with self.assertRaises(AccessError):r.authenticate(tokens['resource'],'resource')
            self.assertEqual(r.authenticate(tokens['compute'],'compute')['client'],cid)
            with self.assertRaises(ValueError):call('authenticate',tokens['resource'],'resource')
            with self.assertRaises(ValueError):dispatch(state,dict(method='snapshot',args=[],kwargs={},path='/tmp/arbitrary'))

    def test_remote_adapter_uses_pinned_ssh_and_bounded_controller(self):
        s=dict(host='192.0.2.10',port='22',fingerprints='test pin',password='synthetic password',key='')
        with patch('huawei_access.H.SSH') as ssh:
            ssh.return_value.__enter__.return_value.controller.return_value='{"clients":[]}'
            value=RemoteRegistry(s).snapshot();self.assertEqual(value,{'clients':[]})
            ssh.assert_called_once_with(s['host'],s['port'],s['fingerprints'],s['password'],s['key'])
            args=ssh.return_value.__enter__.return_value.controller.call_args.args
            self.assertEqual(args[0],'access');self.assertEqual(json.loads(base64.b64decode(args[1])),dict(method='snapshot',args=[],kwargs={}))

    def test_private_ca_controls_have_real_labels_and_handlers(self):
        from html.parser import HTMLParser
        class IDs(HTMLParser):
            def __init__(self):super().__init__();self.ids=[];self.labels=[]
            def handle_starttag(self,tag,attrs):
                a=dict(attrs)
                if 'id'in a:self.ids.append(a['id'])
                if tag=='label' and 'for'in a:self.labels.append(a['for'])
        for file,ids in [('firmware/main/health.html',['server-ca','server-public']),('web/portal/network.html',['caPem','profileFile','clearCa'])]:
            h=IDs();h.feed((ROOT/file).read_text(encoding='utf8'))
            for id in ids:self.assertEqual(h.ids.count(id),1);self.assertIn(id,h.labels)

    def test_private_profile_preserves_paged_resource_query(self):
        from app import hub
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'profile.json'
            path.write_text(json.dumps(dict(protocol=1,url='https://192.0.2.10:8766',token='a'*40,ca_pem='synthetic certificate fixture')))
            with patch.dict(os.environ,FLUXSCOPE_HUAWEI_PROFILE=str(path)),patch.object(hub.ssl,'create_default_context'),patch.object(hub.urllib.request,'build_opener') as opener:
                hub.hub_open('/api/hub/resources?view=index&part=1&revision=synthetic')
                request=opener.return_value.open.call_args.args[0]
                self.assertEqual(request.full_url,'https://192.0.2.10:8766/api/resources?view=index&part=1&revision=synthetic')
                self.assertEqual(request.get_header('Authorization'),'Bearer '+'a'*40)
                with self.assertRaises(ValueError):hub.hub_open('https://elsewhere.test/api/hub/resources')

if __name__=='__main__':unittest.main()
