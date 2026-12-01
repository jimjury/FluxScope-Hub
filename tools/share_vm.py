"""Read-only resource endpoint for Funnel. No admin, filesystem listing or model execution."""
import argparse, hashlib, json, os, re, secrets, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'cloud'))
from catalog_store import ROLES,FIELDS,signature,digest,sanitized,canonical,MAX_FILE
RUNTIME=ROOT/'runtime'
TOKEN_PATH=ROOT/'private'/'read-token.txt'

def file_digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def index(runtime):
    runtime=Path(runtime).resolve();lib=(runtime/'library').resolve()
    raw=json.loads((runtime/'config/catalog.json').read_text(encoding='utf-8-sig'))
    result={k:[] for k in ROLES.values()};blobs={};models={};memo={}
    def asset(rel,expected=None):
        p=(runtime/rel).resolve()
        if lib not in p.parents or not p.is_file() or p.stat().st_size>MAX_FILE:raise ValueError('Invalid registered library file: '+str(rel))
        if p not in memo:memo[p]={'sha256':file_digest(p),'size':p.stat().st_size,'name':p.name}
        f=memo[p]
        if expected and f['sha256']!=expected:raise ValueError('Registered weight hash mismatch')
        blobs[f['sha256']]=(p,f['size'],p.stat().st_mtime_ns);return f
    for role,group in ROLES.items():
        for old in raw.get(group,[]):
            # Do not re-share transient mixtures or downloaded resources by default.
            if old.get('hub_origin')=='cloud' or old.get('hub_sources'):continue
            if role=='weight' and old['model_id'] not in models:continue
            row=sanitized(old);row['files']={}
            for k in FIELDS[role]:
                if row.get(k):row['files'][k]=asset(row[k],row.get('sha256') if role=='weight' and k=='path' else None)
                row.pop(k,None)
            if role=='model':row['signature']=signature(row);models[old['id']]=row
            if role=='weight':row['model_signature']=models[old['model_id']]['signature']
            row['original_id']=old['id'];row['id']=digest(row);row['version']=row['id'][:12];result[group].append(row)
    return result,blobs

def load_token(path=TOKEN_PATH):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        try:
            with path.open('x',encoding='ascii') as f:f.write(secrets.token_urlsafe(32))
            if os.name!='nt':path.chmod(0o600)
        except FileExistsError:pass
    token=path.read_text(encoding='ascii').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}',token):raise ValueError('Invalid private read token')
    return token

class ReadServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,addr,token,resource_index):
        self.token=token;self.catalog,self.blobs=resource_index
        self.payload=canonical(self.catalog)
        super().__init__(addr,ReadHandler)

class ReadHandler(BaseHTTPRequestHandler):
    def log_message(self,fmt,*args):pass # Do not log credentials or remote paths.
    def reply(self,status,data,kind='application/json'):
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path in ('/','/health'):return self.reply(200,canonical({'service':'FluxScope resource gateway','status':'ok','protocol':'hub-3','paged':True}))
        if not secrets.compare_digest(self.headers.get('Authorization',''),'Bearer '+self.server.token):return self.reply(401,b'{"error":"Unauthorized"}')
        u=urlsplit(self.path)
        if u.path=='/api/resources':
            if not u.query:return self.reply(200,self.server.payload) # legacy local clients
            q=parse_qs(u.query);group=q.get('group',['summary'])[0]
            counts={k:len(v) for k,v in self.server.catalog.items()}
            if group=='summary':return self.reply(200,canonical({'counts':counts,'paged':True}))
            if group not in self.server.catalog:return self.reply(400,b'{"error":"Invalid group"}')
            try:page=max(1,int(q.get('page',['1'])[0]));limit=max(1,min(30,int(q.get('limit',['15'])[0])))
            except (ValueError,OverflowError):return self.reply(400,b'{"error":"Invalid page"}')
            term=q.get('q',[''])[0].casefold()[:100]
            rows=[r for r in self.server.catalog[group] if not term or term in ' '.join(str(r.get(k,'')) for k in ('name','original_id','collection','temperature','condition')).casefold()]
            pages=max(1,(len(rows)+limit-1)//limit);page=min(page,pages)
            items=rows[(page-1)*limit:page*limit]
            if q.get('view',[''])[0]=='compact':
                keys=('id','original_id','name','collection','temperature','condition','mode','data_kind','files','version')
                items=[{k:r[k] for k in keys if k in r} for r in items]
            return self.reply(200,canonical({'group':group,'items':items,'total':len(rows),'page':page,'pages':pages,'counts':counts,'paged':True,'protocol':'hub-3'}))
        m=re.fullmatch(r'/api/blobs/([a-f0-9]{64})',self.path)
        if not m or m[1] not in self.server.blobs:return self.reply(404,b'{"error":"Not found"}')
        p,size,mtime=self.server.blobs[m[1]]
        try:
            f=p.open('rb');st=os.fstat(f.fileno())
            if st.st_size!=size or st.st_mtime_ns!=mtime:f.close();return self.reply(409,b'{"error":"Resource changed; restart share service"}')
        except OSError:return self.reply(404,b'{"error":"Resource unavailable"}')
        with f:
            self.send_response(200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(size));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
            try:shutil.copyfileobj(f,self.wfile,65536)
            except (BrokenPipeError,ConnectionResetError):pass
    def do_POST(self):return self.reply(405,b'{"error":"Read only"}')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--port',type=int,default=8766);ap.add_argument('--runtime',type=Path,default=RUNTIME);a=ap.parse_args()
    srv=ReadServer(('127.0.0.1',a.port),load_token(),index(a.runtime))
    print('Resource service:',{k:len(v) for k,v in srv.catalog.items()},flush=True)
    print('http://127.0.0.1:'+str(a.port),flush=True)
    print('Read token saved in private/read-token.txt. Do not publish.',flush=True)
    try:srv.serve_forever()
    except KeyboardInterrupt:pass
    finally:srv.server_close()
if __name__=='__main__':main()
