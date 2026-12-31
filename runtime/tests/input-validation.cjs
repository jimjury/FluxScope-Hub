const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { test } = require('node:test');
const read = p => readFileSync(new URL('../' + p, 'file://' + __filename), 'utf8');
const worker = read('site/gru-worker.js'), bridge = read('site/bridge.js');
const parser = runInNewContext(bridge.slice(bridge.indexOf(' function numericCell'), bridge.indexOf(' async function table')) +
  bridge.slice(bridge.indexOf(' function csv('), bridge.indexOf(' async function route(')) + '({parse,csv})');
const spec = (shape, values) => {
  const bytes = Buffer.alloc(values.length * 4);
  values.forEach((value, i) => bytes.writeFloatLE(value, 4 * i));
  return { shape, data: bytes.toString('base64') };
};
const arrays = {
  'proj.0.weight': [[2,1],[1,-0.5]], 'proj.0.bias': [[2],[0.125,-0.125]],
  'rnn.weight_ih_l0': [[6,2],[0.5,-0.25,-0.375,0.75,0.25,0.125,0.625,-0.5,0.75,-0.625,-0.5,0.875]],
  'rnn.weight_hh_l0': [[6,2],[0.375,-0.5,0.625,0.25,-0.25,0.375,0.125,-0.625,0.375,0.75,-0.875,0.25]],
  'rnn.bias_ih_l0': [[6],[0.125,-0.25,0.375,-0.125,0.25,-0.375]],
  'rnn.bias_hh_l0': [[6],[-0.25,0.125,0.25,-0.375,0.5,-0.25]], 'norm.0.weight': [[1,2],[0.75,-0.5]],
  'norm.0.bias': [[1],[0.125]], 'head.0.weight': [[1,1],[1.25]], 'head.0.bias': [[1],[-0.125]],
  'head.3.weight': [[1,1],[0.75]], 'head.3.bias': [[1],[0.375]],
};
const model = { format: 'fluxscope.gru.fp32.v1', architecture: 'GRU', features: ['x'],
  output_factor: 100, output_unit: '%', warmup: 1,
  tensors: Object.fromEntries(Object.entries(arrays).map(([name, args]) => [name,spec(...args)])) };
const clean = 't,x,SOC,extra\n0,1,.5,\n1,-.5,.4,unused\n1,.25,0,\n2,1,.6,';
const request = data => ({ model, data, time_column: 't', target_column: 'SOC', speed: 'max', warmup: 1 });
const setup = () => {
  let messages = [];
  const replay = runInNewContext(worker + '\nreplay', { atob, performance, setTimeout,
    onmessage: null, postMessage: m => messages.push(m) });
  return async req => {
    messages = [];
    let error;
    try { await replay(req); } catch (e) { error = e.message; }
    return { types: messages.map(m => m.type), error, points: messages.filter(m => m.type === 'points').flatMap(m => m.points),
      summary: messages.find(m => m.type === 'summary')?.summary };
  };
};

