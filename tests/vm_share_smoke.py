"""Test the VM read-only service with the user's archive, without writing to the real workspace."""
import hashlib,json,shutil,sys,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import import_local_archive,share_vm

def main(archive):
    with tempfile.TemporaryDirectory() as d:
        runtime=Path(d)/'runtime';(runtime/'config').mkdir(parents=True)
        shutil.copyfile(ROOT/'runtime/config/catalog.json',runtime/'config/catalog.json')
        import_local_archive.ROOT=runtime;import_local_archive.main(archive)
        cat,blobs=share_vm.index(runtime)
        token='smoke-test-token-0123456789abcdef';srv=share_vm.ReadServer(('127.0.0.1',0),token,(cat,blobs));threading.Thread(target=srv.serve_forever,daemon=True).start()
        base='http://127.0.0.1:'+str(srv.server_port);op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def get(path,auth=False,method='GET'):
            try:
                with op.open(urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token} if auth else {},method=method),timeout=5) as r:return r.status,r.read()
            except urllib.error.HTTPError as e:return e.code,e.read()
        try:
            assert get('/health')[0]==200
            assert get('/api/resources')[0]==401
            assert get('/api/resources',True)[0]==200
            assert get('/api/admin/import',True,'POST')[0]==405
            assert get('/api/blobs/'+'0'*64,True)[0]==404
            assert get('/runtime/config/catalog.json',True)[0]==404
            sample=next(iter(blobs));code,data=get('/api/blobs/'+sample,True)
            assert code==200 and hashlib.sha256(data).hexdigest()==sample
            assert len(data)==blobs[sample][1]
            result={'status':'PASS','catalog':{k:len(v) for k,v in cat.items()},'unique_blobs':len(blobs),'unauthorized':401,'admin_post':405,'unknown_blob':404,'sample_download_sha256_verified':True,'boundary':'VM HTTP service on loopback; no real Funnel or physical USB test'}
            print(json.dumps(result,ensure_ascii=False));return result
        finally:srv.shutdown();srv.server_close()
if __name__=='__main__':main(sys.argv[1])
