const {test}=require('node:test'),assert=require('node:assert/strict'),cp=require('node:child_process'),readline=require('node:readline'),path=require('node:path'),fs=require('node:fs');
const {Client,Transport}=require('../src/core/client');
test('MINI-03/04/05/06 real isolated ReadServer and Registry: health, pending, single grant, resource, forbidden, block',async()=>{
 const root=process.env.FLUXSCOPE_SOURCE_ROOT;if(!root)throw Error('Set FLUXSCOPE_SOURCE_ROOT to checkout root');fs.mkdirSync(path.join(__dirname,'../artifacts'),{recursive:true});
 const child=cp.spawn(process.env.MINI_PYTHON||'python',[path.join(__dirname,'gateway_fixture.py'),root],{stdio:['pipe','pipe','pipe'],env:{...process.env,PYTHONIOENCODING:'utf-8',OMP_NUM_THREADS:'1',OPENBLAS_NUM_THREADS:'1',MKL_NUM_THREADS:'1'}});
 const queue=[],waiters=[];readline.createInterface({input:child.stdout}).on('line',s=>{const v=JSON.parse(s);waiters.length?waiters.shift()(v):queue.push(v);});
 let stderr='';child.stderr.on('data',b=>stderr+=b.toString());
 const line=()=>queue.length?Promise.resolve(queue.shift()):new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Fixture response timeout: '+stderr.slice(-800))),15000);waiters.push(v=>{clearTimeout(timer);resolve(v);});});
 const control=async action=>{child.stdin.write(JSON.stringify({action})+'\n');return line();};
 try{
  const ready=await line(),calls=[];
  // Deliberate TEST TRANSPORT maps a fixed HTTPS test origin to this one loopback fixture.
  // This does not test real TLS, WeChat legal domains, redirects or wx.request.
  const api={request(o){assert.ok(o.url.startsWith('https://integration.example.test/'));calls.push({url:o.url,action:o.data?.action});const abort=new AbortController();fetch('http://127.0.0.1:'+ready.port+o.url.slice('https://integration.example.test'.length),{method:o.method,headers:o.header,body:o.data?JSON.stringify(o.data):undefined,signal:abort.signal,redirect:'error'}).then(async r=>o.success({statusCode:r.status,data:await r.json(),header:{}})).catch(()=>o.fail({}));return{abort:()=>abort.abort()};}};
  const c=new Client(new Transport(api,5000));await c.connectServer('https://integration.example.test');assert.ok(c.identity.project);await c.pair(ready.invitation,'Android 合成测试',true);assert.deepEqual(await c.claimPair(),{approved:false});await control('approve');assert.deepEqual(await c.claimPair(),{approved:true});assert.ok(c.resource.startsWith('fsr_'));assert.equal(c.compute,'');
  const catalog=await c.catalog('models');assert.equal(catalog.items[0].name,'通用多目标模型 · 合成测试');assert.equal(catalog.items[0].id,'m-1');await assert.rejects(c.jobs('history','0'.repeat(32),{offset:0}),/推理授权/);assert.ok(calls.every(i=>!i.url.includes('fsr_')));await control('block');await assert.rejects(c.catalog('models'),/403/);
 }finally{child.stdin.end(JSON.stringify({action:'stop'})+'\n');await new Promise(resolve=>{if(child.exitCode!==null)return resolve();const timer=setTimeout(()=>{child.kill();resolve();},5000);child.once('exit',()=>{clearTimeout(timer);resolve();});});}
});
