"""Bridge lifecycle: actual local TCP plus deterministic interruption/race fixtures."""
from collections import deque
import json
from pathlib import Path
import socket
import struct
import sys
import threading
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from app.instrument_capture import Manager
from app import instruments
from app.project_store import ProjectError
import test_instrument_profiles as wire


class Capture(unittest.TestCase):
    def profile(self, source='original-source'):
        p=wire.Profiles.profile(self);p['source_id']=source;p['poll_seconds']=.1
        return p

    def wait(self, predicate):
        deadline=time.monotonic()+4
        while time.monotonic()<deadline:
            if predicate():return
            time.sleep(.01)
        self.fail('capture did not reach the expected real state')

    def test_real_tcp_bridge_emits_original_values_and_preserves_same_session(self):
        def device(sock):
            while True:
                header=sock.recv(6)
                if not header:return
                while len(header)<6:header+=wire.exact(sock,6-len(header))
                tx,protocol,length=struct.unpack('>HHH',header)
                self.assertEqual((protocol,length),(0,6));unit,function,address,count=struct.unpack('>BBHH',wire.exact(sock,length))
                self.assertEqual(unit,7);self.assertIn(function,(3,4))
                payload=b'\xff\xfe' if address==16 else b'\0\0\xc1\x48'
                self.assertEqual(len(payload),count*2)
                raw=bytes([unit,function,len(payload)])+payload
                sock.sendall(struct.pack('>HHH',tx,0,len(raw))+raw)
        port=wire.Profiles.peer(self,device)
        events=[];manager=Manager(allow_loopback=True,on_event=lambda code,fields:events.append((code,fields)))
        self.addCleanup(manager.shutdown)
        profile=self.profile();connection={'host':'127.0.0.1','port':port};sid='1'*32
        manager.start(sid,profile,connection)
        self.assertEqual(manager.start(sid,profile,connection)['session_id'],sid)
        self.wait(lambda:manager.read(sid,0)['next']>=2)
        values=[json.loads(v['line']) for v in manager.read(sid,0)['lines']]
        self.assertEqual(values[0]['values'],{'force':-2,'speed':-12.5})
        self.assertEqual(values[0]['calibrated_values']['force'],-3)
        self.assertEqual(values[0]['session_id'],sid)
        self.assertEqual(values[0]['receive_clock'],'service.monotonic')
        self.assertIsNone(values[0]['sample_time'])
        self.assertNotIn('127.0.0.1',json.dumps(manager.status()))
        with self.assertRaises(ProjectError):manager.start(sid,dict(profile,revision=4),connection)
        with self.assertRaises(ProjectError):manager.start('2'*32,profile,connection)
        manager.stop(sid);manager.shutdown()
        self.assertFalse(manager.read(sid,values[-1]['seq']+1)['active'])
        self.assertIn('INSTRUMENT_SOURCE_STARTED',[e[0] for e in events])
        self.assertIn('INSTRUMENT_SOURCE_STOPPED',[e[0] for e in events])

    def test_four_connecting_sources_and_stop_during_open_have_bounded_ownership(self):
        gate=threading.Event();closed=[]
        class Driver:
            def __init__(self,profile,*args,**kw):self.profile=profile
            def open(self):gate.wait(3)
            def close(self):closed.append(self.profile['source_id'])
        manager=Manager();profile=self.profile()
        with patch.object(instruments,'Modbus',Driver):
            try:
                for i in range(4):manager.start(str(i)*32,dict(profile,source_id='source-'+str(i)),{'host':'192.0.2.1'})
                with self.assertRaises(ProjectError):manager.start('f'*32,dict(profile,source_id='source-extra'),{'host':'192.0.2.1'})
                for i in range(4):manager.stop(str(i)*32)
            finally:
                gate.set();manager.shutdown()
        self.assertEqual(len(closed),4)
        self.assertTrue(all(v['state']=='stopped' for v in manager.status()['sessions']))

    def test_lease_expiration_observe_and_same_id_never_restart_source(self):
        clock=[0.];opens=[]
        class Driver:
            def __init__(self,*args,**kw):pass
            def open(self):opens.append(1);clock[0]+=31
            def read(self,seq):raise AssertionError('expired observer must not acquire more samples')
            def close(self):pass
        manager=Manager(clock=lambda:clock[0]);sid='a'*32;profile=self.profile();connection={'host':'192.0.2.1'}
        with patch.object(instruments,'Modbus',Driver):
            manager.start(sid,profile,connection)
            self.wait(lambda:manager.status()['sessions'][0]['state']=='interrupted')
            clock[0]=1000
            for _ in range(3):
                self.assertEqual(manager.read(sid,0)['state'],'interrupted')
                self.assertEqual(manager.start(sid,profile,connection)['state'],'interrupted')
            self.assertEqual(len(opens),1)
            self.assertEqual(manager.status()['sessions'][0]['elapsed_seconds'],31)
        manager.shutdown()

    def test_gap_and_frame_page_boundaries_remain_explicit(self):
        # Construct a completed bounded transport buffer, independently of drivers.
        manager=Manager();sid='b'*32
        manager.sessions[sid]={'id':sid,'profile':self.profile(),'state':'stopped','seq':300,'lines':deque(({'seq':n,'line':'1,2'} for n in range(44,300)),maxlen=256),
                               'error':'','skipped_retained':0,'started':0.,'ended':1.,'last_read':0.,'max_seconds':60,'request_id':''}
        with self.assertRaises(ProjectError):manager.read(sid,43)
        page=manager.read(sid,44);self.assertEqual((len(page['lines']),page['next']),(24,68))
        self.assertEqual(manager.read(sid,300)['lines'],[])
        with self.assertRaises(ProjectError):manager.read(sid,301)


if __name__=='__main__':unittest.main()