test('checked-in Pages copies match their source', () => {
  for (const file of ['bridge.js','gru-worker.js'])
    assert.equal(read('site/'+file),read('browser/'+file));
  assert.equal(read('site/app.js'),read('web/app.js'));
});
test('preflight rejects selected invalid fields before replay, then allows a new run', async () => {
  const run=setup();
  for (const [column, value] of [['t',' '],['SOC',' '],['SOC',null],['SOC',true],['SOC',undefined],['x',false],['x','  '],['x',[]],['x','Infinity'],['x','1e100'],['t',false]]) {
    const rows = parser.parse(clean);
    rows[1][column] = value;
    const result = await run({...request(rows),max_points:1});
    assert.deepEqual(result.types, []);
    assert.match(result.error, new RegExp('第2条数据.*「'+column+'」'));
  }
  const decreasing = parser.parse(clean);
  decreasing[2].t = -1;
  assert.match((await run(request(decreasing))).error, /第3条数据.*非递减/);
  const allEmpty = parser.parse(clean.replace('1,-.5,.4,unused',',,,'));
  assert.equal(allEmpty.length,4);
  assert.match((await run(request(allEmpty))).error, /第2条数据.*「x」/);
  assert.throws(()=>parser.parse('{"x":[1],"SOC":[1,2]}','rows.json'),/等长数组/);
  const out = await run(request(parser.parse(clean)));
  assert.equal(out.summary.scored,3);
  assert.equal(out.points[2].truth,0);
  assert.deepEqual(out.points.map(p=>p.time),[0,1,1,2]);
});
test('prediction-only export has zero scoring flags and keeps causal state', async () => {
  const run=setup();
  const rows = parser.parse(clean);
  rows[1].SOC = '';
  const noTruth = {...request(rows),target_column:''};
  const out = await run(noTruth);
  assert.equal(out.summary.processed,4);
  assert.equal(out.summary.scored,0);
  assert.equal(out.summary.RMSE,null);
  assert.equal(out.summary.MAE,null);
  for(const row of parser.csv({points:out.points}).split('\n').slice(1)){
    assert.deepEqual(row.split(',').slice(3,6),['','','false']);
  }
  const reference = [58.7440835042,60.4482791835,68.0107481908,75.8648794912];
  out.points.forEach((v,i)=>assert.ok(Math.abs(v.prediction-reference[i])<0.00001));
  rows[3].x = -2;
  const tail = await run(noTruth);
  assert.deepEqual(tail.points.slice(0,3).map(x=>x.prediction),out.points.slice(0,3).map(x=>x.prediction));
  const interval = await run({...noTruth,time_column:'',sample_interval:2});
  assert.deepEqual(interval.points.map(x=>x.time),[0,2,4,6]);
});
test('application API imports, rejects before replay, and exports from a safe rerun', async () => {
  const persisted = new Map();
  let rejectFinalPut=false;
  const finish = value => {
    const req = {result:value};
    queueMicrotask(() => req.onsuccess?.());
    return req;
  };
  const stores={runs:persisted,resources:new Map()};
  const db = {transaction:space=>{
    const tx={},values=stores[space];
    const result=value=>{const req={result:value};queueMicrotask(()=>tx.oncomplete?.());return req;};
    tx.objectStore=()=>({
      get:key=>result(values.get(key)),
      getAll:()=>result([...values.values()]),
      put:job=>{if(rejectFinalPut&&job.points?.length)throw new DOMException('Fixture quota','QuotaExceededError');values.set(job.id,job);return result(job.id);},
      add:job=>{if(values.has(job.id))throw new DOMException('Duplicate identity','ConstraintError');values.set(job.id,structuredClone(job));return result(job.id);},
      delete:key=>{values.delete(key);return result(null);},
      clear:()=>{values.clear();return result(null);},
    });
    return tx;
  }};
  class Worker {
    constructor() {
      this.context=runInNewContext(worker+'\nonmessage', {atob,performance,setTimeout,onmessage:null,
        postMessage: data=>queueMicrotask(()=>this.onmessage({data}))});
    }
    postMessage(data){this.context({data});}
    terminate(){}
  }
  const window={fetch:async()=>Response.json({weights:[],models:[],datasets:[]})};
  const FluxWorkflow=require('../browser/workflow-core.js');
  // This VM tests the real API and worker. Browser module byte identities
  // are covered by actual-browser tests; label that dependency explicitly.
  const FluxWorkflowUI={engineIdentity:async()=>({kind:'unit-fixture'})};
  runInNewContext(bridge,{window,Worker,Response,URL,FluxWorkflow,FluxWorkflowUI,location:{href:'http://localhost/'},
    indexedDB:{open:()=>finish(db)},document:{addEventListener(){}}});
  const api=async (path,data)=>(await window.fetch('/api/'+path,{body:data&&JSON.stringify(data)})).json();
  const upload=async(name,contents)=>(await (await window.fetch('/api/upload?name='+name,{body:new Blob([contents])})).json()).path;
  const path=await upload('input.csv',clean.replace('1,-.5,.4,unused','1,-.5, ,unused'));
  const preview=await api('preview',{data_path:path});
  assert.equal(preview.numeric.SOC.missing_rows,1);
  const data=await api('import-data',{path,name:'input',rows:preview.rows,columns:preview.columns});
  const imported=await api('import-model',{weight_path:await upload('model.flux.json',JSON.stringify(model)),
    adapter:'builtin',architecture:'GRU'});
  const req={model_id:imported.model.id,weight_id:imported.weight.id,dataset_id:data.id, target_column:'SOC',
    time_column:'t',trusted_model:true,warmup:1,speed:'max'};
  const getResult=async opts=>{
    const run=await api('start',opts);
    assert.ok(run.id,JSON.stringify(run));
    for(let i=0;i<50;i++){
      const info=await api('events?id='+run.id);
      if(info.status==='failed'||info.status==='completed')return {id:run.id,...info};
      await new Promise(resolve=>setTimeout(resolve,5));
    }
    assert.fail('Run did not finish');
  };
  const failed=await getResult(req);
  assert.equal(failed.status,'failed');
  assert.match(failed.failure.error,/第2条数据.*「SOC」.*不提供真实值/);
  assert.equal(failed.points.length,0);
  const valid=await getResult({...req,target_column:''});
  assert.equal(valid.summary.processed,4);
  assert.equal(valid.summary.scored,0);
  const out=await (await window.fetch('/api/download?path=runs/'+valid.id+'/predictions.csv')).text();
  assert.ok(out.trim().split('\n').slice(1).every(row=>row.split(',')[5]==='false'));
  const earlier=await getResult({...req,target_column:'',submission_id:'f'.repeat(32)});
  const later=await getResult({...req,target_column:'',submission_id:'0'.repeat(32)});
  assert.equal((await api('history'))[0].id,later.id,'history must use time rather than opaque submission hashes');
  for(let i=0;i<9;i++)await getResult({...req,target_column:''});
  const restored=await api('run?id='+earlier.id);
  assert.equal(restored.points.length,4,'old durable runs remain available after cache eviction');
  rejectFinalPut=true;
  const unsaved=await getResult({...req,target_column:'',submission_id:'e'.repeat(32)});
  assert.match(unsaved.storage_warning,/未能保存/);
  assert.match((await api('start',{...req,target_column:'',submission_id:'d'.repeat(32)})).error,/未保存/);
  assert.equal((await api('run?id='+unsaved.id)).points.length,4,'unsaved results remain available for explicit export');
});

