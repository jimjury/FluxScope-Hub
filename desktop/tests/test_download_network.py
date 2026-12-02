import io,os,tempfile,unittest,sys,json
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import download_network as N,releases as R

class Network(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.settings=patch.object(N,'settings_path',return_value=Path(self.tmp.name)/'network.json');self.settings.start()
    def tearDown(self):self.settings.stop();self.tmp.cleanup()
    def test_explorer_launch_reads_windows_proxy_without_environment(self):
        with patch.object(N.urllib.request,'getproxies_environment',return_value={}),patch.object(N,'registry_proxies',return_value={'https':'http://127.0.0.1:7897'}),patch.object(N.urllib.request,'proxy_bypass_registry',return_value=False,create=True):
            options,label=N.curl_options(R.LATEST_MANIFEST)
        self.assertEqual(label,'系统代理');self.assertIn('http://127.0.0.1:7897',options)
    def test_environment_precedes_registry(self):
        with patch.object(N.urllib.request,'getproxies_environment',return_value={'https':'http://env.test:1234'}),patch.object(N,'registry_proxies') as registry:
            self.assertEqual(N.route(R.LATEST_MANIFEST)[1],'环境代理');registry.assert_not_called()
    def test_direct_mode_overrides_environment(self):
        N.save({'mode':'direct'})
        with patch.object(N.urllib.request,'getproxies_environment') as env:
            self.assertEqual(N.curl_options(R.LATEST_MANIFEST)[0],['--proxy','','--noproxy','*']);env.assert_not_called()
    def test_system_mode_overrides_environment(self):
        N.save({'mode':'system'})
        with patch.object(N,'registry_proxies',return_value={'https':'http://system.test:1234'}),patch.object(N.urllib.request,'proxy_bypass_registry',return_value=False,create=True):
            self.assertEqual(N.route(R.LATEST_MANIFEST)[0],'http://system.test:1234')
    def test_manual_validation_and_persistence(self):
        N.save({'mode':'manual','proxy':'socks5h://127.0.0.1:7897'});self.assertEqual(N.route(R.LATEST_MANIFEST)[0],'socks5h://127.0.0.1:7897')
        for value in ['file:///tmp','http://user:secret@proxy.test:80','http://proxy.test:70000','']:
            with self.assertRaises(ValueError):N.save({'mode':'manual','proxy':value})
    def test_interrupted_transfer_explains_route_without_proxy_credentials(self):
        with patch.object(N,'curl_options',return_value=(['--proxy','http://user:secret@proxy.test:80'],'环境代理')),patch.object(R.subprocess,'run',return_value=Mock(returncode=28,stdout='200 1024 40.0')):
            with self.assertRaises(RuntimeError) as caught:R.request(R.LATEST_MANIFEST)
        message=str(caught.exception);self.assertIn('curl=28',message);self.assertIn('1024',message);self.assertNotIn('secret',message)
    def test_usb_status_bypasses_internet_downloader(self):
        opener=Mock();response=Mock();response.read.return_value=b'{"build_sha":"fixture"}'
        opener.open.return_value.__enter__=Mock(return_value=response);opener.open.return_value.__exit__=Mock(return_value=False)
        with patch.object(N.urllib.request,'build_opener',return_value=opener):self.assertEqual(N.device_status()['build_sha'],'fixture')
        self.assertEqual(opener.open.call_args.args[0],'http://192.168.10.1/api/device/status')

if __name__=='__main__':unittest.main()
