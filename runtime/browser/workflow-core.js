/* Shared data contracts. No network, DOM, execution, or implicit unit conversion. */
(()=>{'use strict';
 const clone=value=>JSON.parse(JSON.stringify(value));
 const fields=['model_id','weight_id','dataset_id','mapping','targets','target_column','target_factor','input_kind','time_column','axis_column','sample_interval','warmup','max_points','group_selection','threads','device','speed','format','capture_only','validation_only'];
 const declarationFields=['architecture','adapter','features','outputs','output_factor','output_name','output_unit','task_profile','feature_units','options'];
 function request(value){return Object.fromEntries(fields.filter(k=>Object.hasOwn(value||{},k)).map(k=>[k,clone(value[k])]));}
 function check(body,catalog){
  const issues=[],m=catalog.models.find(v=>v.id===body.model_id),w=catalog.weights.find(v=>v.id===body.weight_id),d=catalog.datasets.find(v=>v.id===body.dataset_id);
  const add=(code,message)=>issues.push({code,message});
  if(!m)add('MODEL_MISSING','请选择已登记模型');if(!w)add('WEIGHT_MISSING','请选择已登记权重');if(!d)add('DATA_MISSING','请选择已登记数据');
  if(m&&w&&w.model_id!==m.id)add('MODEL_WEIGHT','模型和权重不对应');
  const kind=body.input_kind||'normalized';if(!['raw','normalized'].includes(kind))add('INPUT_KIND','输入数据类型无效');if(d&&['raw','normalized'].includes(d.kind)&&kind!==d.kind)add('INPUT_KIND','原始/处理数据与所选输入方式不一致');
  if(m){
   if(!Array.isArray(m.features)||!m.features.length||new Set(m.features).size!==m.features.length)add('FEATURES','模型输入声明无效');
   const columns=(m.features||[]).map(f=>body.mapping?.[f]||f);
   if(new Set(columns).size!==columns.length)add('MAPPING','不同输入不能重复绑定同一列');
   if(d?.columns)for(const col of columns)if(!d.columns.includes(col))add('COLUMN_MISSING','缺少输入列：'+col);
    for(const [i,f] of (m.features||[]).entries()){const expected=m.feature_units?.[f],actual=d?.column_units?.[columns[i]];if(expected&&actual&&String(expected).trim()!==String(actual).trim())add('UNIT','输入单位不匹配：'+f+'（'+actual+' / '+expected+'）');}
   if(m.task_profile?.id==='soh'&&w&&d&&(!w.experiment_id||w.experiment_id!==d.experiment_id))add('EXPERIMENT','请选择同一实验的数据与权重');
  }
  if(body.warmup!==undefined&&(!Number.isInteger(body.warmup)||body.warmup<0))add('WARMUP','不评分点数无效');
  if(body.sample_interval!==undefined&&(!Number.isFinite(+body.sample_interval)||+body.sample_interval<=0))add('INTERVAL','采样间隔必须为正数');
  return {compatible:!issues.length,issues,resources:{model:m,weight:w,dataset:d}};
 }
 function bindings(catalog,body){return ['models','weights','datasets'].map((group,i)=>{const role=['model','weight','dataset'][i],r=catalog[group].find(v=>v.id===body[role+'_id']);return {role,id:r?.id,name:r?.name,sha256:r?.source?.sha256||r?.sha256||null,source:r?.source?.kind||'local',metadata:role==='dataset'?Object.fromEntries(['dataset','temperature','condition','kind','column_units','experiment_id','task_profile'].filter(k=>r?.[k]!==undefined).map(k=>[k,clone(r[k])])):undefined,declaration:role==='model'?Object.fromEntries(declarationFields.filter(k=>r?.[k]!==undefined).map(k=>[k,clone(r[k])])):undefined};}).filter(r=>r.id);}
  const stable=v=>JSON.stringify(v&&typeof v==='object'?Array.isArray(v)?v.map(x=>JSON.parse(stable(x))):Object.fromEntries(Object.keys(v).sort().filter(k=>v[k]!==undefined).map(k=>[k,JSON.parse(stable(v[k]))])):v??null);
  function verifyBindings(saved,actual){for(const a of saved||[]){const b=actual.find(v=>v.role===a.role&&v.id===a.id);if(!b)throw Error('原资源不可用：'+(a.name||a.role));if(a.sha256&&b.sha256!==a.sha256)throw Error('资源内容已变化：'+(a.name||a.role));if(a.declaration&&stable(a.declaration)!==stable(b.declaration))throw Error('模型声明已变化：'+(a.name||a.id));if(a.metadata!==undefined&&stable(a.metadata)!==stable(b.metadata))throw Error('数据声明已变化：'+(a.name||a.id));}}
 function validateRecord(record){
  if(!record||typeof record!=='object'||!/^RUN_[A-Za-z0-9_-]{1,96}$/.test(record.id||'')||!record.request?.model||!Array.isArray(record.points)||record.points.length>1000000)throw Error('结果档案格式无效');
  const names=record.request.model.features;if(!Array.isArray(names)||!names.length||names.length>512||new Set(names).size!==names.length||names.some(n=>typeof n!=='string'||!n||n.length>128))throw Error('结果输入声明无效');
  const ids=new Set();for(const p of record.points){if(!Number.isSafeInteger(p.row)||p.row<0||!Array.isArray(p.features)||p.features.length!==names.length||p.features.some(v=>!Number.isFinite(v)))throw Error('结果样本无效');const key=JSON.stringify([String(p.group||''),String(p.sample_key??p.row)]);if(ids.has(key))throw Error('结果包含重复样本');ids.add(key);for(const o of Object.values(p.outputs||{prediction:p})){if(!o||typeof o!=='object'||['prediction','truth','error'].some(k=>o[k]!=null&&!Number.isFinite(o[k])))throw Error('结果数值无效');}}
  return record;
 }
 function publicRecord(record){
  validateRecord(record);const m=record.request.model;
  const model=Object.fromEntries(['id','name','architecture','adapter','features','outputs','output_factor','output_name','output_unit','task_profile','feature_units','options'].filter(k=>m[k]!==undefined).map(k=>[k,clone(m[k])]));
  const result={id:record.id,status:record.status,request:{...request(record.request),model,...(record.request.imported_result?{imported_result:true}:{})},runtime:clone(record.runtime||{}),summary:clone(record.summary||null),points:clone(record.points),display_sample:record.display_sample||null};
  // Single-output records already carry these exact values at the point root.
  // The existing archive contract accepts that primary-output representation.
  const outputIds=(m.outputs||[{id:'prediction'}]).map(o=>o.id);
  if(outputIds.length===1)for(const p of result.points){const outputs=p.outputs,primary=outputs?.[outputIds[0]];if(primary&&Object.keys(outputs).length===1&&Object.entries(primary).every(([k,v])=>Object.hasOwn(p,k)&&stable(p[k])===stable(v)))delete p.outputs;}
    for(const key of ['python','pid','root','cwd','settings','token','authorization'])delete result.runtime[key];
    if(record.experiment_context)result.experiment_context=clone(record.experiment_context);
    if(record.manifest){const v=record.manifest;result.manifest=Object.fromEntries(['format','run_id','submission_id','created_at','plan','batch','source','transport','fields','session_id','integrity','ended_at','point_count','last_sample_key','end_reason','engine','project','alias','validation','purpose','instrument','sources','alignment','source_id','calibration_versions'].filter(k=>v[k]!==undefined).map(k=>[k,clone(v[k])]));result.manifest.execution=request(v.execution||{});if(v.environment)result.manifest.environment=Object.fromEntries(['schema','component','revision','source_sha256','started'].filter(k=>v.environment[k]!==undefined).map(k=>[k,clone(v.environment[k])]));if(v.resources)result.manifest.resources=v.resources.map(r=>Object.fromEntries(['role','id','name','sha256','source','declaration','metadata'].filter(k=>r[k]!==undefined).map(k=>[k,clone(r[k])])));}
  return result;
 }
 function eta(done,total,activeMs){if(!Number.isFinite(total)||total<=done||done<8||activeMs<2000)return null;const remaining=(total-done)*activeMs/done/1000;return {min:Math.floor(remaining*.8),max:Math.ceil(remaining*1.25)};}
 class ProgressClock{
  observe(key,done,total,state,now=performance.now()){
   if(this.key!==key||done<this.done||state!=='running'||this.state!=='running'){this.key=key;this.base=done;this.elapsed=0;this.time=now;this.done=done;this.state=state;return null;}
   this.elapsed+=Math.max(0,now-this.time);this.time=now;this.done=done;return eta(done-this.base,Number.isFinite(total)?total-this.base:null,this.elapsed);
  }
 }
  class RevisionStore{
   constructor(storage,key){this.storage=storage;this.key=key;this.raw=storage.getItem(key);}
   read(){this.raw=this.storage.getItem(this.key);return this.raw?JSON.parse(this.raw):null;}
   write(value){if(this.storage.getItem(this.key)!==this.raw){const e=Error('其他页面已修改此配置，请先核对已保存内容');e.code='STORE_CONFLICT';throw e;}const raw=JSON.stringify(value);this.storage.setItem(this.key,raw);this.raw=raw;}
  }
  class Frames{
  constructor(names){if(!Array.isArray(names)||!names.length||names.length>16||new Set(names).size!==names.length||names.some(n=>typeof n!=='string'||!n||n.length>64||/[,\r\n]/.test(n)))throw Error('采样字段无效，最多16项');this.names=names;this.buffer='';this.seq=0n;this.last=null;this.format=null;this.declared=null;}
  push(text){
   this.buffer+=text;if(this.buffer.length>65536)throw Error('采样帧超过缓冲上限');const lines=this.buffer.split(/\r?\n/);this.buffer=lines.pop();const frames=[];
   for(const line of lines){
    if(!line.trim())continue;if(new TextEncoder().encode(line).length>4096)throw Error('采样行超过4096字节');const format=line.trim().startsWith('{')?'jsonl':'csv';if(this.format&&this.format!==format)throw Error('采样格式发生变化，请开始新段');this.format=format;let value,sourceSeq,metadata={};
    if(format==='jsonl'){
     const packet=JSON.parse(line);value=packet.values||packet;for(const key of ['source_id','session_id','clock_domain','receive_clock'])if(packet[key]!==undefined&&packet[key]!==null){if(typeof packet[key]!=='string'||packet[key].length>128)throw Error('采样来源声明无效');metadata[key]=packet[key];}for(const key of ['sample_time','receive_time'])if(packet[key]!==undefined&&packet[key]!==null){if(!Number.isFinite(packet[key]))throw Error('采样时间无效');metadata[key]=packet[key];}if(metadata.sample_time!==undefined&&!metadata.clock_domain)throw Error('源采样时间缺少时钟域');if(metadata.receive_time!==undefined&&!metadata.receive_clock)throw Error('接收时间缺少时钟域');if(metadata.source_id){if(this.source&&this.source!==metadata.source_id)throw Error('采样来源已变化，请开始新段');this.source=metadata.source_id;}if(packet.profile_revision!==undefined){if(!Number.isSafeInteger(packet.profile_revision)||packet.profile_revision<1||packet.profile_revision>1000000)throw Error('采样模板版本无效');metadata.profile_revision=packet.profile_revision;}for(const key of ['calibration_versions','calibrated_values'])if(packet[key]!==undefined){const map=packet[key];if(!map||typeof map!=='object'||Array.isArray(map)||Object.keys(map).length>16||Object.entries(map).some(([k,v])=>!k||k.length>64||/[\x00-\x1f]/.test(k)||(key==='calibration_versions'?(typeof v!=='string'||!v||v.length>80):!Number.isFinite(v))))throw Error('采样校准声明无效');metadata[key]=clone(map);}if(packet.source_seq!==undefined){if(typeof packet.source_seq==='number'&&!Number.isSafeInteger(packet.source_seq)||!/^\d{1,20}$/.test(String(packet.source_seq))||BigInt(packet.source_seq)>18446744073709551615n)throw Error('源采样序号无效');metadata.source_seq=String(packet.source_seq);}if(packet.retained!==undefined){if(typeof packet.retained!=='boolean')throw Error('保留消息状态无效');metadata.retained=packet.retained;}const identity=stable(Object.fromEntries(['source_id','session_id','clock_domain','profile_revision','calibration_versions'].filter(k=>metadata[k]!==undefined).map(k=>[k,metadata[k]])));if(this.identity!==undefined&&this.identity!==identity)throw Error('来源、时钟或校准声明已变化，请开始新段');this.identity=identity;const declared=packet.seq!==undefined;if(this.declared!==null&&declared!==this.declared)throw Error('采样序号声明发生变化，请开始新段');this.declared=declared;
     if(declared){if(typeof packet.seq==='number'&&!Number.isSafeInteger(packet.seq)||!/^\d{1,20}$/.test(String(packet.seq)))throw Error('采样序号无效');const seq=BigInt(packet.seq);if(seq>18446744073709551615n)throw Error('采样序号超过64位上限');if(this.last!==null&&seq!==this.last+1n)throw Error('采样出现缺口或乱序，请结束后重新开始');this.last=seq;sourceSeq=String(seq);}
    }else{const cells=line.split(',');if(this.seq===0n&&!this.headerSeen&&cells.length===this.names.length&&cells.every((v,i)=>v.trim()===this.names[i])){this.headerSeen=true;continue;}if(cells.length!==this.names.length)throw Error('串口列数与采样字段不符');value=Object.fromEntries(this.names.map((n,i)=>[n,cells[i]]));}
    const values=Object.fromEntries(this.names.map(n=>{const v=value[n];if(typeof v!=='number'&&typeof v!=='string'||typeof v==='string'&&!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?$/.test(v.trim())||!Number.isFinite(Number(v)))throw Error('采样输入无效：'+n);return [n,Number(v)];}));frames.push({seq:sourceSeq??String(this.seq),values,...metadata});this.seq++;
   }return frames;
  }
 }
 function validatePlan(value,profile){if(!value||!['fluxscope.plan.v1','fluxscope.plan.v2'].includes(value.format))throw Error('方案格式无效');const p=value.plan;if(!p||p.profile!==profile||typeof p.name!=='string'||!p.name.trim()||p.name.length>60||!p.request||!Array.isArray(p.weights)||!p.weights.length||p.weights.length>50||p.weights.some(v=>typeof v!=='string')||p.datasets!==undefined&&(!Array.isArray(p.datasets)||!p.datasets.length||p.datasets.length>50||p.datasets.some(v=>typeof v!=='string'))||p.bindings!==undefined&&(!Array.isArray(p.bindings)||p.bindings.length>200))throw Error('方案内容或任务类型无效');return {name:p.name.trim(),profile,pairing:p.pairing==='all'?'all':'associated',request:request(p.request),weights:[...new Set(p.weights)],datasets:[...new Set(p.datasets||[p.request.dataset_id])],revision:Number.isSafeInteger(p.revision)&&p.revision>0?p.revision:1,bindings:clone(p.bindings||[]),alertRule:p.alertRule?clone(p.alertRule):null};}
 const api={request,check,bindings,verifyBindings,validateRecord,publicRecord,validatePlan,stable,eta,ProgressClock,RevisionStore,Frames};
 if(typeof module!=='undefined'&&module.exports)module.exports=api;else globalThis.FluxWorkflow=api;
})();
