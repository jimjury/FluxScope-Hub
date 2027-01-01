'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {Client,Transport,deviceOrigin,serverOrigin,scanOrigin}=require('../src/core/client');
const {demoWx}=require('../src/core/fixtures');
const jid='a'.repeat(32), health={access_protocol:1,identity:{component:'resource',project:'project-a',revision:'rev-1'}};
function setup(handler){const calls=[];const api={request(o){calls.push(o);let stopped=false;Promise.resolve().then(()=>handler(o)).then(data=>{if(!stopped)o.success(Object.assign({statusCode:200,header:{}},data));},()=>{if(!stopped)o.fail({});});return{abort(){stopped=true;}};}};return{client:new Client(new Transport(api,150)),calls};}
async function authorized(handler){const state=setup(o=>o.url.endsWith('/health')?{data:health}:handler(o));await state.client.connectServer('https://hub.example.com');state.client.setTokens('fsr_resource','fsc_compute',true);return state;}
test('MINI-01 canonical private origins and strict server/scan inputs',()=>{
 assert.equal(deviceOrigin('http://192.168.4.1/'),'http://192.168.4.1');assert.equal(deviceOrigin('http://172.31.0.2:8080'),'http://172.31.0.2:8080');
 for(const v of ['http://127.0.0.1','http://8.8.8.8','http://172.32.0.1','http://192.168.001.1','http://10.0.0.999','http://10.0.0.1:0','http://10.0.0.1:65536','http://x@10.0.0.1','http://10.0.0.1/?token=x'])assert.throws(()=>deviceOrigin(v),v);
 assert.equal(serverOrigin('https://Hub.Example.com/'),'https://hub.example.com');
 for(const v of ['http://hub.example.com','https://x@hub.example.com','https://example.com/path','https://example.com?token=x','https://example.com/#x','https://127.0.0.1','https://example..com','https://-x.example.com'])assert.throws(()=>serverOrigin(v),v);
 assert.equal(scanOrigin('http://192.168.4.1/mobile.html'),'http://192.168.4.1');assert.throws(()=>scanOrigin('WIFI:T:WPA;S:x;P:y;;'));assert.throws(()=>scanOrigin('http://192.168.4.1/mobile.html?token=x'));
});
test('MINI-02 actual cookie and post-login identity verification; no B credentials on device',async()=>{
 const {client:c,calls}=setup(o=>o.url.endsWith('/login')?{data:{ok:true},cookies:['hub_session='+'b'.repeat(64)+'; HttpOnly; Path=/']}:{data:{hostname:'fluxscope-a1b2c3',via_ap:true,password_set:true,authenticated:!!o.header.Cookie}});
 await c.connectDevice('http://192.168.4.1');await c.loginDevice('abc123',false);assert.equal(c.snapshot().deviceState.authenticated,true);assert.ok(c.cookie);assert.equal(calls.length,3);assert.ok(calls.every(o=>!o.header.Authorization&&!o.data?.compute_token));c.disconnect();assert.equal(c.cookie,'');assert.equal(c.deviceState,null);
});
test('MINI-02 first password requires AP and explicit consent, never sends denied setup',async()=>{
 const {client:c,calls}=setup(()=>({data:{hostname:'fluxscope-a1b2c3',via_ap:false,password_set:false}}));await c.connectDevice('http://10.0.0.2');await assert.rejects(c.loginDevice('abc123',true));assert.equal(calls.length,1);c.deviceState.via_ap=true;await assert.rejects(c.loginDevice('abc123',false));await assert.rejects(c.loginDevice('bad',true));assert.equal(calls.length,1);
});
test('MINI-02 wrong device after login never promotes session',async()=>{
 let count=0;const {client:c}=setup(o=>{count++;return o.url.endsWith('/login')?{data:{ok:true},header:{'Set-Cookie':'hub_session='+'a'.repeat(64)+'; Path=/'}}:{data:{hostname:count===1?'fluxscope-a1b2c3':'fluxscope-ffffff',password_set:true,via_ap:true,authenticated:true}};});await c.connectDevice('http://10.0.0.2');await assert.rejects(c.loginDevice('abc123',false));assert.equal(c.cookie,'');assert.equal(c.deviceState.authenticated,false);
});
test('MINI-03 main health.identity required; top-level lookalike rejected',async()=>{
 const {client:c}=setup(()=>({data:{access_protocol:1,project:'wrong',revision:'x'}}));await assert.rejects(c.connectServer('https://hub.example.com'));assert.equal(c.server,'');
});
test('MINI-04 separate scope transport and secret-free snapshot',async()=>{
 const {client:c,calls}=await authorized(o=>({data:o.url.includes('resources')?{group:'datasets',items:[],page:1,pages:1,total:0}:{job:jid,status:'running'}}));
 await c.catalog('datasets');await c.jobs('status',jid);assert.equal(calls[1].header.Authorization,'Bearer fsr_resource');assert.ok(!calls[1].data);assert.equal(calls[2].data.compute_token,'fsc_compute');assert.ok(!calls[2].header.Authorization);assert.ok(calls.every(o=>!o.url.includes('fsr_')&&!o.url.includes('fsc_')));assert.ok(!JSON.stringify(c.snapshot()).includes('fsr_resource'));assert.ok(!JSON.stringify(c.snapshot()).includes('fsc_compute'));assert.throws(()=>c.setTokens('fsc_wrong','',true));
});
test('MINI-04 missing scope denied locally, clear and explicit restore',async()=>{
 const {client:c,calls}=await authorized(()=>({data:{job:jid,status:'running'}}));c.setTokens('fsr_only','',true);await assert.rejects(c.jobs('status',jid));assert.equal(calls.length,1);c.clearServer();assert.equal(c.resource,'');assert.equal(c.compute,'');await assert.rejects(c.catalog('models'));assert.equal(calls.length,1);
});
test('MINI-05 request, pending, and single-scope approval follow actual claim_secret contract',async()=>{
 let approved=false;const {client:c,calls}=await authorized(o=>{if(o.data.action==='request')return {data:{pairing:'c'.repeat(32),claim_secret:'s'.repeat(43)}};assert.equal(o.data.claim_secret,'s'.repeat(43));assert.ok(!('secret'in o.data));return{data:approved?{state:'approved',tokens:{resource:'fsr_new'},expires:{resource:null}}:{state:'pending'}};});
 await c.pair('i'.repeat(32),'Android',true);assert.equal(c.snapshot().pairing,true);assert.deepEqual(await c.claimPair(),{approved:false});approved=true;assert.deepEqual(await c.claimPair(),{approved:true});assert.equal(c.compute,'');assert.equal(c.resource,'fsr_new');assert.equal(c.claim,null);assert.equal(calls.length,4);await assert.rejects(c.claimPair());
});
test('MINI-05 invalid pairing response is not success',async()=>{
 const {client:c}=await authorized(()=>({data:{pairing:'bad',claim_secret:'short'}}));await assert.rejects(c.pair('i'.repeat(32),'Android',true));assert.equal(c.claim,null);
});
test('MINI-06 validated group, encoded search and pagination retain original names',async()=>{
 const name='Panasonic · Bottleneck-level · 10°C · HWFET [412dbb].flux.json · '+ 'abcdef'.repeat(30);
 const {client:c,calls}=await authorized(()=>({data:{group:'weights',items:[{id:'w-1',name}],page:2,pages:3,total:32}}));const r=await c.catalog('weights',2,'10°C & HWFET');assert.equal(r.items[0].name,name);assert.ok(calls.at(-1).url.includes('page=2&limit=12&q=10%C2%B0C%20%26%20HWFET'));await assert.rejects(c.catalog('oops'));assert.equal(calls.length,2);
});
test('MINI-06 malformed cross-group catalog rejected',async()=>{const {client:c}=await authorized(()=>({data:{group:'models',items:[],page:1,pages:1,total:0}}));await assert.rejects(c.catalog('datasets'));});
test('MINI-08 actual history end cursor total, malformed job IDs rejected',async()=>{const {client:c}=await authorized(()=>({data:{items:[{job:jid,status:'completed'}],offset:0,total:1,next_offset:1}}));assert.equal((await c.jobs('history','0'.repeat(32),{offset:0})).next_offset,1);await assert.rejects(c.jobs('status','bad'));});
test('MINI-08 status job mismatch rejected',async()=>{const {client:c}=await authorized(()=>({data:{job:'b'.repeat(32),status:'completed'}}));await assert.rejects(c.jobs('status',jid));});
test('MINI-10 only one request, late response after disconnect cannot reconnect',async()=>{
 let release;const {client:c,calls}=setup(()=>new Promise(r=>release=r));const pending=c.connectDevice('http://10.0.0.2');await Promise.resolve();await assert.rejects(c.connectDevice('http://10.0.0.3'),/等待/);assert.equal(calls.length,1);c.disconnect();await assert.rejects(pending,/取消/);release({data:{hostname:'fluxscope-a1b2c3',via_ap:true,password_set:true}});await new Promise(r=>setTimeout(r,0));assert.equal(c.device,'');assert.equal(c.busy,false);
});
test('MINI-10 pause aborts read without cancel job API; explicit refresh recovers',async()=>{
 let hang=true;const {client:c,calls}=await authorized(()=>hang?new Promise(()=>{}):{data:{job:jid,status:'running'}});const p=c.jobs('status',jid);c.pause();await assert.rejects(p,/取消/);assert.ok(calls.every(o=>!o.data||o.data.action!=='cancel'));hang=false;assert.equal((await c.jobs('status',jid)).status,'running');
});
test('MINI-12 request timeout settles even if platform never calls abort/fail',async()=>{const t=new Transport({request:()=>({abort(){}})},8);await assert.rejects(t.request('https://hub.example.com'),/超时/);assert.equal(t.pending.size,0);});
test('MINI-12 HTTP errors and bad/oversized JSON are not success or credential echo',async()=>{for(const response of [{statusCode:403,data:{error:'fsr_secret'}},{statusCode:302,data:{}},{statusCode:200,data:'not JSON'},{statusCode:200,data:{blob:'x'.repeat(1024*1024)}}]){const t=new Transport({request(o){queueMicrotask(()=>o.success(response));return{abort(){}};}});await assert.rejects(t.request('https://hub.example.com'),e=>!e.message.includes('fsr_secret'));}});
test('MINI-11 explicit synthetic mode exercises actual Client API without network',async()=>{const c=new Client(new Transport(demoWx()));await c.connectDevice('http://192.168.4.1');await c.loginDevice('abc123',false);await c.connectServer('https://demo.example.com');await c.pair('i'.repeat(32),'demo',true);assert.equal((await c.claimPair()).approved,true);assert.equal((await c.catalog('models')).items.length,2);assert.equal((await c.jobs('history','0'.repeat(32),{offset:0})).total,2);});
