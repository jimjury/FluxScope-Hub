"""Access administration over host-key-pinned SSH; never a public HTTP endpoint."""
import base64,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'runtime')]
from access_registry import Registry

def dispatch(state,body):
    if not isinstance(body,dict) or set(body)-{'method','args','kwargs'}:raise ValueError('ACCESS_RPC_INVALID')
    method=body.get('method');args=body.get('args',[]);kwargs=body.get('kwargs',{})
    if not isinstance(args,list) or not isinstance(kwargs,dict):raise ValueError('ACCESS_RPC_INVALID')
    registry=Registry(state/'runtime/access-control.sqlite3')
    if method=='compatibility':
        snapshot=registry.snapshot()
        return {'state_schema':1,'access_protocol':1,'required':bool(snapshot['clients']) or any(snapshot['strict'].values())}
    if method=='read_snapshot':
        import ssl,socket,http.client
        from app import service_identity as identity
        supported=False
        try:
            cfg=json.loads((state/'config.json').read_text())
            ctx=ssl.create_default_context(cafile=str(state/'tls/ca.pem'))
            with socket.create_connection(('127.0.0.1',8766),timeout=3) as raw,ctx.wrap_socket(raw,server_hostname=cfg['ip']) as tls:
                tls.sendall(('GET /health HTTP/1.1\r\nHost: '+cfg['ip']+'\r\nConnection: close\r\n\r\n').encode('ascii'))
                response=http.client.HTTPResponse(tls);response.begin();health=json.loads(response.read(65536))
                supported=health.get('access_protocol')==1 and identity.compare(ROOT,'resource',{'status':response.status,'body':health})=='CURRENT'
        except (OSError,ValueError,http.client.HTTPException):pass
        return [registry.snapshot(),supported]
    if method in ('snapshot','invite','approve','change','set_policy'):
        return getattr(registry,method)(*args,**kwargs)
    if method=='task':
        cid,path,payload=args
        from remote_compute import RemoteCompute
        from app import service_identity as identity
        compute=RemoteCompute(state/'runtime',{},state/'compute-token.txt',port=18879)
        health=compute.local('/health')
        if identity.compare(ROOT,'inference',{'status':200,'body':health})!='CURRENT':raise ValueError('INFERENCE_IDENTITY_MISMATCH')
        if path=='/health':return health
        if path=='/api/bootstrap':return {'token':'ssh-local'}
        rid=payload.get('id') if path=='/api/control' and isinstance(payload,dict) else path.removeprefix('/api/run?id=')
        if not isinstance(rid,str) or not re.fullmatch(r'RUN_[A-Za-z0-9_-]{1,160}',rid):raise ValueError('ACCESS_JOB_INVALID')
        if not any(x['client']==cid and x['run']==rid for x in registry.snapshot()['jobs']):raise ValueError('ACCESS_JOB_OWNER')
        if path=='/api/run?id='+rid and payload is None:return compute.local(path)
        if path=='/api/control' and payload=={'id':rid,'stop':True}:
            boot=compute.local('/api/bootstrap');return compute.local(path,payload,boot['token'])
        raise ValueError('ACCESS_TASK_ROUTE')
    raise ValueError('ACCESS_RPC_METHOD')

def main():
    if len(sys.argv)!=3 or len(sys.argv[2])>65536:raise ValueError('ACCESS_RPC_SIZE')
    state=Path(sys.argv[1]);request=json.loads(base64.b64decode(sys.argv[2],validate=True))
    result=dispatch(state,request)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))

if __name__=='__main__':main()
