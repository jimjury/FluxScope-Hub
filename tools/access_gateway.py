"""Gateway adapter. Public pairing is invitation-only; no public administration."""
import json
import socket
import sqlite3
import threading
import time
from urllib.parse import urlsplit
from access_registry import AccessError


class GatewayAccess:
    def access_denied(self,scope,actor=None):
        if not self.server.access or getattr(self,'access_request',None):return
        try:
            self.access_request=self.server.access.begin(actor,scope,self.client_address[0],self.headers.get('User-Agent',''),
                                                        'denied',self.headers.get('X-Forwarded-For',''),self.client_address[1])
        except (AccessError,sqlite3.Error,OSError):pass

    def access_start(self, actor, scope):
        if not self.server.access or getattr(self,'access_request',None):return
        actor=actor or {'legacy':True,'id':None,'client':None,'scope':scope,'version':0}
        self.access_actor=actor
        self.access_request=self.server.access.begin(actor,scope,self.client_address[0],self.headers.get('User-Agent',''),
                                                    'resource' if scope=='resource' else 'compute',self.headers.get('X-Forwarded-For',''),self.client_address[1])
        self.access_last=time.monotonic();self.access_bytes=0
        if actor:
            self.server.access.validate(actor)
            with self.server.access_lock:self.server.access_streams[self.access_request]=(actor,self.connection)

    def access_finish(self):
        rid=getattr(self,'access_request',None)
        if rid:
            with self.server.access_lock:self.server.access_streams.pop(rid,None)
            try:self.server.access.touch(rid,size=getattr(self,'metric_bytes',0),ended=True,status=getattr(self,'metric_status',0))
            except (sqlite3.Error,OSError):pass  # Authorization still fails closed; existing diagnostics report the HTTP outcome.
            self.access_request=None

    def access_check_stream(self):
        actor=getattr(self,'access_actor',None)
        if actor:self.server.access.validate(actor)
        rid=getattr(self,'access_request',None)
        if rid and time.monotonic()-self.access_last>=5:
            self.server.access.touch(rid)
            self.access_last=time.monotonic()

    def resource_authorized(self, observe=True):
        import secrets
        token=self.headers.get('Authorization','')
        token=token[7:] if token.startswith('Bearer ') else ''
        actor=None
        try:
            if self.server.access:
                actor=self.server.access.authenticate(token,'resource')
            if actor is None and (not secrets.compare_digest(token,self.server.token) or
                                   (self.server.access and self.server.access.strict('resource'))):
                raise AccessError('ACCESS_UNAUTHORIZED',401)
            self.resource_actor=actor
            if observe:self.access_start(actor,'resource')
            return True
        except (AccessError,sqlite3.Error,OSError) as e:
            self.access_denied('resource',getattr(e,'actor',None))
            status=e.status if isinstance(e,AccessError) else 503
            code=e.code if isinstance(e,AccessError) else 'ACCESS_STORE_UNAVAILABLE'
            self.reply(status,json.dumps({'error':code}).encode());return False

    def access_pairing(self):
        if not self.server.access:return self.reply(503,b'{"error":"ACCESS_UNAVAILABLE"}')
        try:
            if self.headers.get('Content-Type','').split(';')[0]!='application/json':raise AccessError('ACCESS_JSON_REQUIRED',415)
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=4096:raise AccessError('ACCESS_BODY_INVALID',400)
            self.connection.settimeout(10)
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict):raise AccessError('ACCESS_BODY_INVALID',400)
            if body.get('action')=='request':
                data=self.server.access.pair(body.get('invitation'),body.get('name'),self.client_address[0],self.headers.get('User-Agent',''))
            elif body.get('action')=='claim':data=self.server.access.claim(body.get('pairing'),body.get('claim_secret'))
            else:raise AccessError('ACCESS_ACTION_INVALID',400)
            return self.reply(200,json.dumps(data).encode())
        except AccessError as e:return self.reply(e.status,json.dumps({'error':e.code}).encode())
        except (TypeError,ValueError):return self.reply(400,b'{"error":"ACCESS_BODY_INVALID"}')
        except (sqlite3.Error,OSError):return self.reply(503,b'{"error":"ACCESS_STORE_UNAVAILABLE"}')


def attach(server,registry):
    server.access=registry;server.access_lock=threading.Lock();server.access_streams={};server.access_closed=threading.Event()
    if not registry:return
    def watch():
        while not server.access_closed.wait(.5):
            with server.access_lock:streams=list(server.access_streams.items())
            for rid,(actor,connection) in streams:
                try:
                    registry.validate(actor)
                    if actor['scope']=='compute' and server.compute and not server.compute.enabled():raise AccessError('COMPUTE_DISABLED')
                except (AccessError,sqlite3.Error,OSError):
                    try:connection.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
                    with server.access_lock:server.access_streams.pop(rid,None)
    server.access_thread=threading.Thread(target=watch,daemon=True);server.access_thread.start()
