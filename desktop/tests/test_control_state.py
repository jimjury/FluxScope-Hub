import sys,unittest,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import control_state as P

def snapshot(resource='CURRENT',inference='CURRENT',funnel='ENABLED'):
    return {'components':[{'component':k,'state':v} for k,v in [('resource',resource),('inference',inference),('funnel',funnel)]]}

class Policy(unittest.TestCase):
    def test_running_stopped_and_partial_are_distinct(self):
        current=P.manager(snapshot());self.assertTrue(current['start']);self.assertFalse(current['stop']);self.assertTrue(current['offline'])
        stopped=P.manager(snapshot('UNREACHABLE','UNREACHABLE','DISABLED'));self.assertFalse(stopped['start']);self.assertTrue(stopped['stop']);self.assertFalse(stopped['offline']);self.assertTrue(stopped['restart'])
        partial=P.manager(snapshot('CURRENT','UNREACHABLE'));self.assertFalse(partial['start']);self.assertTrue(partial['web']);self.assertFalse(partial['stop'])
    def test_busy_never_reenables_commands(self):
        for key,value in P.manager(snapshot(),True).items():self.assertTrue(value,key)
    def test_unknown_is_not_offline_and_listening_is_not_stopped(self):
        self.assertTrue(P.manager({'components':[]})['start'])
        s=snapshot('UNREACHABLE','UNREACHABLE','DISABLED');s['components'][0]['listening']=True
        self.assertTrue(P.manager(s)['start']);self.assertTrue(P.manager(s)['offline'])
        s['components'][0]['owned_process']=True;self.assertFalse(P.manager(s)['stop']);self.assertTrue(P.manager(s)['offline'])
    def test_funnel_and_services_are_independent(self):
        s=P.manager(snapshot('UNREACHABLE','UNREACHABLE','ENABLED'));self.assertFalse(s['stop']);self.assertFalse(s['disable']);self.assertTrue(s['network']);self.assertTrue(s['enable'])
        s=P.manager(snapshot('CURRENT','CURRENT','DISABLED'));self.assertFalse(s['enable']);self.assertTrue(s['disable']);self.assertTrue(s['start'])
    def test_both_updates_require_stopped_services_and_verified_updates(self):
        online=P.manager(snapshot(),software=True,source=True);self.assertTrue(online['software']);self.assertTrue(online['source'])
        off=snapshot('UNREACHABLE','UNREACHABLE','DISABLED');self.assertFalse(P.manager(off,software=True,source=True)['software']);self.assertTrue(P.manager(off)['software']);self.assertTrue(P.manager(off)['source'])
    def test_unrelated_project_cannot_be_started_or_stopped(self):
        rules=P.manager(snapshot('WRONG_PROJECT','WRONG_PROJECT'));self.assertTrue(rules['start']);self.assertTrue(rules['stop']);self.assertTrue(rules['disable'])
    def test_target_is_explicit_and_cannot_include_credentials_or_paths(self):
        self.assertEqual(P.device_origin('http://192.168.10.1/'),'http://192.168.10.1')
        self.assertEqual(P.device_origin('https://device.example:8443/'),'https://device.example:8443')
        for url in ['file:///a','http://user:pw@device/','http://device/api','https://device/?token=x','https://device/#x','http://device:70000']:
            with self.subTest(url=url),self.assertRaises(ValueError):P.device_origin(url)
    def test_flash_file_alignment_and_capacity(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'firmware.bin';path.write_bytes(b'x'*4096)
            self.assertTrue(P.flash_reason('','esp32s3','16','0x0',path));self.assertTrue(P.flash_reason('COM12','esp32s3','16','1',path));self.assertTrue(P.flash_reason('COM12','esp32s3','4','0x400000',path))
            self.assertEqual(P.flash_reason('COM12','esp32s3','16','0x0',path),'')
            self.assertEqual(P.flash_reason('COM12','esp32s3','16','0x0',None,False),'')
            path.write_bytes(b'');self.assertTrue(P.flash_reason('COM12','esp32s3','16','0x0',path))
if __name__=='__main__':unittest.main()
