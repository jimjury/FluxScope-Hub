"""Production transport over real HTTP with a committed write/lost response; no physical card claim."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
import hashlib,json,socket,os
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
state={'posts':0,'queries':0,'saved':None,'bad':False,'reject':False}
class Handler(BaseHTTPRequestHandler):
    def send(self,code,body):
        raw=body if isinstance(body,bytes) else json.dumps(body).encode();self.send_response(code);self.send_header('Content-Type','application/javascript; charset=utf-8' if self.path=='/sd-client.js' else 'text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
    def do_GET(self):
        q=urlsplit(self.path)
        if q.path=='/sd-client.js':return self.send(200,(ROOT/'runtime/site/sd-client.js').read_bytes())
        if q.path=='/api/sd/results':
            state['queries']+=1
            if state['reject']:return self.send(403,b'DEVICE_AUTH_REQUIRED')
            saved=state['saved']
            if not saved or parse_qs(q.query).get('id')!=[saved['sha256']]:return self.send(404,b'SD_RESULT_NOT_FOUND')
            return self.send(200,{**saved,'bytes':0} if state['bad'] else saved)
        return self.send(200,b'<!doctype html><script src="/sd-client.js"></script>')
    def do_POST(self):
        state['posts']+=1;raw=self.rfile.read(int(self.headers['Content-Length']));digest=hashlib.sha256(raw).hexdigest()
        assert digest==self.headers['X-Save-ID']==self.headers['X-Content-SHA256']
        state['saved']={'ok':True,'save_id':digest,'sha256':digest,'bytes':len(raw),'path':'/fluxscope/results/save-'+digest+'.zip'}
        # Simulate actual commit followed by a lost response, without accepting another write.
        self.connection.shutdown(socket.SHUT_RDWR);self.connection.close();self.close_connection=True
    def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
try:
    with sync_playwright() as pw:
        for engine in os.environ.get('FLUX_SD_RECEIPT_BROWSERS','chromium').split(','):
            state.update(posts=0,queries=0,saved=None,bad=False,reject=False)
            browser=getattr(pw,engine).launch();page=browser.new_page();page.goto('http://127.0.0.1:'+str(server.server_port));page.wait_for_function('!!window.FluxSD')
            expression='''async()=>{const transport=FluxSD.createTransport(fetch.bind(window));return await transport.save(new Blob(['exact original result']),new AbortController().signal,()=>{});}'''
            saved=page.evaluate(expression);assert saved==state['saved'] and state['posts']==1 and state['queries']>=2
            assert page.evaluate(expression)==saved and state['posts']==1
            state['bad']=True
            outcome=page.evaluate('''async()=>{try{const t=FluxSD.createTransport(fetch.bind(window));await t.save(new Blob(['exact original result']),new AbortController().signal,()=>{});return false}catch(e){return e.message.includes('回执')}}''');assert outcome and state['posts']==1
            state.update(bad=False,reject=True)
            assert page.evaluate('''async()=>{try{const t=FluxSD.createTransport(fetch.bind(window));await t.save(new Blob(['exact original result']),new AbortController().signal,()=>{});return false}catch(e){return e.message.includes('会话已过期')}}''') and state['posts']==1
            browser.close();print('PASS '+engine+': committed-write lost-response recovery, repeated save no upload, mismatched receipt/auth fail closed',flush=True)
finally:server.shutdown();server.server_close()
