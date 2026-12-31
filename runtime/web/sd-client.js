/* Offline SHA256 and device transport. No CDN or secure-context dependency. */
(()=>{
'use strict';
const K=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
const rotr=(x,n)=>(x>>>n)|(x<<(32-n));
class SHA256{
 constructor(){this.h=new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);this.buf=new Uint8Array(64);this.used=0;this.bytes=0;}
 block(buf){
  const w=new Uint32Array(64),v=new DataView(buf.buffer,buf.byteOffset,64);
  for(let i=0;i<16;i++)w[i]=v.getUint32(i*4,false);
  for(let i=16;i<64;i++){const a=w[i-15],b=w[i-2];w[i]=(w[i-16]+(rotr(a,7)^rotr(a,18)^(a>>>3))+w[i-7]+(rotr(b,17)^rotr(b,19)^(b>>>10)))>>>0;}
  let [a,b,c,d,e,f,g,h]=this.h;
  for(let i=0;i<64;i++){const t1=(h+(rotr(e,6)^rotr(e,11)^rotr(e,25))+((e&f)^(~e&g))+K[i]+w[i])>>>0;
   const t2=((rotr(a,2)^rotr(a,13)^rotr(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
   h=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b;b=a;a=(t1+t2)>>>0;
  }
  for(const [i,x] of [a,b,c,d,e,f,g,h].entries())this.h[i]=(this.h[i]+x)>>>0;
 }
 update(data){this.bytes+=data.length;let p=0;
  while(p<data.length){const n=Math.min(64-this.used,data.length-p);this.buf.set(data.subarray(p,p+n),this.used);this.used+=n;p+=n;if(this.used===64){this.block(this.buf);this.used=0;}}
  return this;
 }
 hex(){const bits=this.bytes*8;this.buf[this.used++]=128;
  if(this.used>56){this.buf.fill(0,this.used);this.block(this.buf);this.used=0;}
  this.buf.fill(0,this.used,56);const v=new DataView(this.buf.buffer);
  v.setUint32(56,Math.floor(bits/4294967296),false);v.setUint32(60,bits>>>0,false);this.block(this.buf);
  return [...this.h].map(x=>x.toString(16).padStart(8,'0')).join('');
 }
}
const messages={
 SD_EJECTED:'SD 卡已弹出，请点击“重新识别”。',
 SD_NOT_MOUNTED:'SD 卡尚未识别，请点击“重新识别”。',
 SD_UNAVAILABLE:'SD 卡不可用。请检查卡、接线、供电和 FAT16/FAT32 格式。',
 SD_MANIFEST_INVALID_OR_MISSING:'资源目录缺失或无效。请将准备好的 fluxscope 文件夹放到卡根目录。',
 SD_BUSY:'SD 卡正在读写，请稍后重试。',SD_CHANGED:'SD 卡资源已变化，请刷新目录后重新加载。',
 SD_READ:'SD 卡读取失败，请检查卡和接线后重新识别。',SD_RESOURCE_MISSING:'找不到所选资源，请刷新目录。',
 SD_MEMORY:'设备可用内存不足，请结束其他传输后重试。',HUB_BUSY:'设备正在传输、更新或重启，请稍后重试。',
 SD_RESULT_EXISTS:'结果文件名冲突，请重试保存。',SD_WRITE:'SD 卡无法写入，请检查剩余空间和文件系统。',SD_SAVE_INCOMPLETE:'保存未完成，请检查卡和剩余空间后重试。',
 SD_VERIFY:'SD 卡写入校验失败，结果未确认保存。',SD_RESULT_SIZE_OR_HASH:'结果为空、超过 32MiB 或校验信息无效。'
};
async function error(response){const t=await response.text();if(response.status===403&&t.includes('DEVICE_AUTH_REQUIRED'))throw Error('设备会话已过期，请返回设备首页重新登录。');const e=Error(messages[t.trim()]||('设备请求失败（'+response.status+'）'));e.code=t.trim();throw e;}
function validateCatalog(c){
 if(c?.format!=='fluxscope.sd.v1'||!Number.isSafeInteger(c.generation)||!Array.isArray(c.resources)||!c.resources.length||c.resources.length>128)throw Error('不支持的 SD 资源目录');
 const ids=new Set(),paths=new Set();
 for(const r of c.resources){
  if(!/^[A-Za-z0-9_-]{1,64}$/.test(r.id)||ids.has(r.id)||typeof r.path!=='string'||r.path.length>160||r.path.startsWith('/')||r.path.includes('..')||r.path.includes('//')||!/^[A-Za-z0-9_./-]+$/.test(r.path)||paths.has(r.path.toLowerCase())||
     typeof r.name!=='string'||!r.name.trim()||r.name.length>192||!Number.isInteger(r.bytes)||r.bytes<1||r.bytes>32*1024**2||!/^[a-f0-9]{64}$/.test(r.sha256))throw Error('SD 资源声明无效或重复');
  if(r.kind==='dataset'){if(!/\.(csv|tsv)$/i.test(r.path)&&!(/\.json$/i.test(r.path)&&r.metadata?.task_profile==='soh'&&r.metadata?.role==='experiment')||!['raw','normalized'].includes(r.input_kind)||r.bytes>16*1024**2)throw Error('SD 数据需为 16MiB 以内的 CSV/TSV');}
  else if(r.kind==='model'){if(!/\.flux\.json$/i.test(r.path))throw Error('SD 模型需为 .flux.json');}
  else if(r.kind==='scaler'){if(!/\.json$/i.test(r.path)||r.bytes>1024**2)throw Error('归一化参数文件无效');}
  else throw Error('未知 SD 资源类型');
  ids.add(r.id);paths.add(r.path.toLowerCase());
 }
 for(const r of c.resources)if(r.scaler_id&&!c.resources.some(s=>s.id===r.scaler_id&&s.kind==='scaler'))throw Error('模型关联的归一化参数缺失');
 if(c.catalogs!==undefined){
  if(!Array.isArray(c.catalogs)||!c.catalogs.length||c.catalogs.length>64)throw Error('SD 实验目录索引无效');
  const keys=new Set(),files=new Set();
  for(const p of c.catalogs){
   if(!/^[A-Za-z0-9_-]{1,64}$/.test(p.id)||keys.has(p.id)||typeof p.path!=='string'||p.path.length>160||!/^catalogs\/[A-Za-z0-9_./-]+\/manifest\.json$/.test(p.path)||p.path.includes('..')||p.path.includes('//')||files.has(p.path.toLowerCase())||
      !['model','dataset'].includes(p.kind)||typeof p.group!=='string'||p.group.length>192||p.task_profile!==undefined&&(typeof p.task_profile!=='string'||!/^[a-z][a-z0-9_-]{0,47}$/.test(p.task_profile))||!Number.isInteger(p.bytes)||p.bytes<1||p.bytes>65536||!/^[a-f0-9]{64}$/.test(p.sha256))throw Error('SD 实验目录声明无效');
   keys.add(p.id);files.add(p.path.toLowerCase());
  }
 }
 for(const r of c.resources)if(r.metadata!==undefined){
  const m=r.metadata;
  if(!m||typeof m!=='object'||Array.isArray(m)||Object.keys(m).length>20)throw Error('SD 资源分类信息无效');
  for(const [key,value] of Object.entries(m)){
   if(typeof value==='string'&&value.length<=192)continue;
   if(['warmup','target_factor'].includes(key)&&typeof value==='number'&&Number.isFinite(value)&&
      (key!=='warmup'||Number.isSafeInteger(value)&&value>=0))continue;
   throw Error('SD 资源分类信息无效');
  }
 }
 return c;
}
async function hashBlob(blob,signal){const h=new SHA256(),reader=blob.stream().getReader();try{for(;;){signal?.throwIfAborted();const {done,value}=await reader.read();if(done)break;h.update(value);}return h.hex();}finally{reader.releaseLock();}}
function createTransport(nativeFetch){
 const url=path=>new URL('/api/sd/'+path,location.href).href;
 const request=async(path,options={},allowMissing=false)=>{
   let expired=false;
   const timeout=new AbortController(),id=setTimeout(()=>{expired=true;timeout.abort();},30000),signal=options.signal;
  const abort=()=>timeout.abort(signal.reason);signal?.addEventListener('abort',abort,{once:true});
  if(signal?.aborted)abort();
  try{const r=await nativeFetch(url(path),{...options,signal:timeout.signal,cache:'no-store'});if(!r.ok&&!(allowMissing&&r.status===404))await error(r);
   const reader=r.body.getReader(),chunks=[];let count=0;
   try{for(;;){const {done,value}=await reader.read();if(done)break;count+=value.byteLength;if(count>256*1024)throw Error('设备返回的数据超过传输上限');chunks.push(value);}}finally{reader.releaseLock();}
    return new Response(new Blob(chunks),{status:r.status,headers:r.headers});}
   catch(e){if(expired&&!signal?.aborted){const failure=Error('SD 卡响应超时。设备可能仍在结束读取，请稍后刷新目录或弹出。');failure.name='TimeoutError';failure.code='SD_TIMEOUT';throw failure;}throw e;}
  finally{clearTimeout(id);signal?.removeEventListener('abort',abort);}
 };
 return {
  state:async signal=>(await request('status',{signal})).json(),
  catalog:async(signal,page='')=>{
   if(page&&!/^[A-Za-z0-9_-]{1,64}$/.test(page))throw Error('SD 实验目录无效');
   return validateCatalog(await (await request('catalog'+(page?'?catalog='+encodeURIComponent(page):''),{signal})).json());
  },
  action:async(action,signal)=>(await request(action,{method:'POST',signal})).json(),
  async download(meta,generation,signal,progress){
   const chunks=[],h=new SHA256();let offset=0;
   while(offset<meta.bytes){
    signal.throwIfAborted();const end=Math.min(offset+256*1024,meta.bytes)-1;let bytes;
    for(let attempt=0;;attempt++){
     try{
      const r=await request('blob?id='+encodeURIComponent(meta.id)+'&generation='+generation,{headers:{Range:'bytes='+offset+'-'+end},signal});
      if(r.status!==206||r.headers.get('Content-Range')!=='bytes '+offset+'-'+end+'/'+meta.bytes)throw Error('SD 传输范围不匹配，请重新加载');
      bytes=new Uint8Array(await r.arrayBuffer());
      if(bytes.length!==end-offset+1)throw Error('SD 文件传输不完整');
      break;
      }catch(e){if(signal.aborted||attempt>=2||!['TypeError','AbortError','TimeoutError'].includes(e.name))throw e;await new Promise(r=>setTimeout(r,250*(attempt+1)));}
    }
    h.update(bytes);chunks.push(bytes);offset+=bytes.length;progress(offset,meta.bytes);
   }
   if(h.hex()!==meta.sha256)throw Error('文件校验失败：'+meta.name+'。请重新准备 SD 资源。');
   return new Blob(chunks);
  },
  async save(blob,signal,progress){
   if(!blob.size||blob.size>32*1024**2)throw Error('结果超过 32MiB，请使用电脑导出');
   const hash=await hashBlob(blob,signal);
   const check=async()=>{const response=await request('results?id='+hash,{signal},true);if(response.status===404)return null;const saved=await response.json();if(!saved.ok||saved.sha256!==hash||saved.bytes!==blob.size||saved.path!=='/fluxscope/results/save-'+hash+'.zip')throw Error('设备保存回执与当前结果不符');return saved;};
   const previous=await check();if(previous)return previous;
   return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();xhr.open('POST',url('results'));xhr.timeout=900000;
    xhr.setRequestHeader('Content-Type','application/zip');xhr.setRequestHeader('X-Content-SHA256',hash);xhr.setRequestHeader('X-Save-ID',hash);
    const abort=()=>xhr.abort();signal.addEventListener('abort',abort,{once:true});
    const clean=()=>signal.removeEventListener('abort',abort);
    xhr.upload.onprogress=e=>{if(e.lengthComputable)progress(e.loaded,e.total);};
    xhr.onload=async()=>{clean();try{if(xhr.status<200||xhr.status>=300)await error(new Response(xhr.responseText,{status:xhr.status||503}));const result=JSON.parse(xhr.responseText);
      if(!result.ok||result.sha256!==hash||result.bytes!==blob.size||!/^\/fluxscope\/results\/(?:run-[0-9]+-[a-f0-9]{8}|save-[a-f0-9]{64})\.zip$/.test(result.path))throw Error('设备未确认完整保存');resolve(result);
     }catch(e){reject(e);}};
    xhr.onerror=xhr.ontimeout=async()=>{clean();try{const saved=await check();if(saved){resolve(saved);return;}}catch{}reject(Error('保存连接中断，结果状态未确认。请保留结果后重试。'));};
    xhr.onabort=()=>{clean();reject(new DOMException('已取消保存','AbortError'));};
    if(signal.aborted){clean();reject(new DOMException('已取消保存','AbortError'));return;}xhr.send(blob);
   });
  }
 };
}

async function zipBundle(entries){
 const encoder=new TextEncoder(),parts=[],central=[];let offset=0;
 const crcTable=Uint32Array.from({length:256},(_,i)=>{let c=i;for(let j=0;j<8;j++)c=(c>>>1)^((c&1)?0xedb88320:0);return c>>>0;});
 for(const entry of entries){
  const name=encoder.encode(entry.name),blob=entry.blob;
  if(!/^[A-Za-z0-9_.-]+$/.test(entry.name)||blob.size>32*1024**2)throw Error('结果文件无效或过大');
  let crc=0xffffffff;const reader=blob.stream().getReader();
  try{for(;;){const {done,value}=await reader.read();if(done)break;for(const b of value)crc=(crc>>>8)^crcTable[(crc^b)&255];}}finally{reader.releaseLock();}
  crc=(crc^0xffffffff)>>>0;
  const local=new Uint8Array(30+name.length),v=new DataView(local.buffer);
  v.setUint32(0,0x04034b50,true);v.setUint16(4,20,true);v.setUint16(12,33,true);
  v.setUint32(14,crc,true);v.setUint32(18,blob.size,true);v.setUint32(22,blob.size,true);v.setUint16(26,name.length,true);local.set(name,30);
  const item=new Uint8Array(46+name.length),c=new DataView(item.buffer);
  c.setUint32(0,0x02014b50,true);c.setUint16(4,20,true);c.setUint16(6,20,true);c.setUint16(14,33,true);
  c.setUint32(16,crc,true);c.setUint32(20,blob.size,true);c.setUint32(24,blob.size,true);c.setUint16(28,name.length,true);c.setUint32(42,offset,true);item.set(name,46);
  parts.push(local,blob);central.push(item);offset+=local.length+blob.size;
 }
 const size=central.reduce((n,b)=>n+b.length,0),end=new Uint8Array(22),e=new DataView(end.buffer);
 e.setUint32(0,0x06054b50,true);e.setUint16(8,entries.length,true);e.setUint16(10,entries.length,true);e.setUint32(12,size,true);e.setUint32(16,offset,true);
 return new Blob([...parts,...central,end],{type:'application/zip'});
}

window.FluxSD={SHA256,hashBlob,validateCatalog,createTransport,zipBundle,hashSource:()=> 'const K='+JSON.stringify(K)+';const rotr='+rotr.toString()+';'+SHA256.toString()};
})();