test('multi-target GRU enforces ordered dimensions and scores each output independently', async () => {
  const run=setup();
  const dual={...model,features:['x','y','z','q'],
    outputs:[{id:'Energy',unit:'kWh',factor:2},{id:'Temp',label:'温度',unit:'°C',factor:1}],
    tensors:{...model.tensors,'proj.0.weight':spec([2,4],[1,0,0,0,-.5,0,0,0]),
      'head.3.weight':spec([2,1],[0,0]),'head.3.bias':spec([2],[3,4])}};
  const data=parser.parse('t,q,z,y,x,Energy,Temp,ignored\n0,4,3,2,1,3,4,\n1,4,3,2,1,4,0,\n2,4,3,2,1,0,5,');
  const req={model:dual,data,time_column:'t',speed:'max',warmup:1,
    targets:{Energy:{column:'Energy',factor:2},Temp:{column:'Temp',factor:1}}};
  const out=await run(req);
  assert.equal(out.summary.processed,3);
  assert.equal(out.summary.target_metrics.Energy.MAE,4);
  assert.equal(out.summary.target_metrics.Temp.MAE,2.5);
  assert.equal(out.points[1].outputs.Temp.truth,0);
  assert.deepEqual(Array.from(out.points[0].features),[1,2,3,4]);
  const partial=await run({...req,targets:{Temp:{column:'Temp',factor:1}}});
  assert.equal(partial.summary.target_metrics.Energy.scored,0);
  assert.equal(partial.points[2].outputs.Energy.prediction,6);
  assert.equal(partial.points[2].outputs.Energy.is_scored,false);
  const body=parser.csv({request:{model:dual},points:partial.points});
  assert.match(body,/output\.Temp\.prediction/);
  assert.match(body,/input\.4\.q/);
  for(const options of [
    {mapping:{x:'x',y:'',z:'z',q:'q'}},
    {mapping:{x:'x',y:'x'}},
    {mapping:{fake:'t'}},
    {targets:{Other:{column:'Temp'}}},
    {targets:{Temp:{column:'x'}}},
    {targets:{Energy:{column:'Temp'},Temp:{column:'Temp'}}},
    {model:{...dual,features:['x','y']}},
    {model:{...dual,outputs:[dual.outputs[0]]}},
  ]){
    const bad=await run({...req,...options});
    assert.ok(bad.error,JSON.stringify(options));
    assert.equal(bad.types.length,0);
  }
});

test('a numeric chart coordinate is separate from pacing and validated before replay', async () => {
  const run=setup(), rows=parser.parse(clean).map((r,i)=>({...r,cycle:10+i*2}));
  const result=await run({...request(rows),axis_column:'cycle'});
  assert.deepEqual(result.points.map(p=>p.axis_x),[10,12,14,16]);
  assert.deepEqual(result.points.map(p=>p.time),[0,1,1,2]);
  rows[2].cycle=null;
  assert.match((await run({...request(rows),axis_column:'cycle'})).error,/第3条数据.*横轴列「cycle」/);
  rows[2].cycle=9;
  assert.match((await run({...request(rows),axis_column:'cycle'})).error,/横轴列「cycle」.*非递减/);
});

test('portable primary-output aliases are lossless and keep non-duplicate and multiple outputs', () => {
  const W=require('../browser/workflow-core.js');
  const primary={prediction:0.12345678901234566,truth:null,error:null,is_scored:false,rmse:null,mae:null,scored:0};
  const point={row:0,time:1,features:[1.0000000000000002],...primary,outputs:{trend:{...primary}}};
  const record={id:'RUN_alias',status:'completed',request:{model:{features:['x'],outputs:[{id:'trend'}]}},points:[point]};
  const compact=W.publicRecord(record);
  assert.equal(compact.points[0].outputs,undefined);
  for(const [key,value] of Object.entries(primary))assert.equal(compact.points[0][key],value);
  assert.equal(compact.points[0].features[0],point.features[0]);
  assert.ok(point.outputs,'the in-memory original is unchanged');
  assert.equal(W.validateRecord(JSON.parse(JSON.stringify(compact))).points.length,1);
  point.outputs.trend.additional=42;
  assert.equal(W.publicRecord(record).points[0].outputs.trend.additional,42);
  delete point.outputs.trend.additional;point.outputs.trend.prediction=0.5;
  assert.equal(W.publicRecord(record).points[0].outputs.trend.prediction,0.5);
  record.request.model.outputs.push({id:'other'});point.outputs.other={...primary,prediction:2};
  assert.equal(W.publicRecord(record).points[0].outputs.other.prediction,2);
});
