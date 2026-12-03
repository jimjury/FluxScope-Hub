"""Lossless transport size regression; synthetic 13788-point trace, no hardware timing claims."""
import gzip,json,math,random
rng=random.Random(7)
rows=[]
for i in range(13788):
    p=100-i/137.88+math.sin(i/43)*.2;t=100-i/137.88
    rows.append({'row':i,'time':i,'axis_x':i,'prediction':p,'truth':t,'error':p-t,'is_scored':i>=31,'rmse':.2,'mae':.1,'scored':max(0,i-30),'inference_ms':.1+rng.random()*.01,'memory_MiB':32,'memory_peak_MiB':33,'features':[rng.random() for _ in range(3)],'outputs':{'prediction':{'prediction':p,'truth':t,'error':p-t}}})
def encode(x):return json.dumps(x,separators=(',',':'),allow_nan=False).encode()
for size in (128,512,2048):
    plain=compact=0;plain_gz=compact_gz=0
    for i in range(0,len(rows),size):
        block=rows[i:i+size];keys=list(block[0])
        packed={'keys':keys,'rows':[[sum(1<<j for j,k in enumerate(keys) if k in p),*[p.get(k) for k in keys]] for p in block]}
        restored=[{k:r[j+1] for j,k in enumerate(keys) if r[0]&(1<<j)} for r in packed['rows']]
        assert restored==block
        a,b=encode(block),encode(packed);plain+=len(a);compact+=len(b);plain_gz+=len(gzip.compress(a,compresslevel=5,mtime=0));compact_gz+=len(gzip.compress(b,compresslevel=5,mtime=0))
    assert compact<plain
    print(json.dumps({'points':len(rows),'page_size':size,'json_bytes':plain,'compact_bytes':compact,'json_gzip_bytes':plain_gz,'compact_gzip_bytes':compact_gz}))
