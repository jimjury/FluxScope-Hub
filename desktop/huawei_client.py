"""Transport for the Windows Huawei manager. Verify SSH host key before authentication."""
import base64, hashlib, ipaddress, json, re, shlex, ssl, time, urllib.request, secrets
from pathlib import Path
STAGE='/root/.fluxscope-huawei-staging'
CONTROLLER='/opt/fluxscope-huawei/current/huawei/deploy.py'
def validate_host(host,port,fingerprints):
    host=str(ipaddress.IPv4Address(host))
    if not 1<=int(port)<=65535:raise ValueError('Invalid SSH port')
    keys=set(fingerprints.split())
    if not keys or any(not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',k) for k in keys):raise ValueError('Enter SSH SHA256 fingerprints from the trusted CloudShell session')
    return host,int(port),keys
def fingerprint(key):
    return 'SHA256:'+base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')
def verify_key(key,expected):
    if fingerprint(key) not in expected:raise ValueError('SSH host key mismatch: connection refused')
def profile_check(p,host=None):
    from urllib.parse import urlsplit
    u=urlsplit(p['url'])
    if p.get('protocol')!=1 or u.scheme!='https' or u.port!=8766 or u.username or u.password or u.query or u.fragment or u.path not in ('','/'):raise ValueError('Invalid profile URL')
    ip=str(ipaddress.IPv4Address(u.hostname))
    if host and ip!=host:raise ValueError('Profile origin mismatch')
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',p['token']) or not 1<=len(p['ca_pem'])<=3071 or 'PRIVATE KEY' in p['ca_pem']:raise ValueError('Invalid profile')
    return ssl.create_default_context(cadata=p['ca_pem'])
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):raise ValueError('Redirect refused')
def probe(p):
    ctx=profile_check(p)
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
    with op.open(urllib.request.Request(p['url']+'/api/resources?group=summary',headers={'Authorization':'Bearer '+p['token']}),timeout=20) as r:
        data=json.loads(r.read(65536))
        if not isinstance(data.get('counts'),dict):raise ValueError('Unexpected response')
        return data
def device_base():
    """Prefer the fixed USB entry, then use the shared local gateway discovery."""
    import device_entry
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def valid(base):
        with op.open(base+'api/device/status',timeout=3) as response:
            status=json.loads(response.read(8192))
        if status.get('protocol')!='hub-5-huawei':raise ValueError('Use Huawei-compatible firmware')
        return base.rstrip('/')
    try:return valid(device_entry.URL)
    except (OSError,ValueError):
        found=device_entry.probe()
        if not isinstance(found,str):raise ValueError('未发现华为云设备网页，请检查 USB 连接及固件')
        return valid(found)

def provision(p):
    profile_check(p)
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    base=device_base()
    with op.open(base+'/api/device/status',timeout=5) as r:s=json.loads(r.read(8192))
    if s.get('protocol')!='hub-5-huawei':raise ValueError('Update ESP32 to Huawei-compatible firmware before provisioning')
    with op.open(urllib.request.Request(base+'/api/cloud/connect',data=json.dumps(p).encode(),headers={'Content-Type':'application/json'},method='POST'),timeout=15) as r:
        if not json.loads(r.read(8192)).get('ok'):raise RuntimeError('Device rejected profile')
    with op.open(base+'/api/device/status',timeout=5) as r:
        s=json.loads(r.read(8192))
        if s.get('cloud_url')!=p['url'] or not s.get('private_ca'):raise RuntimeError('Device profile was not confirmed')
    return s
class SSH:
    def __init__(self,host,port,fps,password='',key=''):
        import paramiko
        host,port,expected=validate_host(host,port,fps)
        class Pin(paramiko.MissingHostKeyPolicy):
            def missing_host_key(self,client,hostname,key):
                verify_key(key,expected)
        self.host=host;self.client=paramiko.SSHClient();self.client.set_missing_host_key_policy(Pin())
        try:self.client.connect(host,port=port,username='root',password=password or None,key_filename=key or None,allow_agent=True,look_for_keys=True,timeout=12,banner_timeout=15,auth_timeout=20)
        except Exception:self.client.close();raise
    def __enter__(self):return self
    def __exit__(self,*a):self.client.close()
    def run(self,args,timeout=180):
        command=' '.join(shlex.quote(str(x)) for x in args)
        channel=self.client.get_transport().open_session(timeout=15)
        channel.exec_command(command);data=bytearray();err=bytearray();deadline=time.monotonic()+timeout
        try:
            while True:
                if channel.recv_ready():
                    b=channel.recv(32768)
                    if len(data)+len(b)<=1024*1024:data.extend(b)
                if channel.recv_stderr_ready():
                    b=channel.recv_stderr(32768)
                    err.extend(b)
                    if len(err)>65536:del err[:-65536]
                if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                    status=channel.recv_exit_status();break
                if time.monotonic()>=deadline:raise TimeoutError('SSH operation timed out; refresh remote status before retrying')
                time.sleep(.05)
            if status:raise RuntimeError('SSH exit '+str(status)+': '+err.decode('utf-8','replace')[-2000:])
            return data.decode('utf-8','replace')
        finally:channel.close()
    def controller(self,action,*args,timeout=180):
        if action not in ('status','profile','import','start','stop','restart','publish','private','rollback','renew','rotate','logs','cache','compute-enable','compute-disable','compute-token','ota-import','access'):raise ValueError('Unknown operation')
        return self.run(['/usr/bin/python3','-B',CONTROLLER,action,*args],timeout)
    def upload(self,path,progress=None):
        import hashlib
        path=Path(path)
        if not path.is_file() or not 0<path.stat().st_size<=512*1024**2:raise ValueError('Invalid upload size')
        name=STAGE+'/'+secrets.token_hex(16)+'.zip'
        self.run(['install','-d','-m','700',STAGE])
        with self.client.open_sftp() as s:
            s.get_channel().settimeout(60)
            try:s.put(str(path),name,callback=progress,confirm=True);s.chmod(name,0o600)
            except Exception:
                try:s.remove(name)
                except OSError:pass
                raise
        h=hashlib.sha256()
        with path.open('rb') as f:
            for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
        return name,h.hexdigest()
    def deploy(self,path,manifest,progress=None):
        remote,sha=self.upload(path,progress);script=remote+'.py'
        try:
            if sha!=manifest['files']['FluxScope-Huawei-Source.zip']['sha256']:raise ValueError('Local source changed after release verification')
            # Only a known, hash-verified release's controller is executed as root.
            code='import hashlib,sys,zipfile,pathlib; p=pathlib.Path(sys.argv[1]); assert hashlib.sha256(p.read_bytes()).hexdigest()==sys.argv[2]; z=zipfile.ZipFile(p); b=z.read("FluxScope-Hub/huawei/deploy.py"); assert len(b)<262144; pathlib.Path(sys.argv[3]).write_bytes(b)'
            self.run(['/usr/bin/python3','-c',code,remote,sha,script])
            return self.run(['/usr/bin/python3','-B',script,'install',remote,sha,manifest['commit'],self.host],timeout=240)
        finally:
            try:self.run(['rm','-f','--',remote,script])
            except Exception:pass
    def import_zip(self,path,progress=None):
        remote,sha=self.upload(path,progress)
        try:return self.controller('import',remote,sha,timeout=1800)
        finally:
            try:self.run(['rm','-f','--',remote])
            except Exception:pass
