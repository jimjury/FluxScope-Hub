// Production worker and replay code with a deterministic scheduler, not device timing.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),source=fs.readFileSync(path.join(root,'runtime/browser/gru-worker.js'),'utf8');
const model=JSON.parse(fs.readFileSync(path.join(root,'runtime/site/demo/model.flux.json'),'utf8').replace(/^\uFEFF/,''));
async function run(speed,interrupt){
 let clock=0,sleeps=0;const messages=[];
 const context=vm.createContext({performance:{now:()=>clock+=.1},atob:s=>Buffer.from(s,'base64').toString('binary'),postMessage:m=>messages.push(m),setTimeout:(callback,ms)=>{clock+=ms||4;sleeps++;if(interrupt&&sleeps===8)context.onmessage({data:{type:'control',control:{stop:true}}});queueMicrotask(callback)}});
 vm.runInContext(source,context);
 await context.replay({model,data:Array.from({length:2400},(_,i)=>Object.fromEntries(model.features.map((f,j)=>[f,(i%17+j)/100]))),mapping:{},input_kind:'normalized',sample_interval:.01,warmup:0,targets:{},speed});
 const points=messages.filter(m=>m.type==='points').flatMap(m=>m.points),summary=messages.find(m=>m.type==='summary').summary;
 return {clock,points,summary,sleeps};
}
(async()=>{
 const results={};for(const speed of ['0.5','1','max70','max'])results[speed]=await run(speed);
 const predictions=r=>r.points.map(p=>[p.row,p.time,p.prediction,...p.features]);
 for(const result of Object.values(results)){assert.equal(result.points.length,2400);assert.deepEqual(predictions(result),predictions(results.max));assert.equal(result.summary.status,'completed');assert(Math.abs(result.summary.inference_mean_ms-results.max.summary.inference_mean_ms)<1e-9);}
 const fraction=results.max.clock/results.max70.clock;assert(fraction>.67&&fraction<.74,fraction);
 const stopped=await run('max70',true);assert.equal(stopped.summary.status,'stopped');assert(stopped.points.length>0&&stopped.points.length<2400);
 // Use the production saved-result replay tick, without issuing any inference.
 const app=fs.readFileSync(path.join(root,'runtime/site/app.js'),'utf8');
 const tick=app.slice(app.indexOf('function replayTick(r){'),app.indexOf('function startReplay(){'));
 const replay={S:{remoteData:Array.from({length:10000},(_,i)=>({row:i})),points:[]},performance:{now:()=>40},speed:()=> 'max70',replayProgress(){},finishReplay(){},setTimeout(){}};
 vm.createContext(replay);vm.runInContext(tick,replay);const r={index:0,last:0,elapsed:0,times:[]};replay.S.replay=r;
 for(let i=0;i<10;i++)replay.replayTick(r);
 assert.equal(r.index,Math.floor(Math.ceil(10000/75)*.7*10));assert.equal(replay.S.points.length,r.index);
 console.log('PASS production worker four rates, 70% scheduling:',fraction.toFixed(4),'identical rows/predictions/inference timing; stop; saved-result replay 70% without inference');
})().catch(e=>{console.error(e);process.exitCode=1});
