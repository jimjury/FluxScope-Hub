import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import vm from 'node:vm';
const window={},location={href:'http://device.test/fluxscope/'};
vm.runInNewContext(fs.readFileSync('runtime/site/sd-client.js','utf8'),{window,location,Uint32Array,Uint8Array,DataView,Blob,Response,AbortController,DOMException,setTimeout,clearTimeout,URL,TextEncoder});
const {SHA256,validateCatalog,createTransport}=window.FluxSD;
const sha=x=>crypto.createHash('sha256').update(x).digest('hex');
for(const length of [0,1,3,55,56,63,64,65,127,128,1000000]){
 const data=Buffer.alloc(length,97),h=new SHA256();
 for(let i=0;i<length;i+=37)h.update(data.subarray(i,i+37));
 assert.equal(h.hex(),sha(data));
}
const bytes=Buffer.alloc(700000,120),meta={id:'data',name:'序列.csv',path:'datasets/data.csv',kind:'dataset',input_kind:'normalized',bytes:bytes.length,sha256:sha(bytes)};
const catalog={format:'fluxscope.sd.v1',generation:7,resources:[meta]};
validateCatalog(catalog);
const page={id:'p001',kind:'model',group:'LG',path:'catalogs/p001/manifest.json',bytes:100,sha256:'a'.repeat(64)};
validateCatalog({...catalog,catalogs:[page]});
for(const changed of [{path:'../manifest.json'},{path:'catalogs/../manifest.json'},{bytes:65537},{kind:'script'},{id:'x&other=1'}]){
 assert.throws(()=>validateCatalog({...catalog,catalogs:[{...page,...changed}]}));
}
assert.throws(()=>validateCatalog({...catalog,catalogs:[page,page]}));
assert.throws(()=>validateCatalog({...catalog,resources:[{...meta,metadata:{target_factor:Infinity}}]}));
const indexed=createTransport(async url=>{
 assert.equal(url,'http://device.test/api/sd/catalog?catalog=p001');
 return new Response(JSON.stringify(catalog));
});
await indexed.catalog(undefined,'p001');
await assert.rejects(()=>indexed.catalog(undefined,'../secret'));
for(const changed of [{path:'../secret.csv'},{id:'x/y'},{bytes:Infinity},{sha256:'x'},{input_kind:'other'}]){
 assert.throws(()=>validateCatalog({...catalog,resources:[{...meta,...changed}]}));
}
assert.throws(()=>validateCatalog({...catalog,resources:[meta,meta]}));
let requests=0;
const transport=createTransport(async(url,options)=>{
 assert(url.startsWith('http://device.test/api/sd/blob?'));
 assert(!url.startsWith('/api/'));requests++;
 const [start,end]=options.headers.Range.slice(6).split('-').map(Number);
 return new Response(bytes.subarray(start,end+1),{status:206,headers:{'Content-Range':'bytes '+start+'-'+end+'/'+bytes.length}});
});
const result=await transport.download(meta,7,new AbortController().signal,()=>{});
assert.equal(requests,3);assert.equal(sha(Buffer.from(await result.arrayBuffer())),meta.sha256);
await assert.rejects(()=>transport.download({...meta,sha256:'0'.repeat(64)},7,new AbortController().signal,()=>{}),/校验失败/);
const truncated=createTransport(async()=>new Response('x',{status:206,headers:{'Content-Range':'bytes 0-262143/'+bytes.length}}));
await assert.rejects(()=>truncated.download(meta,7,new AbortController().signal,()=>{}),/不完整/);
const stale=createTransport(async()=>new Response('SD_CHANGED',{status:409}));
await assert.rejects(()=>stale.download(meta,7,new AbortController().signal,()=>{}),/变化/);
const aborted=new AbortController();aborted.abort();
await assert.rejects(()=>transport.download(meta,7,aborted.signal,()=>{}),{name:'AbortError'});
console.log('PASS offline SHA256 boundaries/fragment vectors; manifest rejection; ranges; hash/truncation/change/cancel');

const zip=await window.FluxSD.zipBundle([{name:'predictions.csv',blob:new Blob(['abc'])}]);
const zipBytes=new Uint8Array(await zip.arrayBuffer()),zipView=new DataView(zipBytes.buffer);
assert.equal(zipView.getUint32(0,true),0x04034b50);
assert.equal(zipView.getUint32(14,true),0x352441c2);
assert.equal(zipView.getUint32(zipBytes.length-22,true),0x06054b50);
console.log('PASS standard ZIP store headers and known CRC32');

// Exercise actual transport deadlines at all network stages without waiting 30s.
for(const phase of ['headers','body','error-body'])for(const cancelByUser of [false,true]){
 let deadline,cleared=0;
 const scope={window:{},location,Uint32Array,Uint8Array,DataView,Blob,Response,AbortController,DOMException,URL,TextEncoder,
  setTimeout(fn,ms){assert.equal(ms,30000);deadline=fn;return 1;},clearTimeout(){cleared++;}};
 vm.runInNewContext(fs.readFileSync('runtime/site/sd-client.js','utf8'),scope);
 const caller=new AbortController();
 const stalled=scope.window.FluxSD.createTransport(async(url,{signal})=>{
  if(phase==='headers')return new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(signal.reason),{once:true}));
  return new Response(new ReadableStream({start(controller){signal.addEventListener('abort',()=>controller.error(signal.reason),{once:true});}}),{status:phase==='error-body'?503:200});
 });
 const pending=stalled.catalog(caller.signal);
 await Promise.resolve();
 if(cancelByUser)caller.abort();else deadline();
 await assert.rejects(pending,e=>cancelByUser?e.name==='AbortError'&&e.code!=='SD_TIMEOUT':e.name==='TimeoutError'&&e.code==='SD_TIMEOUT');
 assert.equal(cleared,1);
}
console.log('PASS request header/body/error-body deadlines distinguish user cancel and release timers');
