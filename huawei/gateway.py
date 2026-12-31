"""Huawei TLS adapter for Hub 5's shared catalog protocol. Never executes models."""
import argparse, ssl, sys, threading, json, socket, http.client
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from share_vm import ReadServer,index,load_token
class TLSReadServer(ReadServer):
    allow_reuse_address=True
    def __init__(self,addr,token,resources,context,metrics,state=None):
        self.context=context
        self.ota_root=state/'ota-mirror' if state is not None else ROOT/'private'/'ota-mirror'
        self.slots=threading.BoundedSemaphore(4)
        from access_registry import Registry
        access=Registry(state/'runtime/access-control.sqlite3') if state is not None else None
        super().__init__(addr,token,resources,metrics,runtime=None,ota_root=self.ota_root,access=access,ota_channel='huawei',diagnostic_root=(state/'runtime') if state is not None else ROOT)
        if state is not None:
            from remote_compute import RemoteCompute
            self.compute=RemoteCompute(state/'runtime',self.catalog,state/'compute-token.txt',interpreter=ROOT.parents[1]/'compute-venv/bin/python',port=18879)
            self.compute.access=access
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            request.close()
            return
        try:super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise
    def process_request_thread(self,request,address):
        wrapped=None
        try:
            request.settimeout(20)
            wrapped=self.context.wrap_socket(request,server_side=True)
            super().process_request_thread(wrapped,address)
        except (OSError,ssl.SSLError):
            pass
        finally:
            if wrapped is not None:wrapped.close()
            request.close()
            self.slots.release()
def context(cert,key):
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert,key)
    return ctx
def serve(state):
    cfg=json.loads((state/'config.json').read_text())
    host=cfg['bind']
    if host not in ('127.0.0.1','0.0.0.0') or cfg['port']!=8766:raise ValueError('Unexpected listener')
    resources=index(state/'runtime')
    srv=TLSReadServer((host,8766),load_token(state/'read-token.txt'),resources,
        context(state/'tls/leaf/server.pem',state/'tls/leaf/server.key'),state/'metrics/metrics.json',state=state)
    print('FluxScope Huawei: V1.2 gateway (compute opt-in); resource counts:',{k:len(v) for k,v in resources[0].items()},flush=True)
    with srv:srv.serve_forever()
if __name__=='__main__':
    import os
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);a=p.parse_args()
    if (a.state/'compute-token.txt').is_file():
        venv=ROOT.parents[1]/'compute-venv';python=venv/'bin/python'
        if not python.is_file():raise SystemExit('Cloud CPU environment missing; disable or repair through manager')
        if Path(sys.prefix).resolve()!=venv.resolve():os.execv(str(python),[str(python),'-B',str(ROOT/'huawei/gateway.py'),*sys.argv[1:]])
    serve(a.state)
