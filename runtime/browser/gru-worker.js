/* Exact PyTorch GRU gate convention, causal state, no future observations. */
'use strict';
let weights,features,hidden,state,model,specs,control={paused:false,stop:false,speed:'1'},running=false;
let rowKernel=null;
const f32=Math.fround;
function tensor(spec){
  const bytes=Uint8Array.from(atob(spec.data),c=>c.charCodeAt(0));
  if(bytes.byteLength%4)throw Error('权重字节长度无效');
  const view=new DataView(bytes.buffer);
  const result=Float32Array.from({length:bytes.byteLength/4},(_,i)=>view.getFloat32(i*4,true));
  if(result.length!==spec.shape.reduce((n,v)=>n*v,1))throw Error('权重尺寸无效');
  if(result.some(v=>!Number.isFinite(v)))throw Error('权重包含无效数值');
  return result;
}
function init(value){
  rowKernel=null;
  if(value.format==='fluxscope.sohuda.fp32.v1'){
    if(typeof SOHUDAKernel==='undefined')importScripts('./sohuda-kernel.js');
    features=value.features;model=value;specs=outputSpecs(value);
    if(specs.length!==1)throw Error('SOHUDA只有一个输出');
    rowKernel=new SOHUDAKernel(value,tensor);return;
  }
  if(value.format!=='fluxscope.gru.fp32.v1')throw Error('浏览器仅支持FluxScope导出的GRU权重');
  features=value.features;model=value;specs=outputSpecs(value);
  if(!Array.isArray(features)||!features.length||features.some(f=>typeof f!=='string'||!f.trim())||new Set(features).size!==features.length)throw Error('权重必须声明不同的输入特征');
  const shape=k=>value.tensors?.[k]?.shape;
  const proj=shape('proj.0.bias')?.[0], bottleneck=shape('norm.0.bias')?.[0], head=shape('head.0.bias')?.[0];
  hidden=shape('rnn.weight_hh_l0')?.[1];
  if(!Number.isInteger(hidden)||hidden<1||hidden>1024)throw Error('不支持的隐藏维数');
  const dims={'proj.0.weight':[proj,features.length],'proj.0.bias':[proj],
    'rnn.weight_ih_l0':[3*hidden,proj],'rnn.weight_hh_l0':[3*hidden,hidden],
    'rnn.bias_ih_l0':[3*hidden],'rnn.bias_hh_l0':[3*hidden],
    'norm.0.weight':[bottleneck,hidden],'norm.0.bias':[bottleneck],
    'head.0.weight':[head,bottleneck],'head.0.bias':[head],
    'head.3.weight':[specs.length,head],'head.3.bias':[specs.length]};
  weights={};
  for(const [k,axes] of Object.entries(dims)){
    if(!axes.every(a=>Number.isInteger(a)&&a>0)||JSON.stringify(shape(k))!==JSON.stringify(axes))throw Error('权重尺寸与模型输入或输出声明不一致：'+k);
    weights[k]=tensor(value.tensors[k]);
  }
  state=new Float32Array(hidden);
}
function linear(x,w,b,out){
  const y=new Float32Array(out),n=x.length;
  if(w.length!==out*n||b.length!==out)throw Error('模型结构与权重不兼容');
  for(let i=0;i<out;i++){let a=b[i];for(let j=0;j<n;j++)a+=w[i*n+j]*x[j];y[i]=a;}
  return y;
}
function infer(vector){
  if(rowKernel)return rowKernel.infer(vector);
  const w=weights;
  const u=linear(vector,w['proj.0.weight'],w['proj.0.bias'],w['proj.0.bias'].length);
  for(let i=0;i<u.length;i++)u[i]=u[i]/(1+Math.exp(-u[i]));
  const gates=linear(u,w['rnn.weight_ih_l0'],w['rnn.bias_ih_l0'],3*hidden);
  const recurrent=linear(state,w['rnn.weight_hh_l0'],w['rnn.bias_hh_l0'],3*hidden);
  const next=new Float32Array(hidden);
  for(let i=0;i<hidden;i++){
    const reset=f32(1/(1+Math.exp(-f32(gates[i]+recurrent[i]))));
    const update=f32(1/(1+Math.exp(-f32(gates[hidden+i]+recurrent[hidden+i]))));
    const candidate=f32(Math.tanh(f32(gates[2*hidden+i]+f32(reset*recurrent[2*hidden+i]))));
    next[i]=f32(f32(candidate*f32(1-update))+f32(update*state[i]));
  }
  state=next;
  const z=linear(state,w['norm.0.weight'],w['norm.0.bias'],w['norm.0.bias'].length);
  for(let i=0;i<z.length;i++)z[i]=Math.tanh(z[i]);
  const head=linear(z,w['head.0.weight'],w['head.0.bias'],w['head.0.bias'].length);
  for(let i=0;i<head.length;i++)head[i]=head[i]/(1+Math.exp(-head[i]));
  return linear(head,w['head.3.weight'],w['head.3.bias'],specs.length);
}
function numericCell(value){
  if(typeof value==='number')return Number.isFinite(value)?value:NaN;
  if(typeof value!=='string'||!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?$/.test(value.trim()))return NaN;
  const n=Number(value);
  return Number.isFinite(n)?n:NaN;
}
function outputSpecs(value){
  if(!Object.hasOwn(value,'outputs')){
    const f=numericCell(value.output_factor??100);
    if(!Number.isFinite(f)||f===0)throw Error('输出倍率必须是有限非零数值');
    return [{id:'prediction',label:value.output_name||'预测值',unit:value.output_unit??'%',factor:f}];
  }
  if(!Array.isArray(value.outputs)||!value.outputs.length)throw Error('模型必须声明至少一个输出');
  const keys=new Set();
  return value.outputs.map(s=>{
    const id=s?.id,label=s?.label??id,unit=s?.unit??'',f=numericCell(s?.factor??1);
    if(typeof id!=='string'||!/^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$/.test(id)||keys.has(id))throw Error('输出 ID 无效或重复');
    if(typeof label!=='string'||!label.trim()||typeof unit!=='string'||!Number.isFinite(f)||f===0)throw Error('输出名称、单位或倍率无效：'+id);
    keys.add(id);
    return {id,label:label.trim(),unit:unit.trim(),factor:f};
  });
}
function bindings(req,columns){
  const ids=specs.map(s=>s.id),explicit=Object.hasOwn(req,'targets');
  if(!explicit&&ids.length>1&&req.target_column)throw Error('多输出模型必须分别设置真值列');
  const rules=explicit?req.targets:req.target_column?{[ids[0]]:{column:req.target_column,factor:req.target_factor??100}}:{};
  if(!rules||typeof rules!=='object'||Array.isArray(rules))throw Error('真值绑定格式无效');
  const used=new Set();
  return Object.entries(rules).map(([id,rule])=>{
    const column=rule?.column,factor=numericCell(rule?.factor??1);
    if(!ids.includes(id)||typeof column!=='string'||!column||!Number.isFinite(factor)||factor===0)throw Error('真值列或倍率无效：'+id);
    if(used.has(column)||explicit&&(columns.includes(column)||column===req.time_column))throw Error('真值列不能重复使用：「'+column+'」');
    used.add(column);
    return {id,column,factor};
  });
}
function validateInput(req,columns,n){
  const data=req.data,time=req.time_column,rules=bindings(req,columns);
  const interval=time?1:numericCell(req.sample_interval??1);
  if(!Number.isFinite(interval)||interval<=0)throw Error('采样间隔必须为正的有限数值');
  if(new Set(columns).size!==columns.length)throw Error('每个模型输入必须对应不同的数据列');
  const scaling=columns.map((_,j)=>{
    if(req.input_kind!=='raw'||!req.scaler)return null;
    const f=features[j],offset=numericCell(req.scaler.offset?.[f]),scale=numericCell(req.scaler.scale?.[f]);
    if(!Number.isFinite(offset)||!Number.isFinite(scale)||scale===0)throw Error('归一化参数无效：'+f);
    return {offset,scale};
  });
  const rowCount=data.length,times=new Float64Array(n),truths=new Map(rules.map(r=>[r.id,new Float64Array(n)]));
  const axis=req.axis_column?new Float64Array(n):null;
  let previousTime=-Infinity,previousAxis=-Infinity;
  function invalid(i,column,role,hint){
    throw Error('第'+(i+1)+'条数据，'+role+'列「'+column+'」缺失或不是有效数值。'+hint);
  }
  for(let i=0;i<rowCount;i++){
    const row=data[i];
    if(!row||typeof row!=='object'||Array.isArray(row))throw Error('第'+(i+1)+'条数据不是有效的数据记录');
    for(let j=0;j<columns.length;j++){
      const col=columns[j],raw=numericCell(row[col]),s=scaling[j];
      if(!Number.isFinite(raw))invalid(i,col,'输入','请修正原数据；不会自动填值或删行。');
      const value=s?(raw-s.offset)/s.scale:raw;
      if(!Number.isFinite(f32(value)))throw Error('第'+(i+1)+'条数据，输入列「'+col+'」数值超出模型范围。');
    }
    for(const r of rules){
      const truth=numericCell(row[r.column])*r.factor;
      if(!Number.isFinite(truth))invalid(i,r.column,'真值','请修正真值，或选择「不提供真实值」只看预测。');
      if(i<n)truths.get(r.id)[i]=truth;
    }
    const t=time?numericCell(row[time]):i*interval;
    if(!Number.isFinite(t))invalid(i,time||'合成时间','时间','请修正数值秒；仅在数据等间隔时可改用采样间隔。');
    if(t<previousTime)throw Error('第'+(i+1)+'条数据，时间列「'+time+'」小于上一条，必须非递减。');
    if(i<n)times[i]=t;
    previousTime=t;
    if(axis){
      const x=numericCell(row[req.axis_column]);
      if(!Number.isFinite(x))invalid(i,req.axis_column,'横轴','请选择完整的数值坐标列，或留空使用样本序号。');
      if(x<previousAxis)throw Error('第'+(i+1)+'条数据，横轴列「'+req.axis_column+'」小于上一条。请使用非递减坐标，或改用样本序号；不会重排数据。');
      if(i<n)axis[i]=x;
      previousAxis=x;
    }
  }
  return {times,truths,scaling,axis};
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function replay(req){
  if(running)throw Error('已有推理正在进行');
  running=true;control={paused:false,stop:false,speed:req.speed||'1'};
  try{
    const data=req.data;
    if(!Array.isArray(data)||!data.length)throw Error('数据为空');
    init(req.model);
    const mapping=req.mapping??{};
    if(typeof mapping!=='object'||Array.isArray(mapping)||Object.keys(mapping).some(f=>!features.includes(f)))throw Error('输入映射含未声明的特征');
    const columns=features.map(f=>Object.hasOwn(mapping,f)?mapping[f]:f);
    if(columns.some(c=>typeof c!=='string'||!c.trim()))throw Error('每个模型输入都必须绑定数据列。');
    const warmup=numericCell(req.warmup??0),limit=numericCell(req.max_points??data.length);
    if(!Number.isInteger(warmup)||warmup<0)throw Error('不评分点数必须为非负整数');
    if(!Number.isInteger(limit)||limit<=0)throw Error('最大推理点数必须为正整数');
    const n=Math.min(limit,data.length);
    const {times,truths,scaling,axis}=validateInput(req,columns,n);
    const started=performance.now(),points=[],durations=[];
    const totals=new Map(specs.map(s=>[s.id,{sq:0,abs:0,scored:0}]));
    const first=specs[0].id;
    const runtime={status:'running',total:n,device:'browser-cpu',output_unit:specs[0].unit,
      outputs:specs,features,warmup,memory_sampling:'浏览器不提供可靠进程RSS，内存不显示'};
    postMessage({type:'runtime',runtime});
    const batch=[];let lastFlush=performance.now(),fastTick=performance.now(),fastBudget=0,fastMode=control.speed;
    for(let i=0;i<n;i++){
      while(control.paused&&!control.stop){await sleep(30);fastTick=performance.now();fastBudget=0;}
      if(fastMode!==control.speed){fastMode=control.speed;fastTick=performance.now();fastBudget=0;}
      if(control.stop)break;
      const row=data[i],physical=columns.map(c=>numericCell(row[c]));
      const x=Float32Array.from(physical,(v,j)=>{
        const s=scaling[j];
        return s?(v-s.offset)/s.scale:v;
      });
      const tick=performance.now(),values=infer(x),dt=performance.now()-tick,time=times[i];
      const outputs=Object.fromEntries(specs.map((s,j)=>{
        const prediction=values[j]*s.factor,truth=truths.get(s.id)?.[i]??null;
        const error=truth===null?null:prediction-truth,is_scored=truth!==null&&i>=warmup;
        if(!Number.isFinite(prediction)||error!==null&&!Number.isFinite(error))throw Error('第'+(i+1)+'条数据，输出或误差无效：'+s.id);
        const t=totals.get(s.id);
        if(is_scored){t.sq+=error*error;t.abs+=Math.abs(error);t.scored++;}
        if(!Number.isFinite(t.sq)||!Number.isFinite(t.abs))throw Error('误差累计溢出：'+s.id);
        return [s.id,{prediction,truth,error,is_scored,rmse:t.scored?Math.sqrt(t.sq/t.scored):null,mae:t.scored?t.abs/t.scored:null,scored:t.scored}];
      }));
      const p={row:i,time,...outputs[first],inference_ms:dt,memory_MiB:null,memory_peak_MiB:null,
        features:physical,...(Object.hasOwn(model,'outputs')?{outputs}:{})};
      if(req.experiment)p.group=String(row.segment),p.sample_key=row.Cycle,p.display_row=row.display_index;
      if(axis)p.axis_x=axis[i];
      points.push(p);durations.push(dt);batch.push(p);
      const fast=control.speed==='max'||control.speed==='max70';
      if(!fast||performance.now()-lastFlush>35||i===n-1){postMessage({type:'points',points:batch.splice(0)});lastFlush=performance.now();}
      if(!fast&&i<n-1){
        const nextTime=times[i+1];
        const speed=Number(control.speed),until=performance.now()+Math.max(0,nextTime-time)*1000/speed;
        if(!Number.isFinite(speed)||speed<=0)throw Error('回放速度无效');
        while(performance.now()<until){await sleep(Math.min(30,Math.max(0,until-performance.now())));if(control.stop||control.paused||control.speed!==String(speed))break;}
      }else if(i%24===0){
        await sleep(0);
        if(control.speed==='max70'){
          // Match the unthrottled path, including its normal cooperative yield.
          // Add 3/7 waiting per unit of work: work / (work + wait) = 70%.
          fastBudget+=Math.max(0,performance.now()-fastTick)*3/7;
          if(fastBudget>=12){const until=performance.now()+fastBudget;fastBudget=0;while(performance.now()<until){await sleep(Math.min(30,Math.max(0,until-performance.now())));if(control.stop||control.paused||control.speed!=='max70')break;}}
        }else fastBudget=0;
        fastTick=performance.now();
      }
    }
    if(batch.length)postMessage({type:'points',points:batch.splice(0)});
    const sorted=durations.slice().sort((a,b)=>a-b),total=durations.reduce((a,b)=>a+b,0);
    const q=p=>sorted.length?sorted[Math.round((sorted.length-1)*p)]:null;
    const target_metrics=Object.fromEntries([...totals].map(([key,{sq,abs,scored}])=>[key,{scored,RMSE:scored?Math.sqrt(sq/scored):null,MAE:scored?abs/scored:null}]));
    const summary={...runtime,status:control.stop?'stopped':'completed',processed:points.length,...target_metrics[first],target_metrics,
      inference_total_seconds:total/1000,inference_mean_ms:durations.length?total/durations.length:null,
      inference_min_ms:q(0),inference_max_ms:q(1),inference_p95_ms:q(.95),inference_p50_ms:q(.5),inference_p99_ms:q(.99),
      replay_wall_seconds:(performance.now()-started)/1000,memory_peak_MiB:null,memory_final_MiB:null,
      timing_scope:'浏览器Web Worker中的真实单点模型计算；排除播放等待、图表渲染。不是Python/CUDA性能结果。'};
    if(req.experiment){
      const groups=new Map();
      for(const p of points){if(!p.is_scored)continue;const g=groups.get(p.group)||{scored:0,sq:0,abs:0,ape:0};g.scored++;g.sq+=p.error*p.error;g.abs+=Math.abs(p.error);g.ape+=Math.abs(p.error)/Math.max(Math.abs(p.truth),1e-6)*100;groups.set(p.group,g);}
      summary.pooled_metrics={...target_metrics[first]};summary.group_selection=req.group_selection;summary.aggregation='group_macro';
      summary.group_metrics=Object.fromEntries([...groups].map(([key,g])=>[key,{scored:g.scored,RMSE:Math.sqrt(g.sq/g.scored),MAE:g.abs/g.scored,MAPE:g.ape/g.scored}]));
      const values=Object.values(summary.group_metrics);for(const k of ['RMSE','MAE','MAPE'])summary[k]=values.length?values.reduce((s,g)=>s+g[k],0)/values.length:null;
      summary.target_metrics[first]=Object.fromEntries(['RMSE','MAE','MAPE','scored'].map(k=>[k,summary[k]]));summary.state_reset='independent rows; saved preprocessing; original scored samples only';
    }
    postMessage({type:'summary',summary});
  }finally{running=false;}
}
let live=null;
function liveStart(req){
 if(running||live)throw Error('已有推理正在进行');init(req.model);
 const warmup=req.warmup??0;if(!Number.isSafeInteger(warmup)||warmup<0)throw Error('不评分点数无效');
 const columns=features.map(f=>req.mapping?.[f]||f);if(new Set(columns).size!==columns.length)throw Error('实时输入不能重复绑定');
 const scaling=features.map(f=>{if(req.input_kind!=='raw')return null;const offset=numericCell(req.scaler?.offset?.[f]),scale=numericCell(req.scaler?.scale?.[f]);if(!Number.isFinite(offset)||!Number.isFinite(scale)||scale===0)throw Error('实时原始输入缺少保存的scaler：'+f);return {offset,scale};});
 live={req,columns,scaling,row:0,last:null,started:performance.now(),total:0,min:Infinity,max:0};
 postMessage({type:'runtime',runtime:{status:'running',device:'browser-cpu',total:null,features,outputs:specs,warmup,source:'live'}});
}
function liveSamples(frames){
 if(!live||!Array.isArray(frames)||frames.length>128)throw Error('实时采样批次无效');const points=[];
 let previous=live.last;for(const frame of frames){if(!/^\d{1,20}$/.test(String(frame.seq)))throw Error('实时采样序号无效');const seq=BigInt(frame.seq);if(previous!==null&&seq!==previous+1n)throw Error('实时采样缺口，需要停止并开始新段');previous=seq;for(const c of live.columns)if(!Number.isFinite(numericCell(frame.values?.[c])))throw Error('实时输入缺失或无效');}if(live.row+frames.length>100000)throw Error('已达到本段100000点上限，请保存后开始新段');
 try{for(const frame of frames){
  if(live.row>=100000)throw Error('已达到本段100000点上限，请保存后开始新段');
  const seq=BigInt(frame.seq);if(live.last!==null&&seq!==live.last+1n)throw Error('实时采样缺口，需要停止并开始新段');
  const physical=live.columns.map(c=>numericCell(frame.values[c]));if(physical.some(v=>!Number.isFinite(v)))throw Error('实时输入缺失或无效');
  const x=Float32Array.from(physical,(v,j)=>live.scaling[j]?(v-live.scaling[j].offset)/live.scaling[j].scale:v);if(x.some(v=>!Number.isFinite(v)))throw Error('实时输入超出模型范围');
  const tick=performance.now(),values=infer(x),dt=performance.now()-tick;
  const outputs=Object.fromEntries(specs.map((spec,i)=>{const prediction=values[i]*spec.factor;if(!Number.isFinite(prediction))throw Error('实时输出数值无效');return [spec.id,{prediction,truth:null,error:null,is_scored:false,rmse:null,mae:null,scored:0}];}));
  points.push({row:live.row++,sample_key:String(seq),...Object.fromEntries(['source_id','session_id','sample_time','clock_domain','receive_time','receive_clock','source_seq','transport_session','transport_receive_time','transport_receive_clock','retained','profile_revision','calibration_versions','calibrated_values'].filter(k=>frame[k]!==undefined).map(k=>[k,frame[k]])),time:frame.time??(performance.now()-live.started)/1000,features:physical,...outputs[specs[0].id],outputs,inference_ms:dt,memory_MiB:null});live.total+=dt;live.min=Math.min(live.min,dt);live.max=Math.max(live.max,dt);live.last=seq;
 }}finally{if(points.length)postMessage({type:'points',points});}
}
function liveStop(status='stopped'){
 if(!live)return;const value=live;live=null;postMessage({type:'summary',summary:{status,processed:value.row,scored:0,RMSE:null,MAE:null,inference_total_seconds:value.total/1000,inference_mean_ms:value.row?value.total/value.row:null,inference_min_ms:value.row?value.min:null,inference_max_ms:value.row?value.max:null,replay_wall_seconds:(performance.now()-value.started)/1000,timing_scope:'live browser worker model calls only',source:'live',truth_available:false}});
}
onmessage=e=>{
 const msg=e.data;
 if(msg.type?.startsWith('live-')){try{if(msg.type==='live-start')liveStart(msg.request);else if(msg.type==='live-samples')liveSamples(msg.frames);else if(msg.type==='live-stop')liveStop(msg.status||'stopped');}catch(error){postMessage({type:'error',error:error.message});liveStop('failed');}return;}
 if(msg.type==='validate'){try{init(msg.model);postMessage({type:'validated'});}catch(error){postMessage({type:'error',error:error.message});}return;}
 if(msg.type==='control')Object.assign(control,msg.control);
 if(msg.type==='start')replay(msg.request).catch(error=>postMessage({type:'error',error:error.message}));
};
