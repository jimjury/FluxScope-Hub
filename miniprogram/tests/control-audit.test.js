const {test}=require('node:test'),assert=require('node:assert/strict'),path=require('node:path');
const {Client,Transport}=require('../src/core/client');
function pageFor(name,client){let page;global.getApp=()=>({client,demo:false});global.Page=p=>page=p;const file=path.resolve(__dirname,'../src/pages/'+name+'/index.js');delete require.cache[file];require(file);page.setData=function(d){Object.assign(this.data,d);};page.onShow();return page;}
function mocked(handler){return new Client(new Transport({request(o){queueMicrotask(()=>o.success({statusCode:200,header:{},...handler(o)}));return{abort(){}};}}));}
const health=project=>({access_protocol:1,identity:{component:'resource',project,revision:'abc'}});
test('CONTROL-01 duplicate confirmation does not open a second dialog or unlock early',async()=>{
 const c=new Client({abort(){}}),p=pageFor('settings',c);const callbacks=[];global.wx={showModal:o=>callbacks.push(o.success)};
 const first=p.ask('清除','first'),second=p.ask('清除','second');assert.equal(await second,false);assert.equal(callbacks.length,1);assert.equal(p.data.locked,true);callbacks[0]({confirm:false});assert.equal(await first,false);assert.equal(p.data.locked,false);
});
test('CONTROL-02 old close callback cannot unlock a new confirmation after reopen',async()=>{
 const c=new Client({abort(){}}),p=pageFor('settings',c),callbacks=[];global.wx={showModal:o=>callbacks.push(o.success)};
 const old=p.ask('old','old');p.onHide();p.onShow();const current=p.ask('new','new');callbacks[0]({confirm:true});assert.equal(await old,false);assert.equal(p.data.confirming,true);callbacks[1]({confirm:false});assert.equal(await current,false);assert.equal(p.data.confirming,false);
});
test('CONTROL-03 fields and commands stay locked while confirmation is pending',async()=>{
 const p=pageFor('settings',new Client({abort(){}}));let answer;global.wx={showModal:o=>answer=o.success};const pending=p.ask('confirm','test');p.field({currentTarget:{dataset:{field:'serverAddress'}},detail:{value:'https://wrong.example'}});let called=false;await p.execute(()=>{called=true;});assert.equal(p.data.serverAddress,'');assert.equal(called,false);answer({confirm:false});await pending;
});
test('CONTROL-04 outer input target focuses inner field; old blur cannot move focus back',()=>{
 const p=pageFor('settings',new Client({abort(){}}));p.activateInput({timeStamp:10,currentTarget:{dataset:{field:'serverAddress',disabled:false}}});assert.equal(p.data.focusedField,'serverAddress');p.focusField({timeStamp:30,currentTarget:{dataset:{field:'clientName'}}});p.blurField({timeStamp:20,currentTarget:{dataset:{field:'clientName'}}});assert.equal(p.data.focusedField,'clientName');p.activateInput({timeStamp:40,currentTarget:{dataset:{field:'invitation',disabled:true}}});assert.equal(p.data.focusedField,'clientName');
});
test('CONTROL-05 repeated server identification preserves scopes; changed project clears them',async()=>{
 let project='one';const c=mocked(()=>({data:health(project)}));await c.connectServer('https://hub.example.com');c.setTokens('fsr_old','fsc_old',true);const scope=c.scope;await c.connectServer('https://HUB.example.com/');assert.equal(c.resource,'fsr_old');assert.equal(c.compute,'fsc_old');assert.equal(c.scope,scope);project='two';await assert.rejects(c.connectServer('https://hub.example.com'),/身份已变化/);assert.equal(c.resource,'');assert.equal(c.compute,'');assert.equal(c.server,'');
});
test('CONTROL-06 device read-only refresh expires auth without logging back in',async()=>{
 let hostname='fluxscope-a1b2c3';const c=mocked(()=>({data:{hostname,password_set:true,via_ap:true,authenticated:false}}));await c.connectDevice('http://192.168.4.1');c.cookie='hub_session='+'a'.repeat(64);c.deviceState.authenticated=true;await c.refreshDevice();assert.equal(c.cookie,'');assert.equal(c.deviceState.authenticated,false);c.resource='kept';hostname='fluxscope-ffffff';await assert.rejects(c.refreshDevice(),/身份已变化/);assert.equal(c.device,'');assert.equal(c.resource,'kept');
});
test('CONTROL-07 inspect synchronizes the card and its allowed actions',async()=>{
 const c=new Client({abort(){}}),p=pageFor('jobs',c);c.jobs=async()=>({job:'a'.repeat(32),status:'completed',metrics:{RMSE:1.2}});let modals=0;global.wx={showModal:()=>modals++};p.data.items=[{job:'a'.repeat(32),status:'running',cancellable:true}];await p.inspect({currentTarget:{dataset:{index:0}}});assert.equal(p.data.items[0].status,'completed');assert.equal(p.data.items[0].cancellable,false);assert.equal(modals,1);
});
test('CONTROL-08 job completes during cancel; never display a false stopping success',async()=>{
 const c=new Client({abort(){}}),p=pageFor('jobs',c);global.wx={showModal:o=>o.success({confirm:true})};c.jobs=async()=>({job:'b'.repeat(32),status:'completed'});p.data.items=[{job:'b'.repeat(32),shortId:'bbbb',status:'running',cancellable:true}];await p.cancel({currentTarget:{dataset:{index:0}}});assert.equal(p.data.feedback,'任务已完成，无需终止');assert.equal(p.data.items[0].cancellable,false);
});
test('CONTROL-09 changing target state while confirmation is open prevents stale cancellation',async()=>{
 const c=new Client({abort(){}}),p=pageFor('jobs',c);let answer,calls=0;global.wx={showModal:o=>answer=o.success};c.jobs=async()=>{calls++;};p.data.items=[{job:'b'.repeat(32),shortId:'bbbb',cancellable:true}];const pending=p.cancel({currentTarget:{dataset:{index:0}}});p.data.items[0].cancellable=false;answer({confirm:true});await pending;assert.equal(calls,0);assert.equal(p.data.feedback,'任务状态已变化，请查看详情');
});
test('CONTROL-10 failed new query clears old results; an explicit retry recovers',async()=>{
 const c=new Client({abort(){}}),p=pageFor('resources',c);p.data.items=[{id:'old'}];p.data.hasQueried=true;c.catalog=async()=>{throw Error('HTTP 503');};await p.search();assert.deepEqual(p.data.items,[]);assert.equal(p.data.hasQueried,false);assert.equal(p.data.error,'HTTP 503');c.catalog=async()=>({items:[{id:'new'}],total:1,page:1,pages:1});await p.search();assert.equal(p.data.items[0].id,'new');assert.equal(p.data.hasQueried,true);
});
test('CONTROL-11 stalled history cursor is rejected instead of offering infinite next pages',async()=>{
 const c=mocked(()=>({data:{items:[],offset:0,total:4,next_offset:0}}));c.server='https://hub.example.com';c.compute='fsc_test';await assert.rejects(c.jobs('history','0'.repeat(32),{offset:0}),/目录响应无效/);
});
test('CONTROL-12 paired resource credential can never be a compute credential',async()=>{
 const c=mocked(()=>({data:{state:'approved',tokens:{resource:'fsc_wrong'}}}));c.server='https://hub.example.com';c.claim={pairing:'c'.repeat(32),secret:'d'.repeat(43)};await assert.rejects(c.claimPair(),/配对令牌响应无效/);assert.equal(c.resource,'');assert.equal(c.compute,'');
});
test('CONTROL-13 demo is opt-in, immediately usable, and never uses real wx.request',async()=>{
 let app,realCalls=0;global.wx={request(){realCalls++;throw Error('must not call real network');}};global.App=p=>app=p;const file=path.resolve(__dirname,'../src/app.js');delete require.cache[file];require(file);app.onLaunch();assert.equal(app.demo,false);assert.equal(app.client.resource,'');app.setDemo(true);assert.equal(app.demo,true);assert.equal(app.client.snapshot().resourceReady,true);assert.equal((await app.client.catalog('datasets')).items.length,2);await app.client.jobs('cancel','b'.repeat(32));assert.equal((await app.client.jobs('history','0'.repeat(32),{offset:0})).items[1].status,'stopped');assert.equal(realCalls,0);app.setDemo(false);assert.equal(app.client.resource,'');assert.equal(app.client.compute,'');assert.equal(app.client.server,'');
});

