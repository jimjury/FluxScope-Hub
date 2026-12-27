/* Data-only project, health and analysis contracts. No network or model execution. */
(() => {
 'use strict';
 const LIMIT=256*1024**2, CHUNK=8*1024**2;
 const clone=v=>JSON.parse(JSON.stringify(v)), finite=Number.isFinite;
 const sha=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v);
 const modelFields=['id','name','architecture','adapter','features','outputs','output_factor','output_name','output_unit','task_profile','feature_units','options'];
 const privateFields=new Set(['password','token','compute_token','authorization','credential','secret','python','executable','plugin_path','scaler_path','weight_path','data_path','host','url','endpoint']);
 const fail=message=>{throw Error(message)};
 const name=v=>typeof v==='string'&&v.trim()&&v.length<=160&&!/[\x00-\x1f]/.test(v);
 const hash=(blob,signal)=>globalThis.FluxSD.hashBlob(blob,signal);
 const stable=v=>globalThis.FluxWorkflow.stable(v);
 function dataOnly(value,depth=0,container=null){
  if(depth>30)fail('项目结构层级过深');
  if(typeof value==='number'&&!finite(value))fail('项目含无效数值');
  if(typeof value==='string'&&value.length>16384)fail('项目文字过长');
  if(value&&typeof value==='object')for(const [key,v] of Object.entries(value)){
   if(!Array.isArray(value)&&privateFields.has(key.toLowerCase())&&!['mapping','feature_units','column_units','fields','tolerances','outputs','offset','scale'].includes(container))fail('项目包含凭据、路径或执行设置');
   dataOnly(v,depth+1,Array.isArray(value)?container:key);
  }
 }
 function validateProject(value,embedded=true){
  if(!value||value.format!=='fluxscope.project.v1'||!name(value.name))fail('项目格式或名称无效');
  if(value.admission_required!==undefined&&typeof value.admission_required!=='boolean')fail('项目准入要求无效');
  dataOnly(value);
  if(!Array.isArray(value.assets)||value.assets.length>256)fail('项目最多包含256份资源');
  const ids=new Set(),entries=new Set();let total=0;
  for(const a of value.assets){
   if(!a||!['weight','dataset','scaler'].includes(a.role)||typeof a.id!=='string'||!a.id||a.id.length>200||ids.has(a.id)||typeof a.name!=='string'||!a.name.trim()||a.name.length>1024||/[\x00-\x1f]/.test(a.name)||!sha(a.sha256)||!Number.isSafeInteger(a.bytes)||a.bytes<0||a.bytes>LIMIT)fail('项目资源声明无效');
   ids.add(a.id);total+=a.bytes;
   if(embedded){
    if(!Array.isArray(a.chunks)||!a.chunks.length||a.chunks.length>32)fail('项目资源分块无效');
    let size=0;
    for(const c of a.chunks){
     if(!c||!/^[-A-Za-z0-9_.]{1,120}$/.test(c.entry)||c.entry==='project.json'||entries.has(c.entry)||!sha(c.sha256)||!Number.isSafeInteger(c.bytes)||c.bytes<0||c.bytes>CHUNK)fail('项目分块声明重复或无效');
     entries.add(c.entry);size+=c.bytes;
    }
    if(size!==a.bytes)fail('项目资源长度不符');
   }
  }
  const configurations=value.configurations||{};if(typeof configurations!=='object'||Array.isArray(configurations)||Object.keys(configurations).some(k=>!['label','layout','health','instrument','admission','alias'].includes(k))||Object.values(configurations).reduce((n,a)=>n+(Array.isArray(a)?a.length:5001),0)>5000)fail('项目配置过多或无效');
  for(const [kind,items] of Object.entries(configurations)){const seen=new Set();for(const item of items){if(!item||!/^[A-Za-z0-9_.:-]{1,128}$/.test(item.id)||seen.has(item.id)||!item.document||typeof item.document!=='object')fail('项目配置身份无效');seen.add(item.id);if(kind==='label')validateLabel(item.document);if(kind==='health')validateHealth(item.document);}}
  if(total>LIMIT||entries.size>1024)fail('项目资源超过256MiB');
  if(!Array.isArray(value.models||[])||(value.models||[]).length>100)fail('项目模型声明无效');
  const mids=new Set();
  for(const m of value.models||[]){
   if(!m||typeof m.id!=='string'||mids.has(m.id)||Object.keys(m).some(k=>!modelFields.includes(k))||!Array.isArray(m.features)||!m.features.length||m.features.length>512||new Set(m.features).size!==m.features.length||m.features.some(f=>typeof f!=='string'||!f||f.length>128))fail('项目模型输入声明无效');
   mids.add(m.id);
  }
  if(!Array.isArray(value.plans||[])||(value.plans||[]).length>100)fail('项目方案声明无效');
  if(embedded){
   for(const a of value.assets){if(a.role==='weight'&&!mids.has(a.metadata?.model_id))fail('项目缺少模型声明');if(a.metadata?.scaler_id&&!ids.has(a.metadata.scaler_id))fail('项目缺少原训练scaler');}
   for(const p of value.plans||[]){const b=p.body||p.request||{};for(const key of ['weight_id','dataset_id'])if(b[key]&&!ids.has(b[key]))fail('项目方案缺少对应资源');if(b.model_id&&!mids.has(b.model_id))fail('项目方案缺少模型');}
  }
  return value;
 }
 async function capsule(manifest,assets,{signal,onProgress=()=>{}}={}){
  const value=clone(manifest),entries=[];
  validateProject(value,false);
  for(const [i,a] of value.assets.entries()){
   signal?.throwIfAborted();
   const blob=assets.get(a.id);if(!(blob instanceof Blob)||blob.size!==a.bytes||await hash(blob,signal)!==a.sha256)fail('项目资源已变化：'+a.name);
   a.chunks=[];
   for(let offset=0;offset<blob.size||!a.chunks.length;offset+=CHUNK){
    const part=blob.slice(offset,offset+CHUNK),entry='asset-'+a.sha256+'-'+i+'-'+a.chunks.length+'.bin';
    a.chunks.push({entry,bytes:part.size,sha256:await hash(part,signal)});entries.push({name:entry,blob:part});
    onProgress({stage:'pack',asset:i+1,assets:value.assets.length,bytes:Math.min(blob.size,offset+part.size),total:blob.size});
    await new Promise(resolve=>setTimeout(resolve,0));signal?.throwIfAborted();
   }
  }
  validateProject(value);
  const json=new Blob([JSON.stringify(value)]);
  if(json.size>2*1024**2)fail('项目清单超过2MiB');
  entries.push({name:'project.json',blob:json});
  return globalThis.FluxSD.zipBundle(entries);
 }
 const crcTable=Uint32Array.from({length:256},(_,i)=>{let c=i;for(let j=0;j<8;j++)c=(c>>>1)^((c&1)?0xedb88320:0);return c>>>0;});
 function crc32(bytes){let c=0xffffffff;for(const b of bytes)c=(c>>>8)^crcTable[(c^b)&255];return (c^0xffffffff)>>>0;}
 async function inspectCapsule(blob,{signal,onProgress=()=>{}}={}){
  if(!(blob instanceof Blob)||blob.size>LIMIT+4*1024**2||blob.size<22)fail('请选择260MiB以内的项目ZIP');
  const bytes=new Uint8Array(await blob.arrayBuffer()),v=new DataView(bytes.buffer),end=bytes.length-22;
  if(v.getUint32(end,true)!==0x06054b50||v.getUint16(end+4,true)||v.getUint16(end+6,true)||v.getUint16(end+20,true))fail('请选择本工具导出的项目ZIP');
  const count=v.getUint16(end+10,true),start=v.getUint32(end+16,true),size=v.getUint32(end+12,true);
  if(!count||count>1025||v.getUint16(end+8,true)!==count||start+size!==end)fail('项目ZIP目录无效');
  const entries=new Map(),ranges=[];let at=start,total=0;
  for(let i=0;i<count;i++){
   signal?.throwIfAborted();
   if(at+46>end||v.getUint32(at,true)!==0x02014b50)fail('项目ZIP目录损坏');
   const flags=v.getUint16(at+8,true),method=v.getUint16(at+10,true),crc=v.getUint32(at+16,true),packed=v.getUint32(at+20,true),length=v.getUint32(at+24,true),n=v.getUint16(at+28,true),extra=v.getUint16(at+30,true),comment=v.getUint16(at+32,true),local=v.getUint32(at+42,true);
   if(flags&~0x800||method!==0||packed!==length||at+46+n+extra+comment>end||local+30>start||(v.getUint32(at+38,true)>>>16&0xf000)===0xa000)fail('项目ZIP文件项无效');
   const file=new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(at+46,at+46+n));
   if(!/^[A-Za-z0-9_.-]{1,120}$/.test(file)||entries.has(file)||length>(file==='project.json'?2*1024**2:CHUNK))fail('项目ZIP文件名、大小或重复项无效');
   if(v.getUint32(local,true)!==0x04034b50||v.getUint16(local+6,true)!==flags||v.getUint16(local+8,true)!==method||v.getUint32(local+14,true)!==crc||v.getUint32(local+18,true)!==packed||v.getUint32(local+22,true)!==length||v.getUint16(local+26,true)!==n)fail('项目ZIP文件头不符');
   const localName=new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(local+30,local+30+n)),begin=local+30+n+v.getUint16(local+28,true),finish=begin+length;
   if(localName!==file||finish>start||crc32(bytes.subarray(begin,finish))!==crc)fail('项目ZIP内容校验失败');
   ranges.push([local,finish]);entries.set(file,blob.slice(begin,finish));total+=length;at+=46+n+extra+comment;
   onProgress({stage:'verify',asset:i+1,assets:count,bytes:total,total:blob.size});
   await new Promise(resolve=>setTimeout(resolve,0));
  }
  ranges.sort((a,b)=>a[0]-b[0]);
  if(at!==end||total>LIMIT+2*1024**2||ranges[0][0]!==0||ranges.some((r,i)=>i&&r[0]!==ranges[i-1][1])||ranges.at(-1)[1]!==start||!entries.has('project.json'))fail('项目ZIP范围无效');
  const manifest=validateProject(JSON.parse(await entries.get('project.json').text())),assets=new Map(),expected=new Set(['project.json']);
  for(const a of manifest.assets){
   const parts=[];
   for(const c of a.chunks){signal?.throwIfAborted();const part=entries.get(c.entry);if(!part||part.size!==c.bytes||await hash(part,signal)!==c.sha256)fail('项目分块摘要不符');parts.push(part);expected.add(c.entry);}
   const part=new Blob(parts);if(await hash(part,signal)!==a.sha256)fail('项目资源摘要不符');assets.set(a.id,part);
  }
  if(entries.size!==expected.size)fail('项目包含未声明文件');
  return {manifest,assets,sha256:await hash(blob,signal)};
 }
 function validateHealth(doc){
  if(!doc||doc.format!=='fluxscope.health.v1'||!doc.fields||Array.isArray(doc.fields)||Object.keys(doc.fields).length>512)fail('信号健康规则无效');
  for(const [key,r] of Object.entries(doc.fields)){
   if(!key||key.length>128||!r||typeof r!=='object')fail('信号健康字段无效');
   if(['minimum','maximum'].some(k=>Object.hasOwn(r,k)&&!finite(r[k]))||r.minimum!=null&&r.maximum!=null&&r.minimum>r.maximum)fail('信号量程无效');
   if(r.flat_run!=null&&(!Number.isSafeInteger(r.flat_run)||r.flat_run<2||r.flat_run>1000000)||r.max_rate!=null&&(!finite(r.max_rate)||r.max_rate<0))fail('常值或变化率规则无效');
  }
  if(doc.reference){
   if(!sha(doc.reference.sha256)||!finite(doc.reference.threshold??.25)||(doc.reference.threshold??.25)<0||(doc.reference.threshold??.25)>100)fail('参考分布声明无效');
   for(const r of Object.values(doc.reference.fields||{}))if(!Array.isArray(r.edges)||r.edges.length<2||r.edges.length>1024||r.edges.some((n,i)=>!finite(n)||i&&n<=r.edges[i-1])||!Array.isArray(r.counts)||r.counts.length!==r.edges.length+1||r.counts.some(n=>!Number.isSafeInteger(n)||n<0)||r.counts.reduce((a,b)=>a+b,0)<30)fail('参考分布区间或数量无效');
  }
 }
 function quality(rows,fields,doc,times=null){
  validateHealth(doc);
  if(!Array.isArray(rows)||rows.length>1000000||!Array.isArray(fields)||!fields.length||fields.length>512||new Set(fields).size!==fields.length||times&&times.length!==rows.length)fail('信号数据无效');
  return {format:'fluxscope.health-report.v1',truth_evaluated:false,fields:fields.map((field,col)=>{
   const r=doc.fields[field]||{},issues={missing:[],below_range:[],above_range:[],flat_windows:[],rate_exceeded:[]},values=[];let previous=null,run=0,longest=0;
   rows.forEach((row,i)=>{const v=Array.isArray(row)?row[col]:row[field];if(!finite(v)){issues.missing.push(i);previous=null;run=0;return;}
    values.push(v);if(r.minimum!=null&&v<r.minimum)issues.below_range.push(i);if(r.maximum!=null&&v>r.maximum)issues.above_range.push(i);
    run=previous!==null&&v===previous?run+1:1;longest=Math.max(longest,run);if(r.flat_run&&run===r.flat_run)issues.flat_windows.push(i-run+1);
    if(r.max_rate!=null&&previous!==null&&times&&finite(times[i])&&finite(times[i-1])&&times[i]>times[i-1]&&Math.abs((v-previous)/(times[i]-times[i-1]))>r.max_rate)issues.rate_exceeded.push(i);
    previous=v;
   });
   const ref=doc.reference?.fields?.[field];let drift={state:'not_configured',psi:null};
   if(ref){if(values.length<30)drift={state:'insufficient_samples',psi:null};else{
    const counts=Array(ref.counts.length).fill(0),total=ref.counts.reduce((a,b)=>a+b,0);
    for(const v of values){let i=0;while(i<ref.edges.length&&v>=ref.edges[i])i++;counts[i]++;}
    let psi=0;counts.forEach((n,i)=>{const a=Math.max(1e-6,ref.counts[i]/total),b=Math.max(1e-6,n/values.length);psi+=(b-a)*Math.log(b/a);});
    drift={state:psi>(doc.reference.threshold??.25)?'shifted':'within_reference',psi,reference_sha256:doc.reference.sha256};
   }}
   return {field,samples:rows.length,finite:values.length,issues:Object.fromEntries(Object.entries(issues).map(([k,v])=>[k,{count:v.length,first_rows:v.slice(0,100)}])),longest_constant:longest,drift};
  })};
 }
 function transform(points,spec){
  if(!spec||!['scale','difference','derivative','moving_mean','integral'].includes(spec.op))fail('不支持此派生运算');
  if(spec.op==='scale'&&(!finite(spec.factor??1)||!finite(spec.offset??0)||Math.abs(spec.factor??1)>1e100||Math.abs(spec.offset??0)>1e100))fail('比例或偏移无效');
  if(spec.op==='moving_mean'&&(!Number.isSafeInteger(spec.window)||spec.window<1||spec.window>10000))fail('滑动窗口须为1–10000');
  let previous=null,queue=[],total=0,integral=0;
  return points.map(row=>{
   const {x,y}=row;let value=null;
   if(!finite(x)||!finite(y)||previous&&(x<=previous.x||row.gap)){previous=null;queue=[];total=0;integral=0;}
   else{
    if(spec.op==='scale')value=y*(spec.factor??1)+(spec.offset??0);
    if(['difference','derivative'].includes(spec.op)&&previous)value=(y-previous.y)/(spec.op==='derivative'?x-previous.x:1);
    if(spec.op==='moving_mean'){queue.push(y);total+=y;if(queue.length>spec.window)total-=queue.shift();if(queue.length===spec.window)value=total/queue.length;}
    if(spec.op==='integral'){if(previous)integral+=(y+previous.y)/2*(x-previous.x);value=integral;}
    previous={x,y};
   }
   if(value!==null&&!finite(value))fail('派生数值溢出');return {...row,y:value};
  });
 }
 function aligned(points,offset,uncertainty=null){
  if(!finite(offset)||Math.abs(offset)>1e12||uncertainty!==null&&(!finite(uncertainty)||uncertainty<0||uncertainty>1e12))fail('时间偏移或不确定度无效');
  return {format:'fluxscope.alignment.v1',offset_seconds:offset,uncertainty_seconds:uncertainty,points:points.map(p=>({...p,aligned_time:finite(p.sample_time)?p.sample_time+offset:null}))};
 }
 function referenceContext(record){
  const request=record.request||{},resources=record.manifest?.resources||[],hashes=Object.fromEntries(['weight','dataset','scaler'].map(role=>[role,resources.find(r=>r.role===role)?.sha256??null]));
  if(!sha(hashes.weight)||!sha(hashes.dataset)||request.input_kind==='raw'&&!sha(hashes.scaler))fail('结果缺少原数据或训练 scaler 摘要，请重新运行并保存');
  const declared=resources.find(r=>r.role==='model')?.declaration??Object.fromEntries(modelFields.filter(k=>!['id','name'].includes(k)&&request.model?.[k]!==undefined).map(k=>[k,request.model[k]]));
  return {resources:hashes,model_declaration:declared,execution:Object.fromEntries(['mapping','targets','target_column','target_factor','input_kind','time_column','axis_column','sample_interval','warmup','max_points','group_selection','format'].filter(k=>request[k]!==undefined).map(k=>[k,request[k]]))};
 }
 function referenceTemplate(record){
  const context=referenceContext(record),outputs=record.request.model.outputs||[{id:'prediction'}],points=record.points.filter(p=>finite(p.prediction)||Object.values(p.outputs||{}).some(o=>finite(o.prediction))),step=Math.max(1,Math.floor(points.length/16));
  return {format:'fluxscope.reference.v1',domain:'stored_prediction',weight_sha256:context.resources.weight,context,tolerances:Object.fromEntries(outputs.map(o=>[o.id,{atol:0.00001,rtol:0.00001}])),samples:points.filter((_,i)=>i%step===0).slice(0,16).map(p=>({group:p.group||'',sample_key:p.sample_key??p.row,outputs:Object.fromEntries(outputs.map(o=>[o.id,null]))}))};
 }
 function referenceCheck(record,ref){
  if(record.request?.imported_result)fail('导入结果仅供查看，请用原资源重新执行后验证');
   if(stable(ref?.context)!==stable(referenceContext(record)))fail('参考集的数据、scaler、模型声明或执行参数已变化');
  const w=record.manifest?.resources?.find(r=>r.role==='weight');
  if(!ref||ref.format!=='fluxscope.reference.v1'||ref.domain!=='stored_prediction'||!sha(ref.weight_sha256)||ref.weight_sha256!==w?.sha256||record.status!=='completed'||!Array.isArray(ref.samples)||!ref.samples.length||ref.samples.length>10000)fail('参考集与当前完整模型结果不符');
  const primary=(record.request.model.outputs||[{id:'prediction'}])[0].id,index=new Map(),used=new Set(),checks=[];
  for(const p of record.points){const key=JSON.stringify([String(p.group||''),String(p.sample_key??p.row)]);if(index.has(key))fail('记录有重复样本身份');index.set(key,p);}
  for(const e of ref.samples){const key=JSON.stringify([String(e.group||''),String(e.sample_key)]),p=index.get(key);if(!p||used.has(key)||!e.outputs||!Object.keys(e.outputs).length)fail('参考样本缺失或重复');used.add(key);
   for(const [output,expected] of Object.entries(e.outputs)){const t=ref.tolerances?.[output],actual=(p.outputs?.[output]||(primary===output?p:{})).prediction;
    if(!t||!finite(expected)||!finite(t.atol)||t.atol<0||t.atol>1e100||!finite(t.rtol??0)||(t.rtol??0)<0||(t.rtol??0)>1e10)fail('参考输出或容差无效');
    checks.push({group:e.group||'',sample_key:e.sample_key,output,expected,actual:actual??null,passed:finite(actual)&&Math.abs(actual-expected)<=t.atol+(t.rtol??0)*Math.abs(expected)});
    if(checks.length>10000)fail('参考输出检查超过10000项');
   }
  }
  return {format:'fluxscope.admission.v1',status:checks.every(c=>c.passed)?'passed':'failed',weight_sha256:w.sha256,model_declaration:referenceContext(record).model_declaration,scaler_sha256:referenceContext(record).resources.scaler,run_id:record.id,checks};
 }
 function coverage(expected,records,fraction=.05){
  if(!Array.isArray(expected)||expected.length>10000||!finite(fraction)||fraction<0)fail('覆盖矩阵配置无效');
  const dims=['model_id','weight_id','dataset_id','domain','temperature','condition','output_id','unit'];
  return {format:'fluxscope.coverage.v1',aggregated_metrics:null,cells:expected.map(w=>{
   const matching=records.filter(r=>dims.every(k=>String(r[k]??'')===String(w[k]??''))),good=matching.filter(r=>r.status==='completed'&&finite(r.RMSE)&&r.scored>0),last=matching.at(-1);let state=!last?'untested':last.status==='incompatible'?'incompatible':['failed','interrupted','cancelled'].includes(last.status)?'failed':'unscored',delta=null;
   if(last&&good.includes(last)){state='completed';if(good.length>1){delta=good.at(-1).RMSE-good[0].RMSE;if(delta>Math.abs(good[0].RMSE)*fraction)state='regressed';}}
   if(new Set(good.map(r=>r.comparison_identity).filter(Boolean)).size>1){state='incompatible';delta=null;}
   return {identity:Object.fromEntries(dims.map(k=>[k,w[k]??''])),state,runs:matching.length,last_run:last?.run_id??null,RMSE:last&&good.includes(last)&&state!=='incompatible'?last.RMSE:null,delta_RMSE:delta};
  })};
 }
 function validateLabel(v){
   if(typeof v?.group!=='string'||v.group.length>512||typeof v?.output_id!=='string'||!v.output_id)fail('请选择标签的片段和预测目标');
  if(!v||v.format!=='fluxscope.label.v1'||!sha(v.record_sha256)||!name(v.category)||v.category.length>80||!['row','sample_time','receive_time'].includes(v.axis)||!finite(v.start)||!finite(v.end)||v.end<v.start||!['draft','reviewed','rejected'].includes(v.review)||v.truth!=null&&!finite(v.truth)||String(v.note||'').length>2000)fail('区间标签无效');return v;
 }
 function candidates(record,recordSHA,labels,includeDraft=false){
  if(!sha(recordSHA))fail('原记录摘要无效');
  const accepted=[];
  for(const a of labels){validateLabel(a);if(a.record_sha256!==recordSHA)fail('标签对应的原记录已变化');if(a.review!=='reviewed'&&!(includeDraft&&a.review==='draft'))continue;
   accepted.push({annotation:clone(a),points:record.points.filter(p=>String(p.group||'')===a.group&&finite(p[a.axis])&&p[a.axis]>=a.start&&p[a.axis]<=a.end)});
  }
  return {format:'fluxscope.labeled-candidates.v1',source_format:'fluxscope.record-content.v1',source_sha256:recordSHA,candidates:accepted,training_started:false};
 }
 globalThis.FluxProjectsCore={LIMIT,CHUNK,modelFields,validateProject,dataOnly,capsule,inspectCapsule,quality,transform,aligned,referenceContext,referenceTemplate,referenceCheck,coverage,validateLabel,candidates,crc32};
})();
