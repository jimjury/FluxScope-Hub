import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {createHash} from 'node:crypto';

globalThis.window=globalThis;
for(const file of ['runtime/browser/workflow-core.js','runtime/site/sd-client.js','runtime/browser/project-core.js'])vm.runInThisContext(fs.readFileSync(new URL('../'+file,import.meta.url),'utf8'),{filename:file});
const P=FluxProjectsCore;
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');

test('complete capsule retains exact bytes, names, source IDs, and rejects corruption',async()=>{
 const original=Buffer.from('force,speed\r\n1.2345678901234567,-2\r\n'),asset={role:'dataset',id:'original-data',name:'真实数据原名称.csv',bytes:original.length,sha256:sha(original)};
 const manifest={format:'fluxscope.project.v1',name:'项目原始名称',models:[],plans:[],assets:[asset]};
 const zip=await P.capsule(manifest,new Map([[asset.id,new Blob([original])]]));
 const restored=await P.inspectCapsule(zip);
 assert.equal(restored.manifest.name,manifest.name);assert.equal(restored.manifest.assets[0].name,asset.name);
 assert.deepEqual(Buffer.from(await restored.assets.get(asset.id).arrayBuffer()),original);
 assert.equal(manifest.assets[0].chunks,undefined);
 const changed=new Uint8Array(await zip.arrayBuffer());changed[100]^=1;
 await assert.rejects(P.inspectCapsule(new Blob([changed])));
 await assert.rejects(P.capsule({...manifest,credential:'not-exportable'},new Map([[asset.id,new Blob([original])]])));
});

test('chunking supports resources above the unchanged 32 MiB result limit',async()=>{
 const original=new Uint8Array(33*1024**2+3);for(let at=0;at<original.length;at+=32771)original[at]=at%251;
 const asset={role:'dataset',id:'large',name:'大数据原名.csv',bytes:original.length,sha256:sha(original)};
 const zip=await P.capsule({format:'fluxscope.project.v1',name:'分块项目',models:[],plans:[],assets:[asset]},new Map([['large',new Blob([original])]]));
 const result=await P.inspectCapsule(zip);
 assert.equal(result.manifest.assets[0].chunks.length,5);
 assert.equal(await FluxSD.hashBlob(result.assets.get('large')),asset.sha256);
});

test('signal quality and reference drift do not manufacture accuracy',()=>{
 const doc={format:'fluxscope.health.v1',fields:{arbitrary:{minimum:0,maximum:10,flat_run:3,max_rate:2}}};
 const actual=P.quality([[1],[1],[1],[null],[20],[2]],['arbitrary'],doc,[0,1,2,3,4,5]);
 assert.equal(actual.truth_evaluated,false);assert.deepEqual(actual.fields[0].issues.missing.first_rows,[3]);assert.deepEqual(actual.fields[0].issues.flat_windows.first_rows,[0]);assert.deepEqual(actual.fields[0].issues.rate_exceeded.first_rows,[5]);assert.equal(actual.fields[0].drift.state,'not_configured');
 doc.reference={sha256:'a'.repeat(64),fields:{arbitrary:{edges:[0,10],counts:[0,60,0]}}};
 assert.equal(P.quality(Array.from({length:60},()=>[5]),['arbitrary'],doc).fields[0].drift.state,'within_reference');
 assert.equal(P.quality(Array.from({length:60},()=>[50]),['arbitrary'],doc).fields[0].drift.state,'shifted');
});

test('safe transforms and alignment preserve sparse keys and original data',()=>{
 const source=[{x:0,y:2,key:100},{x:2,y:8,key:103},{x:4,y:null,key:108},{x:6,y:7,key:200}];
 const result=P.transform(source,{op:'derivative'});
 assert.deepEqual(result.map(v=>v.y),[null,3,null,null]);assert.deepEqual(result.map(v=>v.key),[100,103,108,200]);assert.equal(source[1].y,8);
 assert.throws(()=>P.transform(source,{op:'eval',script:'arbitrary code'}));
 assert.deepEqual(P.aligned([{sample_time:9,receive_time:100}],-4).points,[{sample_time:9,receive_time:100,aligned_time:5}]);
});

test('model admission uses supplied expected values and exact weight identity',()=>{
 const record={id:'RUN_fixture',status:'completed',manifest:{resources:[{role:'weight',sha256:'a'.repeat(64)},{role:'dataset',sha256:'c'.repeat(64)}]},request:{model:{outputs:[{id:'load'}]}},points:[{row:12,sample_key:99,prediction:1.125}]};
 const reference={format:'fluxscope.reference.v1',domain:'stored_prediction',weight_sha256:'a'.repeat(64),tolerances:{load:{atol:.125}},samples:[{sample_key:99,outputs:{load:1}}]};
 reference.context=P.referenceContext(record);assert.equal(P.referenceTemplate(record).samples[0].outputs.load,null);
 assert.equal(P.referenceCheck(record,reference).status,'passed');record.request.warmup=10;assert.throws(()=>P.referenceCheck(record,reference));delete record.request.warmup;
 reference.samples[0].outputs.load=2;assert.equal(P.referenceCheck(record,reference).status,'failed');
 reference.weight_sha256='b'.repeat(64);assert.throws(()=>P.referenceCheck(record,reference));
});

test('coverage and reviewed labels retain absence and never change original samples',()=>{
 const expected=['a','b','c'].map(dataset_id=>({model_id:'m',dataset_id})),records=[{model_id:'m',dataset_id:'a',status:'completed',RMSE:0,scored:20},{model_id:'m',dataset_id:'b',status:'failed'}];
 const cells=P.coverage(expected,records).cells;assert.deepEqual(cells.map(v=>v.state),['completed','failed','untested']);assert.deepEqual(cells.map(v=>v.RMSE),[0,null,null]);
 const record={points:[{row:1,features:[1]},{row:3,features:[2]}]},label={format:'fluxscope.label.v1',record_sha256:'a'.repeat(64),category:'人工范围',axis:'row',start:2,end:4,review:'reviewed',truth:0,group:'',output_id:'load'};
 const result=P.candidates(record,'a'.repeat(64),[label]);assert.deepEqual(result.candidates[0].points.map(v=>v.row),[3]);assert.equal(result.training_started,false);assert.equal(record.points[1].features[0],2);
});