test('CONTROL-14 pending indicator belongs to one operation and clears after completion or hide',async()=>{
 const c=new Client({abort(){}}),p=pageFor('resources',c);let finish,calls=0;
 const pending=p.execute(()=>new Promise(resolve=>{calls++;finish=resolve;}),'done','search');
 assert.equal(p.data.pendingAction,'search');assert.equal(p.data.locked,true);
 await p.execute(()=>{calls++;},'duplicate','next');assert.equal(calls,1);
 finish({});await pending;assert.equal(p.data.pendingAction,'');assert.equal(p.data.locked,false);
 const late=p.execute(()=>new Promise(resolve=>{finish=resolve;}),'old','search');p.onHide();p.onShow();
 assert.equal(p.data.pendingAction,'');finish({});await late;assert.notEqual(p.data.feedback,'old');
});

test('CONTROL-15 scan cancel and failure are distinct; duplicate scanner is blocked',async()=>{
 const c=new Client({abort(){}}),p=pageFor('device',c);let scanner,calls=0;
 global.wx={scanCode:o=>{scanner=o;calls++;}};
 const first=p.scan();assert.equal(p.data.locked,true);await p.scan();assert.equal(calls,1);
 scanner.fail({errMsg:'scanCode:fail cancel'});await first;assert.equal(p.data.feedback,'已取消扫码');assert.equal(p.data.error,'');assert.equal(p.data.locked,false);
 const failed=p.scan();scanner.fail({errMsg:'permission denied'});await failed;assert.match(p.data.error,/扫码失败/);assert.equal(c.device,'');
});
test('CONTROL-16 scan only fills a verified address and cannot overwrite a reopened page',async()=>{
 const c=new Client({abort(){}}),p=pageFor('device',c);let scanner;global.wx={scanCode:o=>{scanner=o;}};
 const invalid=p.scan();scanner.success({result:'WIFI:T:WPA;S:test;P:secret;;'});await invalid;assert.match(p.data.error,/网页地址码/);assert.equal(c.device,'');
 const good=p.scan();scanner.success({result:'http://192.168.10.1/mobile.html'});await good;assert.equal(p.data.address,'http://192.168.10.1');assert.equal(c.device,'');
 const late=p.scan();p.onHide();p.onShow();p.data.address='http://192.168.3.1';scanner.success({result:'http://192.168.4.1/'});await late;assert.equal(p.data.address,'http://192.168.3.1');assert.equal(p.data.pendingAction,'');
});
