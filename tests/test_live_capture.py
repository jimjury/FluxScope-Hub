"""Read-only serial lifecycle and cursor bounds under an explicit fake serial port."""
import collections,json,sys,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
from app.live_capture import Capture,device_request

class Port:
    def __init__(self,*args,**kwargs):self.dtr=True;self.rts=True;self.closed=False;self.parts=collections.deque();self.lock=threading.Lock();self.open_state=None
    def open(self):self.open_state=(self.dtr,self.rts,self.port)
    def read(self,size):
        time.sleep(.005)
        with self.lock:return self.parts.popleft() if self.parts else b''
    def close(self):self.closed=True
    def feed(self,part):
        with self.lock:self.parts.append(part)
    def write(self,*args):raise AssertionError('Collector must never write serial commands')

class LiveCapture(unittest.TestCase):
    def wait(self,condition):
        end=time.monotonic()+2
        while not condition() and time.monotonic()<end:time.sleep(.005)
        self.assertTrue(condition())
    def test_explicit_start_fragmentation_stop_and_stale_client(self):
        capture=Capture();port=Port();capture.ports=lambda:{'available':True,'ports':[{'id':'TEST_PORT'}]}
        with patch('serial.Serial',return_value=port):
            with self.assertRaises(ValueError):capture.start('arbitrary_path',115200)
            opened=capture.start('TEST_PORT',115200);sid=opened['session_id'];self.assertEqual(port.open_state,(False,False,'TEST_PORT'))
            with self.assertRaises(ValueError):capture.start('TEST_PORT',115200)
            port.feed(b'1,');port.feed(b'2\n3,4\n');self.wait(lambda:capture.seq==2)
            response=capture.read(sid,0);self.assertEqual([r['line'] for r in response['lines']],['1,2','3,4']);self.assertEqual(response['next'],2)
            with self.assertRaises(ValueError):capture.read('old-session',0)
            with self.assertRaises(ValueError):capture.stop('old-session')
            capture.stop(sid);self.wait(lambda:port.closed);self.assertIsNone(capture.port)
    def test_overwrite_future_cursor_and_encoded_response_limit(self):
        capture=Capture();capture.session='test';capture.port=object();capture.seq=300
        capture.lines.extend({'seq':i,'line':'"'*4096} for i in range(44,300))
        with self.assertRaises(ValueError):capture.read('test',43)
        with self.assertRaises(ValueError):capture.read('test',301)
        with self.assertRaises(ValueError):capture.read('test',True)
        response=capture.read('test',44);self.assertLessEqual(len(json.dumps(response,ensure_ascii=False).encode()),32768);self.assertTrue(0<len(response['lines'])<64)
    def test_invalid_utf8_and_line_too_long_close_port(self):
        for data in (b'\xff\n',b'a'*4097+b'\n'):
            capture=Capture();port=Port();capture.ports=lambda:{'ports':[{'id':'TEST_PORT'}]}
            with patch('serial.Serial',return_value=port):
                sid=capture.start('TEST_PORT',115200)['session_id'];port.feed(data);self.wait(lambda:port.closed);self.assertTrue(capture.read(sid,0)['error']);self.assertEqual(capture.seq,0)
    def test_lease_expires_without_client_and_never_reopens(self):
        capture=Capture();port=Port();capture.ports=lambda:{'ports':[{'id':'TEST_PORT'}]}
        with patch('serial.Serial',return_value=port) as create:
            sid=capture.start('TEST_PORT',115200)['session_id']
            with capture.lock:capture.last_read-=31
            self.wait(lambda:port.closed);self.assertFalse(capture.read(sid,0)['active']);self.assertEqual(create.call_count,1)
    def test_device_proxy_does_not_accept_url_or_unbounded_cursor(self):
        for action,query in [('http://example.invalid/',''),('samples','session=x&after=-1'),('samples','session=x&after='+'1'*40),('samples','session=http://x&after=0')]:
            with self.subTest(action=action,query=query),self.assertRaises(ValueError):device_request(action,query=query)
if __name__=='__main__':unittest.main()
