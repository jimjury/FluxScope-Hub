"""Authenticated resource server. Deploy behind HTTPS; no inference, no model execution."""
import os,secrets,tempfile,threading,re
from pathlib import Path
from fastapi import FastAPI,HTTPException,Header,Request
from fastapi.responses import FileResponse,HTMLResponse
from catalog_store import read_catalog,ingest_zip,MAX_FILE
ROOT=Path(os.environ.get('FLUXSCOPE_STORE','store')).resolve();ROOT.mkdir(parents=True,exist_ok=True)
READ=os.environ.get('FLUXSCOPE_READ_TOKEN','');ADMIN=os.environ.get('FLUXSCOPE_ADMIN_TOKEN','')
if min(len(READ),len(ADMIN))<24 or READ==ADMIN:raise RuntimeError('Set two distinct random tokens of >=24 characters')
app=FastAPI(title='FluxScope Cloud',docs_url=None,redoc_url=None,openapi_url=None);LOCK=threading.Lock()
def auth(value,admin=False):
    options=[ADMIN] if admin else [READ,ADMIN]
    if not any(secrets.compare_digest(value or '', 'Bearer '+x) for x in options):raise HTTPException(401,'Unauthorized')
@app.get('/',response_class=HTMLResponse)
def home():return Path(__file__).with_name('index.html').read_text(encoding='utf-8')
@app.get('/api/resources')
def resources(authorization:str=Header(default='')):
    auth(authorization);return read_catalog(ROOT)
@app.get('/api/blobs/{sha}')
def blob(sha:str,authorization:str=Header(default='')):
    auth(authorization)
    if not re.fullmatch('[0-9a-f]{64}',sha):raise HTTPException(404)
    # Only expose hashes referenced by catalog records.
    if not any(f['sha256']==sha for group in read_catalog(ROOT).values() for r in group for f in r.get('files',{}).values()):raise HTTPException(404)
    p=ROOT/'blobs'/sha
    if not p.is_file():raise HTTPException(404)
    return FileResponse(p,media_type='application/octet-stream',filename=sha)
@app.post('/api/admin/import')
async def upload(request:Request,authorization:str=Header(default='')):
    auth(authorization,True);n=0
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        p=Path(d)/'private.zip'
        with p.open('wb') as f:
            async for b in request.stream():
                n+=len(b)
                if n>MAX_FILE:raise HTTPException(413,'Archive too large')
                f.write(b)
        import asyncio
        def run():
            with LOCK:return ingest_zip(p,ROOT)
        try:return await asyncio.to_thread(run)
        except Exception as e:raise HTTPException(400,str(e))

@app.post('/api/admin/blob')
async def upload_blob(request:Request,authorization:str=Header(default='')):
    auth(authorization,True);n=0
    with tempfile.TemporaryDirectory(dir=ROOT) as d:
        p=Path(d)/'upload'
        with p.open('wb') as f:
            async for b in request.stream():
                n+=len(b)
                if n>MAX_FILE:raise HTTPException(413,'File too large')
                f.write(b)
        from catalog_store import save_blob
        with p.open('rb') as stream:return save_blob(stream,ROOT)
@app.post('/api/admin/register')
async def register_resource(request:Request,authorization:str=Header(default='')):
    auth(authorization,True);raw=bytearray()
    async for b in request.stream():
        raw.extend(b)
        if len(raw)>1024*1024:raise HTTPException(413,'Metadata too large')
    import json
    from admin_resources import register
    try:
        with LOCK:return register(ROOT,json.loads(raw))
    except Exception as e:raise HTTPException(400,str(e))
