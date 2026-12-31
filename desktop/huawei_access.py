"""Adapter for the shared access panel. Credentials remain in SSH memory only."""
import base64,json
import huawei_client as H

class RemoteRegistry:
    def __init__(self,settings):self.settings=dict(settings)
    def call(self,method,*args,**kwargs):
        payload=base64.b64encode(json.dumps({'method':method,'args':args,'kwargs':kwargs},ensure_ascii=False,allow_nan=False).encode()).decode('ascii')
        s=self.settings
        with H.SSH(s['host'],s['port'],s['fingerprints'],s['password'],s['key']) as ssh:
            return json.loads(ssh.controller('access',payload,timeout=45))
    def __getattr__(self,name):
        if name not in ('snapshot','invite','approve','change','set_policy'):raise AttributeError(name)
        return lambda *args,**kwargs:self.call(name,*args,**kwargs)
    def task_request(self,cid,path,payload=None):return self.call('task',cid,path,payload)
    def read_snapshot(self):return self.call('read_snapshot')
