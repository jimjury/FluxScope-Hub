"""Synthetic regression: no real files or credentials required."""
import sys,tempfile,threading,json,urllib.request,urllib.error,gzip,os
os.environ.update(OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
from share_vm import ReadServer,parquet_variant,canonical as canonical_for_test
with tempfile.TemporaryDirectory() as d:
    root=Path(d);(root/'library').mkdir();src=root/'library'/'sample.csv'
    src.write_text('V,I,T,SOC\n'+'\n'.join(f'{3.5+i/100000:.8f},1,25,{1-i/10000:.8f}' for i in range(5000)))
    import hashlib
    raw=src.read_bytes();original={'name':'sample.csv','size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
    variant=parquet_variant(root,{'id':'test','path':'library/sample.csv','rows':5000},original,prepare=True)
    try:import pyarrow
    except ImportError:assert variant is None
    else:assert variant and variant.is_file() and variant.stat().st_size<len(raw)
    catalog={'models':[{'id':'m','name':'GRU','files':{},'options':{'heavy':'x'*1000}}],'weights':[{'id':'w'+str(i),'name':'Weight '+str(i),'model_id':'m','model_signature':'s','files':{'path':original,'config':original,'scaler':original}} for i in range(756)],'datasets':[{'id':str(i),'kind':'normalized','name':'Dataset '+str(i),'files':{'path':original}} for i in range(19)]}
    srv=ReadServer(('127.0.0.1',0),'test-token',(catalog,{}),root/'metrics.json');threading.Thread(target=srv.serve_forever,daemon=True).start()
    try:
        def get(path,auth=True):
            with urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:'+str(srv.server_port)+path,headers={'Authorization':'Bearer test-token'} if auth else {}),timeout=5) as r:return json.load(r)
        assert get('/health',False)['protocol']=='hub-5'
        assert get('/health',False)['pc_workspace'] and get('/',False)['status']=='ok'
        for path in ('/','/pc.html'):
            req=urllib.request.Request('http://127.0.0.1:'+str(srv.server_port)+path,headers={'Accept':'text/html'})
            with urllib.request.urlopen(req,timeout=5) as resp:
                assert 'text/html' in resp.headers['Content-Type'] and '科研推理工作台' in resp.read().decode()
        with urllib.request.urlopen('http://127.0.0.1:'+str(srv.server_port)+'/pc.js',timeout=5) as resp:assert 'javascript' in resp.headers['Content-Type']
        assert len(get('/api/resources')['datasets'])==19
        bulk=get('/api/resources?group=datasets&view=compact&all=1');assert bulk['bulk'] and len(bulk['items'])==19
        req=urllib.request.Request('http://127.0.0.1:'+str(srv.server_port)+'/api/resources',headers={'Authorization':'Bearer test-token','Accept-Encoding':'gzip'})
        with urllib.request.urlopen(req,timeout=5) as response:
            assert response.headers['Content-Encoding']=='gzip'
            assert len(json.loads(gzip.decompress(response.read()))['datasets'])==19
        page=get('/api/resources?group=datasets&page=2&limit=8&view=compact')
        assert page['page']==2 and len(page['items'])==8 and page['pages']==3 and page['items'][0]['id']=='8'
        assert 'options' not in get('/api/resources?group=models&view=compact')['items'][0]
        assert get('/api/resources?group=datasets&page=3&limit=8')['items'][0]['id']=='16'
        assert get('/api/resources?group=summary')['counts']['datasets']==19
        w=get('/api/resources?group=weights&view=compact&page=1&limit=24');assert len(w['items'])==24 and w['total']==756 and w['pages']==32
        w=get('/api/resources?group=weights&view=compact&page=32&limit=24');assert len(w['items'])==12 and w['items'][-1]['id']=='w755'
        slim=get('/api/resources?group=weights&view=compact&all=1&purpose=select');assert len(slim['items'])==756 and all('files' not in x for x in slim['items'])
        assert len(canonical_for_test(slim))<len(canonical_for_test(get('/api/resources?group=weights&view=compact&all=1')))
        assert get('/api/resources?group=weights&view=compact&page=1&limit=24&q=Weight%20755')['total']==1
        try:get('/api/resources',False)
        except urllib.error.HTTPError as e:assert e.code==401
        else:raise AssertionError('Authorization bypass')
        print('PASS: compact pagination, legacy API, authorization, optional Parquet round-trip')
    finally:srv.shutdown();srv.server_close()
