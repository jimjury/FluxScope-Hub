"""Explicit, read-only loopback serial acquisition. No remote port commands."""
import collections,importlib.util,threading,time,uuid,json
class Capture:
    def __init__(self):self.lock=threading.RLock();self.port=None;self.session=None;self.lines=collections.deque(maxlen=256);self.seq=0;self.error='';self.stop_event=None
    def ports(self):
        if importlib.util.find_spec('serial') is None:return {'available':False,'ports':[]}
        from serial.tools import list_ports
        return {'available':True,'ports':[{'id':p.device,'name':p.description} for p in list_ports.comports()]}
    def start(self,name,baud):
        from serial import Serial
        with self.lock:
            if self.port:raise ValueError('Serial capture already active')
            if name not in {r['id'] for r in self.ports()['ports']} or baud not in (9600,19200,38400,57600,115200,230400):raise ValueError('Choose a listed port and supported baud rate')
            port=Serial(port=None,baudrate=baud,timeout=.2,write_timeout=.2);port.dtr=False;port.rts=False;port.port=name;port.open()
            self.port=port;self.session=uuid.uuid4().hex;self.lines.clear();self.seq=0;self.error='';self.stop_event=threading.Event();self.last_read=time.monotonic()
            threading.Thread(target=self._read,args=(port,self.session,self.stop_event),daemon=True).start()
            return {'session_id':self.session,'first_seq':0}
    def _read(self,port,session,stop):
        data=bytearray()
        try:
            while not stop.is_set():
                with self.lock:
                    if time.monotonic()-self.last_read>30:raise ValueError('Capture client disconnected')
                part=port.read(1024)
                if stop.is_set():break
                if not part:continue
                data.extend(part)
                if len(data)>8192:raise ValueError('Serial frame exceeds buffer')
                while b'\n' in data:
                    line,_,data=data.partition(b'\n')
                    if len(line)>4096:raise ValueError('Serial line too long')
                    text=line.decode('utf-8').rstrip('\r')
                    with self.lock:
                        if self.session!=session:return
                        self.lines.append({'seq':self.seq,'line':text,'receive_time':time.monotonic(),'receive_clock':'service.monotonic'});self.seq+=1
        except Exception as exc:
            with self.lock:
                if self.session==session:self.error=type(exc).__name__+': '+str(exc)[:160]
        finally:
            port.close()
            with self.lock:
                if self.port is port:self.port=None
    def read(self,session,after):
        with self.lock:
            if session!=self.session:raise ValueError('Capture session changed')
            if type(after) is not int or after<0:raise ValueError('Invalid sample cursor')
            self.last_read=time.monotonic();first=self.lines[0]['seq'] if self.lines else self.seq
            if after<first:raise ValueError('Capture buffer overwritten; stop and start a new segment')
            rows=[];size=0
            for r in self.lines:
                if r['seq']<after:continue
                encoded=len(json.dumps(r,ensure_ascii=False).encode('utf-8'))
                if len(rows)>=64 or size+encoded>24000:break
                rows.append(r);size+=encoded
            if after>self.seq:raise ValueError('Invalid sample cursor')
            return {'session_id':session,'lines':rows,'next':rows[-1]['seq']+1 if rows else after,'error':self.error,'active':self.port is not None}
    def stop(self,session):
        with self.lock:
            if session!=self.session:raise ValueError('Capture session changed')
            if self.stop_event:self.stop_event.set()
            return {'stopping':True}
capture=Capture()

def device_request(action,body=None,query=''):
    """Use the existing fixed device origin; no browser-supplied URL."""
    import json,urllib.request,urllib.parse
    from app.hub import HUB,OPENER
    if action not in ('session','samples'):raise ValueError('Unsupported capture route')
    if action=='samples':
        parsed=urllib.parse.parse_qs(query);session=parsed.get('session',[''])[0];after=parsed.get('after',[''])[0]
        if len(session)>32 or not session.isalnum() or not after.isdecimal() or len(after)>12:raise ValueError('Invalid device cursor')
        query='?'+urllib.parse.urlencode({'session':session,'after':after})
    else:query=''
    payload=json.dumps(body,allow_nan=False).encode() if body is not None else None
    request=urllib.request.Request(HUB+'/api/live/'+action+query,data=payload,headers={'Content-Type':'application/json'})
    with OPENER.open(request,timeout=10) as response:raw=response.read(32769)
    if len(raw)>32768:raise ValueError('Device response is too large')
    return json.loads(raw)
