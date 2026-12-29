'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = (n, digits=2) => n == null || !Number.isFinite(Number(n)) ? '—' : Number(n).toLocaleString('en-US',{maximumFractionDigits:digits,minimumFractionDigits:0,useGrouping:false});
const SIGNAL_PAGE_SIZE=6, SIGNAL_PIN_LIMIT=4;
const speedValues = ['0.5','1','max70','max'];
const speedNames = ['0.5×','1×','2×','最大'];
function normalizedPlaybackSpeed(value){const v=String(value);return ({'0.1':'0.5','2':'max70','5':'max','20':'max'})[v]||(speedValues.includes(v)?v:'1');}
function setPlaybackSpeed(value){const at=speedValues.indexOf(normalizedPlaybackSpeed(value));$('speedRange').value=String(at);$('speedLabel').textContent=speedNames[at];if($('mobileSpeed'))$('mobileSpeed').value=String(at);}
const S = {view:'normalized',views:{raw:{},normalized:{}},token:'',catalog:{models:[],weights:[],datasets:[]},points:[],offset:0,run:null,active:false,paused:false,summary:null,runtime:{},total:0,events:0,started:0,timer:null,latencyTotal:0,min:Infinity,max:0,peak:null,frame:false};
const selectedModel = () => S.catalog.models.find(x=>x.id === $('modelSelect').value);
const selectedWeight = () => S.catalog.weights.find(x=>x.id === $('weightSelect').value);
const selectedData = () => S.taskController?.dataset?.()||S.catalog.datasets.find(x=>x.id === $('dataSelect').value);
const python = () => $('pythonPath')?.value.trim() || $('envSelect')?.value || 'browser';
const speed = () => speedValues[Number($('speedRange').value)];
const schema = m => Array.isArray(m?.outputs)&&m.outputs.length?
  m.outputs.map(x=>({...x,label:x.label||x.id,unit:x.unit||'',factor:x.factor??1})):
  [{id:'prediction',label:m?.output_name||'预测值',unit:m?.output_unit||'',factor:m?.output_factor??1}];
const activeSpecs = () => S.runOutputs||schema(selectedModel());
const focusSpec = () => activeSpecs().find(o=>o.id===S.targetFocus)||activeSpecs()[0];
const resultFor = (p,spec) => {
  if(!p)return {};
  if(p.outputs&&Object.hasOwn(p.outputs,spec.id))return p.outputs[spec.id]??{};
  // The compatibility fields in pre-schema runs always describe the first model output.
  return spec.id===activeSpecs()[0].id?p:{};
};
const scopedSummary = o => {
  const s=S.summary;
  if(s?.target_metrics&&Object.hasOwn(s.target_metrics,o.id))return s.target_metrics[o.id];
  return o.id===activeSpecs()[0].id?s:null;
};
// Display conversion is separate from model/label calibration and persisted metrics.
function presentation(o,mode=S.displayModes?.get(o.id)||'raw'){
  const base=o.unit||'';
  if(mode==='raw')return {factor:1/o.factor,unit:base.trim().normalize('NFKC')==='%'||o.factor!==1?'':base};
  if(mode==='ratioPercent')return {factor:100,unit:'%'};
  if(mode==='asPercent')return {factor:1,unit:'%'};
  return {factor:1,unit:base};
}
const unit = () => presentation(focusSpec()).unit;
const metricFor = o => presentation(o).unit;
const metricUnit = () => metricFor(focusSpec());
const converted = (v,o,absolute=false) => Number.isFinite(v)?v*(absolute?Math.abs(presentation(o).factor):presentation(o).factor):null;
function displayNum(v,digits=3){
  if(!Number.isFinite(v))return '—';
  const precision=Math.max(0,Math.min(3,digits)),m=Math.abs(v);
  if(m!==0&&(m<1e-3||m>=1e9)){
    const [mantissa,exponent]=v.toExponential(precision).split('e');
    return Number(mantissa)+'e'+Number(exponent);
  }
  return num(v,precision);
}
function fitCanvasText(ctx,text,width){
  if(ctx.measureText(text).width<=width)return text;
  const chars=Array.from(text);let low=0,high=chars.length;
  while(low<high){const mid=Math.ceil((low+high)/2);if(ctx.measureText(chars.slice(0,mid).join('')+'…').width<=width)low=mid;else high=mid-1;}
  return chars.slice(0,low).join('')+'…';
}
function scaleLabels(low,high,divisions){
  const step=Math.abs(high/divisions-low/divisions);
  const values=Array.from({length:divisions+1},(_,i)=>{
    const t=i/divisions,v=high*(1-t)+low*t;
    // A nearly symmetric axis can have a tiny computed midpoint; draw the actual zero grid line.
    return i>0&&i<divisions&&low<0&&high>0&&step>0&&Math.abs(v)/step<.001?0:v;
  });
  const requested=Number.isFinite(step)&&step>0?Math.max(0,1-Math.floor(Math.log10(step))):3;
  const labelsFor=(base=0)=>values.map(v=>displayNum(v-base,requested));
  let base=0,labels=labelsFor();
  if(new Set(labels).size!==labels.length&&low*high>0){
    const candidate=Number(displayNum(values[Math.floor(values.length/2)]));
    if(Number.isFinite(candidate)){
      const alternative=labelsFor(candidate);
      if(new Set(alternative).size>new Set(labels).size){base=candidate;labels=alternative;}
    }
  }
  const seen=new Set();
  return {base,ticks:values.flatMap((value,i)=>{
    if(seen.has(labels[i]))return [];
    seen.add(labels[i]);return [{value,label:labels[i]}];
  })};
}
const SIGNAL_EXPAND='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4H4v5m11-5h5v5m0 6v5h-5m-6 0H4v-5M4 4l5 5m11-5-5 5m5 11-5-5M4 20l5-5"/></svg>';
let measureReadout,readoutFitKey='';
function fitReadout(){
  const value=$('lcdValue'),unit=$('lcdUnit'),box=value.parentElement,width=box.clientWidth;
  if(!width)return;
  const style=getComputedStyle(value),max=width<170?33:38;
  const key=JSON.stringify([width,value.textContent,unit.textContent,style.fontFamily,style.fontWeight]);
  if(key===readoutFitKey)return;
  readoutFitKey=key;
  measureReadout??=document.createElement('canvas').getContext('2d');
  measureReadout.font=style.fontWeight+' '+max+'px '+style.fontFamily;
  const natural=Math.max(1,measureReadout.measureText(value.textContent).width);
  const unitStyle=getComputedStyle(unit);
  measureReadout.font=unitStyle.fontWeight+' '+unitStyle.fontSize+' '+unitStyle.fontFamily;
  const unitWidth=unit.textContent?measureReadout.measureText(unit.textContent).width+6:0;
  const stacked=unitWidth>width*.36||width-unitWidth<natural*16/max;
  box.classList.toggle('stacked',stacked);
  const available=width-(stacked?0:unitWidth)-4,limit=stacked?Math.min(max,26):max;
  unit.title=unit.textContent;
  value.style.setProperty('--lcd-fit',Math.max(8,Math.min(limit,available*max/natural))+'px');
}
const INDEX_AXIS=Object.freeze({id:'sample',name:'Index Number',value:p=>p.row+(window.FLUX_TASK_PROFILE?.axisOrigin??1)});
const dataAxis=()=>INDEX_AXIS;
const axisReadout=p=>'Index #'+displayNum(INDEX_AXIS.value(p));
function renderDisplayOptions(o,known){
  $('displayControl').classList.toggle('hidden',!known);
  const specUnit=(o.unit||'').trim().normalize('NFKC');
  const candidates=[{id:'raw',name:'原始数值'},{id:'declared',name:specUnit==='%'?'百分比':'模型单位'+(specUnit?'（'+specUnit+'）':'')}];
  if(!specUnit||['1','ratio','fraction','比例','无量纲'].includes(specUnit.toLowerCase())){
    candidates.push({id:'ratioPercent',name:'百分比 ×100'},{id:'asPercent',name:'直接标 %'});
  }
  const key=mode=>{const p=presentation(o,mode);return JSON.stringify([p.factor,p.unit.trim().normalize('NFKC')]);};
  const seen=new Set(),choices=candidates.filter(c=>{const value=key(c.id);if(seen.has(value))return false;seen.add(value);return true;});
  const previous=S.displayModes?.get(o.id)||'raw';
  const choice=choices.find(c=>c.id===previous)||choices.find(c=>key(c.id)===key(previous))||choices[0];
  S.displayModes??=new Map();S.displayModes.set(o.id,choice.id);
  options($('targetDisplay'),choices,choice.id);
  $('targetDisplay').title=choice.name+'；只改变显示，不改变推理或导出数据';
}
const displayName = value => String(value??'');
const visibleWeight = () => true;
const fold = s => String(s??'').normalize('NFKC').toLowerCase().replace(/[_\-\s]+/g,'');
function columnMatch(name,cols){
  if(!name)return '';
  if(cols.includes(name))return name;
  const matches=cols.filter(c=>fold(c)===fold(name));
  return matches.length===1?matches[0]:'';
}
async function api(path,body){
  if(path==='/api/start'&&window.FluxWorkflowUI&&!body.resource_bindings)await FluxWorkflowUI.prepare(body);
  if(path==='/api/start'&&window.FluxSubmission)return FluxSubmission.start(body,()=>apiRaw(path,body,60000));
  return apiRaw(path,body);
}
async function apiRaw(path, body,timeoutMs=0) {
  const controller=timeoutMs?new AbortController():null,timer=timeoutMs?setTimeout(()=>controller.abort(),timeoutMs):null;
  try{
  const response = await fetch(path, body === undefined ? {signal:controller?.signal} : {signal:controller?.signal,method:'POST',headers:{'Content-Type':'application/json','X-Flux-Token':S.token},body:JSON.stringify(body)});
  let value;
  try { value=await response.json(); } catch { throw new Error('本地服务没有返回有效数据。请检查启动窗口。'); }
  if (!response.ok){const error=new Error(value.error || '请求失败');error.status=response.status;throw error;}
  return value;
  }finally{if(timer)clearTimeout(timer);}
}
function toast(text, error=false) {
  const el=$('toast');el.textContent=text;el.title=text;el.classList.toggle('feedback-error',error);
  el.style.visibility='visible';el.style.opacity='1';
  clearTimeout(S.toast);S.toast=setTimeout(()=>{el.style.opacity='0';el.style.visibility='hidden';},error?11000:4500);
}
function log(text,error=false) {
  const row=document.createElement('div');row.innerHTML='<time>'+esc(new Date().toLocaleTimeString())+'</time><span>'+esc(text)+'</span>';
  if(error)row.className='error-text';$('eventLog').prepend(row);$('eventCount').textContent=++S.events;
}
const guard = fn => async (...args) => {
  const target=args[0]?.target?.closest?.('button')||args[0]?.currentTarget;
  const button=target?.tagName==='BUTTON'?target:null;
  if(button?.getAttribute('aria-busy')==='true')return;
  if(button){button.setAttribute('aria-busy','true');button.classList.add('pending');}
  try {return await fn(...args);}
  catch(e){toast(e.message,true);log(e.message,true);console.error(e);}
  finally{if(button){button.removeAttribute('aria-busy');button.classList.remove('pending');}}
};
function distinctLabels(names){
  const reserved=new Set(names), used=new Set(), counts=new Map();
  return names.map(name=>{
    let i=counts.get(name)||1, label=name;
    while(used.has(label)||(label!==name&&reserved.has(label)))label=name+'（'+(++i)+'）';
    counts.set(name,i);used.add(label);
    return label;
  });
}
function options(el, rows, value, blank) {
  el.replaceChildren();
  if(blank !== undefined)el.add(new Option(blank,''));
  const labels=distinctLabels(rows.map(row=>displayName(row.name ?? row.id ?? row)));
  rows.forEach((row,i)=>el.add(new Option(labels[i], row.id ?? row.path ?? row)));
  if(value!=null && [...el.options].some(x=>x.value===String(value)))el.value=String(value);
}
function showTab(tab) {
  S.tab=tab;
  document.body.dataset.page=tab;
  if(tab==='raw'||tab==='studio') setDataView(tab==='raw'?'raw':'normalized');
  for(const name of ['studio','raw','assets','history','guide'])$(name+'Page').classList.toggle('hidden',name!==tab);
  document.querySelectorAll('.nav').forEach(b=>{
    const active=b.dataset.tab===tab||(tab==='raw'&&b.dataset.tab==='studio');
    b.classList.toggle('active',active);
    if(active)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  $('transport').classList.toggle('hidden',tab!=='studio');
  document.body.classList.toggle('no-transport',tab!=='studio');
  $('pageTitle').textContent={studio:'推理观测台',raw:'原始数值',assets:'资源与扩展',history:'运行档案',guide:'使用指南'}[tab];
  if(tab==='raw')guard(loadRawCharts)();
  if(tab==='history')guard(loadHistory)();
  if(tab==='assets')renderLibrary();
  if(tab==='studio')scheduleDraw();
  updateDemoCard();
}

function syncSelection(origin='group', preferred){
  if(S.taskController)return S.taskController.selection(origin,preferred);
  if(S.view==='raw'||S.active||S.starting)return;
  const all=S.catalog.weights.filter(visibleWeight);
  let group=$('collectionSelect').value,mid=$('modelSelect').value,d=selectedData(),wid=$('weightSelect').value;
  if(origin==='resource'){group=preferred.collection;mid=preferred.model;wid=preferred.weight;}
  if(origin==='preferredModel'){
    mid=preferred;
    if(!all.some(w=>w.collection===group&&w.model_id===mid))group=all.find(w=>w.model_id===mid)?.collection||group;
  }
  const groups=[...new Set(all.map(w=>w.collection))];
  if(origin==='data'&&d&&d.dataset!=='custom'){
    const compatible=all.filter(w=>w.dataset===d.dataset&&w.temperature===d.temperature&&w.condition===d.condition);
    const domain=compatible.length?compatible:all.filter(w=>w.dataset===d.dataset);
    if(!domain.some(w=>w.collection===group)){
      group=domain[0]?.collection||group;
    }
  }
  if(origin==='collection')group=preferred;
  options($('collectionSelect'),groups.map(x=>({id:x,name:x})),group,groups.length?undefined:'尚未登记模型与权重');
  $('collectionSelect').disabled=!groups.length;
  group=$('collectionSelect').value;
  const groupWeights=all.filter(w=>w.collection===group);
  const supported=S.catalog.models.filter(m=>groupWeights.some(w=>w.model_id===m.id));
  options($('modelSelect'),supported.map(m=>({...m,name:m.name||m.architecture})),origin==='model'?preferred:mid,supported.length?undefined:'请先选择本地模型');
  $('modelSelect').disabled=!supported.length;
  mid=$('modelSelect').value;
  const rows=groupWeights.filter(w=>w.model_id===mid);
  if(origin==='weight')wid=preferred;
  // Explicit group/weight changes also select the corresponding test file.
  if(d?.dataset!=='custom'&&origin!=='data'&&origin!=='resource'){
    const chosen=origin==='weight'?rows.find(w=>w.id===wid):
      rows.find(w=>w.dataset===d?.dataset&&w.temperature===d?.temperature&&w.condition===d?.condition)||
      rows.find(w=>w.temperature===d?.temperature&&w.condition===d?.condition)||rows[0];
    if(chosen&&chosen.dataset!=='custom'){
      $('datasetGroup').value=chosen.dataset;
      const ds=S.catalog.datasets.filter(x=>x.dataset===chosen.dataset&&x.kind===$('inputKind').value);
      options($('dataSelect'),ds,ds.find(x=>x.temperature===chosen.temperature&&x.condition===chosen.condition)?.id,ds.length?undefined:'没有匹配的序列');
      $('dataSelect').disabled=!ds.length;
      d=selectedData();
    }
  }
  const matches=d?.dataset==='custom'||origin==='resource'?rows:rows.filter(w=>w.dataset==='custom'||w.dataset===d?.dataset&&w.temperature===d?.temperature&&w.condition===d?.condition);
  const choice=origin==='weight'||origin==='resource'?matches.find(w=>w.id===wid):matches.find(w=>w.id===wid)||matches[0];
  const names=rows.map(w=>[w.temperature!==''&&w.temperature!=null?w.temperature+'℃':'',w.condition].filter(Boolean).join(' · ')||w.name);
  options($('weightSelect'),rows.map((w,i)=>({...w,name:names[i]+(names.filter(n=>n===names[i]).length>1?' · '+(w.method||w.name):'')})),choice?.id,'先选实验分组，再选权重');
  $('weightSelect').value=choice?.id||'';
  const w=selectedWeight(),m=selectedModel();
  $('weightSelect').disabled=!rows.length;
  $('weightNote').hidden=!!w&&!w.imported&&!m?.imported;
  $('weightNote').classList.toggle('needs-attention',!w);
  $('weightNote').innerHTML=!w?(!all.length?'⚠ 尚未选择模型':'⚠ 没有匹配的权重'):
    (w.imported||m.imported?'<label class="trusted-box"><span>信任此模型 / 适配器</span><input id="trustedModel" type="checkbox" aria-describedby="modelTrustWarning"><small id="modelTrustWarning">仅运行你了解来源的模型与适配器。</small></label>':'');
  if(d){
    $('dataNote').textContent=(d.rows||0)+' 行';
    $('flowData').textContent=d.name;
    $('warmup').value=w?.warmup??d.warmup??0;
  }
  $('flowModel').textContent=m?.name||m?.architecture||'—';
  const key=[group,m?.id,w?.id,d?.id].join('|');
  if(S.selectionKey&&S.selectionKey!==key&&(S.run||S.points.length)){
    resetChartView();
    clearTimeout(S.timer);S.points=[];S.summary=null;S.run=null;S.runtime={};S.cursorRow=null;S.cursorPinned=false;
    $('resultActions').classList.add('hidden');$('chartEmpty').classList.remove('hidden');
    $('chartEmpty').querySelector('b').textContent='等待数据流入';
    S.runModel=m;S.runOutputs=null;S.runTargets=null;S.seenTruth=null;resetReadout();setStatus('ready');
    $('flowOutput').textContent='等待第一条观测';
  }
  S.selectionKey=key;S.predictionDataId=d?.id;
  buildMappings();
}
function renderModels(preferred){
  syncSelection(preferred?'preferredModel':'group',preferred);
}
function renderCollections(preferred){syncSelection(preferred?'collection':'data',preferred);}
function renderWeights(preferred){syncSelection(preferred?'weight':'group',preferred);}
function weightChanged(chooseData=true){syncSelection(chooseData?'weight':'group',$('weightSelect').value);}
function refreshDatasetGroups(preferred){
  if(S.taskController)return;
  const rows=[...new Map(S.catalog.datasets.filter(d=>d.kind===S.view).map(d=>[d.dataset,{id:d.dataset,name:d.dataset==='custom'?'用户数据':d.dataset_name||d.dataset}])).values()];
  options($('datasetGroup'),rows,preferred??$('datasetGroup').value,rows.length?'请选择数据集':'尚未登记数据文件');
  if(!$('datasetGroup').value&&rows.length)$('datasetGroup').value=rows[0].id;
  $('datasetGroup').disabled=!rows.length;
}
function setDataView(kind){
  if(kind===S.view){$('inputKind').value=kind;return;}
  const previous=S.view;
  if(previous==='normalized')S.lastPredictionForm=workspaceSnapshot().form;
  S.views[previous]={id:$('dataSelect').value,group:$('datasetGroup').value};
  S.view=kind;$('inputKind').value=kind;
  const saved=S.views[kind];
  refreshDatasetGroups(saved.group);
  renderDatasets(saved.id,{preservePrediction:kind==='normalized'&&!!saved.id&&saved.id===S.predictionDataId});
}
function renderDatasets(preferred,{preservePrediction=false}={}){
  if(S.taskController)return S.taskController.datasetSelection(preferred);
  const old=selectedData();
  const rows=S.catalog.datasets.filter(d=>d.dataset===$('datasetGroup').value&&d.kind===S.view);
  options($('dataSelect'),rows,preferred||rows.find(d=>d.id===old?.id)?.id||rows.find(d=>d.temperature===old?.temperature&&d.condition===old?.condition)?.id,rows.length?undefined:'请选择数据文件');
  $('dataSelect').disabled=!rows.length||(S.active&&S.view==='normalized');
  $('datasetGroup').disabled=![...$('datasetGroup').options].some(o=>o.value)||(S.active&&S.view==='normalized');
  dataChanged(preservePrediction&&$('dataSelect').value===preferred);
}
function dataChanged(preservePrediction=false){
  const d=selectedData();
  S.views[S.view]={id:d?.id,group:$('datasetGroup').value};
  $('sequenceLabel').textContent=S.view==='raw'?'原始数据':'处理数据';
  $('chooseLocalData').textContent=S.view==='raw'?'选择原始数据':'选择处理数据';
  if(S.view==='raw'){
    $('dataNote').classList.remove('needs-attention');
    $('dataNote').textContent=d?(d.rows||0)+' 行 · 只看曲线':'未选择原始数据';
    if(S.tab==='raw')guard(loadRawCharts)();
    return;
  }
  if(!preservePrediction)syncSelection('data');
  else if(!S.active)handleMappingState();
}
function updateDemoCard(){
  $('demoCard').classList.toggle('hidden',!S.browserEdition||!!S.userUsedPrediction||S.active||!['studio','raw'].includes(S.tab));
  $('exitDemo').classList.toggle('hidden',!S.demoBack);
  $('exitDemo').disabled=!!(S.active||S.starting||S.demoLoading);
}
async function demo(kind){
  if(S.active||S.starting||S.demoLoading||S.importing)return;
  S.demoBack??=workspaceSnapshot();
  S.demoLoading=true;updateDemoCard();
  $('demoRun').disabled=$('demoRaw').disabled=true;
  // Record the destination before closing a mobile menu can restore its old view.
  showTab(kind==='raw'?'raw':'studio');
  try{
    const d=await api('/api/demo',{});
    S.catalog=await api('/api/catalog');
    S.views.raw={id:d.raw,group:'demo'};S.views.normalized={id:d.processed,group:'demo'};
    if(kind==='raw'){
      showTab('raw');refreshDatasetGroups('demo');renderDatasets(d.raw);
      S.views.normalized={id:d.processed,group:'demo'};
      return;
    }
    showTab('studio');refreshDatasetGroups('demo');renderDatasets(d.processed);
    syncSelection('preferredModel',d.model);syncSelection('weight',d.weight);
    $('maxPoints').value='';
    await start();
  }catch(e){
    const back=S.demoBack;
    await api('/api/demo-close',{}).catch(()=>{});
    S.catalog=await api('/api/catalog').catch(()=>S.catalog);
    S.demoBack=null;clearPrediction();restoreWorkspace(back);throw e;
  }finally{
    S.demoLoading=false;$('demoRun').disabled=$('demoRaw').disabled=false;updateDemoCard();
  }
}
function workspaceSnapshot(){
  if(S.taskController)return {task:window.FLUX_TASK_PROFILE?.id,request:FluxWorkflow.request(S.taskController.capture())};
  const visible={id:$('dataSelect').value,group:$('datasetGroup').value};
  const form=S.view==='normalized'?{
    group:$('collectionSelect').value,model:$('modelSelect').value,weight:$('weightSelect').value,
    mapping:Object.fromEntries(namedInputs().map(x=>[x.name,x.column])),
    targets:currentTargets(true),time:$('timeColumn').value,warmup:$('warmup').value,max:$('maxPoints').value,
    interval:$('sampleInterval').value,speed:$('speedRange').value,speedValue:speed()
  }:S.lastPredictionForm;
  return {view:S.view,views:{...S.views,[S.view]:visible},form};
}
const WORKSPACE_KEY='FluxScope:workspace:v2:'+location.pathname+':'+(window.FLUX_TASK_PROFILE?.id||'soc');
let workspaceStore;
function readWorkspace(){workspaceStore||=new FluxWorkflow.RevisionStore(localStorage,WORKSPACE_KEY);return workspaceStore.read();}
function workspaceNotice(error){
 let bar=$('workspaceConflict');if(!bar){bar=document.createElement('div');bar.id='workspaceConflict';bar.className='connection-feedback';bar.setAttribute('role','alert');const label=document.createElement('span'),actions=document.createElement('div');actions.className='tool-actions';bar.append(label,actions);document.querySelector('.topbar').after(bar);
 const exportDraft=document.createElement('button');exportDraft.type='button';exportDraft.textContent='导出当前草稿';exportDraft.onclick=()=>{const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(workspaceSnapshot())],{type:'application/json'}));a.href=url;a.download='FluxScope-workspace-draft.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
 const useSaved=document.createElement('button');useSaved.type='button';useSaved.textContent='采用已保存配置';useSaved.onclick=async()=>{if(S.active||S.queueActive){toast('请先结束当前运行',true);return;}if(!confirm('采用已保存配置？可先导出当前草稿。'))return;try{await restoreWorkspace(readWorkspace());bar.hidden=true;}catch(e){toast(e.message,true);}};actions.append(exportDraft,useSaved);}
 bar.querySelector('span').textContent=error;bar.hidden=false;
}
addEventListener('storage',e=>{if(e.key===WORKSPACE_KEY&&workspaceStore&&e.newValue!==workspaceStore.raw)workspaceNotice('其他页面已更改上次工作配置，当前草稿保留。');});
function saveWorkspace(){
  if(S.demoBack||S.restoring||S.active||S.queueActive||window.sohProfile?.state.loading||!S.catalog)return;
  let saved;try{saved=workspaceSnapshot();}catch{return;}S.lastPredictionForm=saved.form;
  try{workspaceStore||=new FluxWorkflow.RevisionStore(localStorage,WORKSPACE_KEY);workspaceStore.write(saved);}catch(e){workspaceNotice(e.code==='STORE_CONFLICT'?e.message:'浏览器未能保存草稿，请先导出当前配置。');}
}
function restoreWorkspace(snapshot){
  if(snapshot?.task&&S.taskController){S.restoring=true;return S.taskController.restore(snapshot.request).finally(()=>{S.restoring=false;});}
  if(!snapshot?.views)return;
  S.restoring=true;
  try{
    const wanted=snapshot.view==='raw'?'raw':'normalized',saved=snapshot.form,selection=snapshot.views.normalized||{};
    S.views={raw:snapshot.views.raw||{},normalized:selection};
    S.view='normalized';$('inputKind').value='normalized';
    showTab('studio');refreshDatasetGroups(selection.group);renderDatasets(selection.id);
    if(saved){
      if(S.catalog.weights.some(w=>w.collection===saved.group))syncSelection('collection',saved.group);
      if(S.catalog.models.some(m=>m.id===saved.model))syncSelection('model',saved.model);
      if(S.catalog.weights.some(w=>w.id===saved.weight))syncSelection('weight',saved.weight);
      if(selectedData()?.id===selection.id&&selectedModel()?.id===saved.model){
        const valid=(el,value)=>{if([...el.options].some(o=>o.value===value))el.value=value;};
        inputSelectors().forEach(el=>valid(el,saved.mapping?.[el.dataset.feature]));
        valid($('timeColumn'),saved.time);bindOutputOptions(saved.targets||{},false);
        for(const [id,value] of [['warmup',saved.warmup],['sampleInterval',saved.interval],['maxPoints',saved.max]])
          if(value!=null)$(id).value=value;
        setPlaybackSpeed(saved.speedValue??['0.1','0.5','1','2','5','20','max'][Number(saved.speed)]??'1');
        handleMappingState();
      }
    }
    S.lastPredictionForm=saved;
    if(wanted==='raw')showTab('raw');
  }finally{S.restoring=false;}
}
function clearRunLink(){
  const url=new URL(location.href);
  if(url.searchParams.has('run')){url.searchParams.delete('run');history.replaceState(history.state,'',url)}
}
function clearPrediction(){
  resetChartView();clearTimeout(S.timer);
  S.points=[];S.run=null;S.summary=null;S.runtime={};S.runOutputs=null;S.runModel=null;S.runTargets=null;S.seenTruth=null;
  S.selectionKey=null;S.predictionDataId=null;S.requestWarmup=null;S.offset=0;S.total=0;S.paused=false;S.ending=false;
  S.remoteSource=null;S.remoteData=null;S.replay=null;clearRunLink();
  $('resultActions').classList.add('hidden');$('chartEmpty').classList.remove('hidden');
  $('chartEmpty').querySelector('b').textContent='导入数据和模型后开始';
  $('chartEmpty').querySelector('span').textContent=S.browserEdition?'可用上方示例，或从左侧导入自己的文件':'请先登记自己的数据和模型';
  resetReadout();setStatus('ready');scheduleDraw();
}
async function exitDemo(){
  if(!S.demoBack||S.active||S.starting)return;
  const back=S.demoBack;
  const previousTab=S.tab;showTab(back.view==='raw'?'raw':'studio');
  try{await api('/api/demo-close',{});S.catalog=await api('/api/catalog');}
  catch(e){showTab(previousTab);throw e;}
  clearPrediction();S.demoBack=null;S.userUsedPrediction=false;
  restoreWorkspace(back);updateDemoCard();renderLibrary();saveWorkspace();
  $('demoCard').scrollIntoView({block:'nearest'});
  (S.view==='raw'?$('inputKind'):$('demoRun')).focus({preventScroll:true});
}
function inputSelectors(){return [...$('featureMapping').querySelectorAll('select')];}
function targetRows(){return [...$('targetMappings').querySelectorAll('.target-binding')];}
function namedInputs(){
  const m=selectedModel();
  return inputSelectors().map((el,i)=>({name:m?.features[i]||el.dataset.feature,column:el.value}));
}
function bindOutputOptions(saved={},auto=true){
  const m=selectedModel(), d=selectedData();
  $('targetMappings').replaceChildren();
  if(!m||!d)return;
  const columns=(d.columns||[]).filter(x=>d.numeric?.[x]?.numeric_rows!==0);
  const occupied=new Set([...inputSelectors().map(el=>el.value),$('timeColumn').value]);
  const available=columns.filter(c=>!occupied.has(c));
  for(const spec of schema(m)){
    const row=document.createElement('div');row.className='target-binding two';row.dataset.target=spec.id;
    const label=document.createElement('label');label.textContent=spec.label+(spec.unit?' ('+spec.unit+')':'')+' · 真值列';
    const list=document.createElement('select');list.className='truth-column';
    const automatic=columnMatch(spec.id,available)||columnMatch(spec.label,available)||
      (!m.outputs&&available.includes(d.target)?d.target:'');
    const prev=Object.hasOwn(saved,spec.id)?saved[spec.id]:null;
    const choice=prev?prev.column:(auto?automatic:'');
    options(list,available,choice,'不提供真实值');
    label.append(list);
    const facLabel=document.createElement('label');facLabel.textContent='真值倍率';
    const factor=document.createElement('input');factor.className='truth-factor';factor.type='number';factor.step='any';
    factor.value=prev?.factor??(d.target&&choice===d.target?d.target_factor??1:1);
    factor.title='将数据列换算成图表上的单位；例如 0–1 转为 % 填 100';
    facLabel.append(factor);row.append(label,facLabel);$('targetMappings').append(row);
    list.onchange=()=>handleMappingState();
    factor.oninput=()=>handleMappingState();
  }
}
function currentTargets(includeEmpty=false){
  return Object.fromEntries(targetRows().flatMap(r=>{
    const column=r.querySelector('select').value, factor=Number(r.querySelector('input').value);
    return (column||includeEmpty)?[[r.dataset.target,{column,factor}]]:[];
  }));
}
function buildMappings() {
  const m=selectedModel(),d=selectedData(),w=selectedWeight();
  $('featureMapping').replaceChildren();
  const cols=d?.columns||[];
  for(const [i,feature] of (m?.features||[]).entries()){
    const label=document.createElement('label');label.textContent='必需输入 '+(i+1)+' · '+feature;
    const el=document.createElement('select');el.dataset.feature=feature;
    options(el,cols,columnMatch(feature,cols),'请选择数据列');
    el.onchange=()=>{bindOutputOptions(currentTargets(true));handleMappingState();};
    label.append(el);$('featureMapping').append(label);
  }
  const time=columnMatch(d?.time,cols)||columnMatch('time_s',cols)||columnMatch('Step_Runtime_sec',cols);
  options($('timeColumn'),cols,time||columnMatch('time',cols),'按采样间隔回放');
  const paths=[...new Set([...S.catalog.datasets.map(x=>x.scaler),...S.catalog.weights.map(x=>x.scaler)].filter(Boolean))];
  options($('scalerSelect'),paths.map(x=>({id:x,name:x.split('/').pop()})),d?.scaler||w?.scaler||'','不使用归一化转换');
  $('scalerSelect').disabled=$('inputKind').value==='normalized'||S.active;
  bindOutputOptions();
  handleMappingState();
}
function mappingError(){
  const m=selectedModel(),d=selectedData(),w=selectedWeight();
  if(S.view!=='normalized'||d?.kind!=='normalized')return '请选择处理数据。';
  if(!m||!w)return '请选择模型与权重。';
  const inputs=namedInputs(),missing=inputs.filter(f=>!f.column);
  if(inputs.length!==m.features.length||missing.length)return '未配齐 '+m.features.length+' 个必需输入：'+missing.map(f=>f.name).join('、');
  if(new Set(inputs.map(f=>f.column)).size!==inputs.length)return '每个必需输入必须使用不同的数据列。';
  const targets=Object.values(currentTargets()),targetNames=targets.map(t=>t.column);
  if(new Set(targetNames).size!==targets.length)return '不同输出不可重复绑定同一真值列。';
  if(targets.some(t=>!Number.isFinite(t.factor)||t.factor===0))return '真值倍率必须为有限非零数值。';
  return '';
}
function handleMappingState(){
  const m=selectedModel(),err=mappingError(),numInputs=m?.features.length||0;
  const status=$('mappingStatus');status.textContent=err||'已配齐 '+numInputs+' 个模型输入。';
  const numeric=selectedData()?.numeric;
  const flagged=[...namedInputs().map(x=>x.column),...Object.values(currentTargets()).map(x=>x.column)].filter(c=>numeric?.[c]?.missing_rows>0);
  if(!err&&flagged.length)status.textContent+=' 有空白或非数值：'+[...new Set(flagged)].join('、')+'。开始前会核验。';
  status.classList.toggle('error-text',!!err);
  const note=$('dataNote');
  note.classList.toggle('needs-attention',!!flagged.length);
  note.textContent=(selectedData()?.rows!=null?selectedData().rows+' 行 · ':'')+(err||(flagged.length?'⚠ 所选列有缺失或非数值':'已匹配 '+numInputs+' 个必需输入'));
  if(!S.active)syncReplayButton(err);
  updateScoreNote();
  if(!S.active&&!S.points.length&&!S.run){
    buildFeatureCharts(namedInputs());
    renderTargets(schema(m));
    describeSignals($('inputKind').value);
  }
}
function updateScoreNote(){
  const warmup=Number($('warmup').value),targets=Object.keys(currentTargets()).length;
  $('scoreNote').textContent=!targets?'仅预测，不计算 RMSE 或 MAE':
    '已绑定 '+targets+' 个真值'+(warmup?' · 前 '+warmup+' 点不计分':' · 从首点评分');
}
function describeSignals(kind){
  S.signalValueNote=kind==='normalized'?'显示文件中的处理数值':'显示映射后、缩放前的输入值';
}
async function loadRawCharts(){
  const d=selectedData(),key=d?JSON.stringify([d.id,d.path,d.format,python()]):null;
  const status=$('rawStatus');
  if(S.raw?.key===key&&(S.raw.loading||S.raw.data)){
    if(S.raw.data)renderRawCharts();
    return;
  }
  S.rawHidden??=new Map();
  const state={key,page:0,loading:!!d,data:null,visible:[],hidden:S.rawHidden.get(d?.id)||new Set()};
  if(d)S.rawHidden.set(d.id,state.hidden);
  S.raw=state;$('rawSearch').value='';$('rawCharts').replaceChildren();$('rawTools').classList.add('hidden');
  if(!d){
    status.textContent='请先从左侧选择原始数据，或选用已登记的原始数据。';
    return;
  }
  status.textContent='正在读取 '+d.name+'…';
  try{
    state.data=await api('/api/preview',{python:python(),data_path:d.path,format:d.format||{},chart_preview:true});
    state.source=d.name;
    state.note=d.kind==='normalized'?'处理数值 · 文件中的值，未再次归一化':'原始数值 · 文件中的值，未经模型缩放';
    if(S.raw===state&&S.tab==='raw')renderRawCharts();
  }catch(error){
    if(S.raw===state)status.textContent='预览失败：'+error.message+'。可重新选择测试序列，或切回本页重试。';
  }finally{state.loading=false;}
}
function renderRawCharts(){
  const state=S.raw,{columns,rows,shown,values}=state.data;
  const query=$('rawSearch').value.trim().normalize('NFKC').toLowerCase();
  const matching=columns.map((name,i)=>({name,i})).filter(c=>!state.hidden.has(c.name)&&c.name.normalize('NFKC').toLowerCase().includes(query));
  const pages=Math.max(1,Math.ceil(matching.length/SIGNAL_PAGE_SIZE));
  state.page=Math.max(0,Math.min(state.page,pages-1));
  state.visible=matching.slice(state.page*SIGNAL_PAGE_SIZE,(state.page+1)*SIGNAL_PAGE_SIZE).map(c=>({...c,points:values[c.i].map((v,row)=>({row,features:[v]}))}));
  $('rawTools').classList.toggle('hidden',!columns.length);
  $('rawPrev').disabled=state.page===0;$('rawNext').disabled=state.page===pages-1;
  $('rawPageCount').textContent=(matching.length?state.page+1:0)+' / '+(matching.length?pages:0)+' 页';
  $('rawStatus').textContent=state.source+' · '+state.note+' · '+(shown<rows?'前 '+shown+' / '+rows:rows)+' 行 · '+columns.length+' 个数值列'+
    (!columns.length?' · 没有可绘制的数值列':!matching.length?' · 无匹配列':' · 只预览，不运行模型');
  const grid=$('rawCharts');grid.replaceChildren();
  for(const {name,i,points} of state.visible){
    const card=document.createElement('article');card.className='card feature-chart';
    const header=document.createElement('header'),label=document.createElement('span');label.textContent=name;label.title=name;
    const detail=document.createElement('button');detail.type='button';detail.className='plot-icon signal-detail';detail.innerHTML=SIGNAL_EXPAND;
    detail.setAttribute('aria-label','放大 '+name);detail.title='放大 '+name;detail.disabled=!points.some(p=>Number.isFinite(p.features[0]));
    detail.onclick=()=>openSignalDetail({i:0,exportIndex:i,raw:true},name,points,state.note+(shown<rows?' · 文件前 '+shown+' 行':''));
    const canvas=document.createElement('canvas');canvas.id='rawCanvas'+i;canvas.setAttribute('aria-label',name);
    const close=document.createElement('button');close.type='button';close.className='plot-icon raw-close';setActionIcon(close,'eyeOff','隐藏 '+name);
    close.setAttribute('aria-label','隐藏 '+name);close.title='隐藏此曲线（可从选择数据列恢复）';
    close.onclick=()=>{state.hidden.add(name);renderRawCharts();};
    header.append(label,detail,close);card.append(header,canvas);
    if(detail.disabled){const note=document.createElement('p');note.className='muted';note.textContent='当前预览范围内没有有效值';card.append(note);}
    grid.append(card);
  }
  if(!matching.length&&columns.length){const empty=document.createElement('p');empty.className='raw-empty-selection';empty.textContent='没有显示的曲线，可通过“选择数据列”恢复。';grid.append(empty);}
  scheduleDraw();
}
function buildFeatureCharts(features) {
  const normalized=features.map(f=>typeof f==='string'?{name:f,column:f}:f);
  // Keep view choices when starting again or reopening a compatible run. Never key pins by display order.
  const key=JSON.stringify(S.runOutputs&&S.runModel?.id || selectedModel()?.id || '');
  if(S.signalView?.key!==key) {
    S.signalView={key,query:'',page:0,pins:new Set(),mode:'browse'};
    $('signalSearch').value='';
  }
  const view=S.signalView;
  view.features=normalized;
  view.pins=new Set([...view.pins].filter(name=>normalized.some(f=>f.name===name)));
  renderSignalBrowser();
}
function renderSignalBrowser() {
  const view=S.signalView;
  const {features,pins,query,mode}=view, compare=mode==='compare', total=features.length;
  const pageSize=signalPageCapacity(),large=total>pageSize;
  view.pageSize=pageSize;
  if(!large)view.mode='browse';
  const inCompare=large&&compare;
  const match=(name,word)=>{
    const raw=String(name??'').normalize('NFKC').toLowerCase();
    return raw.includes(word)||(fold(word)&&fold(raw).includes(fold(word)));
  };
  const terms=query.trim().normalize('NFKC').toLowerCase().split(/\s+/).filter(Boolean);
  const indexed=features.map((f,i)=>({...f,i}));
  const filtered=indexed.filter(f=>inCompare?pins.has(f.name):!large||terms.every(t=>match(f.name,t)||match(f.column,t)));
  const pages=Math.max(1,Math.ceil(filtered.length/pageSize));
  view.page=Math.max(0,Math.min(view.page,pages-1));
  const from=inCompare?0:view.page*pageSize;
  const shown=filtered.slice(from,from+(inCompare?SIGNAL_PIN_LIMIT:pageSize));
  view.visible=shown;
  $('signalControls').classList.toggle('hidden',!large);
  $('signalPageNav').classList.toggle('hidden',!large||inCompare||pages<2);
  $('signalSearch').classList.toggle('hidden',inCompare);
  $('signalBrowse').setAttribute('aria-pressed',String(!inCompare));
  $('signalCompare').setAttribute('aria-pressed',String(inCompare));
  $('signalCompare').textContent='对照 ('+pins.size+'/'+SIGNAL_PIN_LIMIT+')';
  $('signalPrev').disabled=view.page<=0;
  $('signalNext').disabled=view.page>=pages-1;
  $('signalPage').textContent=(view.page+1)+' / '+pages+' 页';
  $('signalPage').setAttribute('aria-label','第 '+(view.page+1)+' 页，共 '+pages+' 页');
  $('signalCount').textContent=inCompare?'对照 '+shown.length+' / '+total+' 个输入':large?
    '匹配 '+filtered.length+' / '+total+' · 当前 '+(shown.length?from+1:0)+'–'+(from+shown.length):
    '';
  $('signalEmpty').textContent=shown.length?'':!total?'导入模型后查看输入信号。':inCompare?
    '还没有固定信号。在浏览中点「固定」，可聚焦一个信号或对照最多 4 个。':'没有匹配的信号。试试模型特征名或映射列名。';
  $('signalEmpty').classList.toggle('hidden',!!shown.length);
  const charts=$('featureCharts');
  charts.dataset.mode=inCompare?'compare':'browse';
  charts.replaceChildren();
  shown.forEach(f=>{
    const c=document.createElement('article');c.className='feature-chart';
    const title=f.column&&f.column!==f.name?f.name+' ← '+f.column:f.name;
    c.innerHTML='<header><span title="'+esc(title)+'">'+esc(title)+'</span><b id="featureValue'+f.i+'">—</b>'+
      (large?'<button type="button" class="signal-pin"></button>':'')+'<button type="button" class="plot-icon signal-detail">'+SIGNAL_EXPAND+'</button>'+
      '</header><canvas id="featureCanvas'+f.i+'" aria-label="'+esc(title)+'"></canvas>';
    if(large){
      const button=c.querySelector('button'), pinned=pins.has(f.name);
      button.value=String(f.i);button.textContent=pinned?'已固定':'固定';
      button.setAttribute('aria-pressed',String(pinned));button.setAttribute('aria-label','固定 '+title+' 到对照');
      button.onclick=()=>{
        if(pins.has(f.name))pins.delete(f.name);
        else if(pins.size<SIGNAL_PIN_LIMIT)pins.add(f.name);
        else {toast('最多固定 '+SIGNAL_PIN_LIMIT+' 个信号，请先取消一个。');return;}
        renderSignalBrowser();
        (charts.querySelector('button[value="'+f.i+'"]')||$('signalCompare')).focus();
      };
    }
    const detail=c.querySelector('.signal-detail');
    detail.setAttribute('aria-label','放大 '+title);detail.title='放大 '+title;
    detail.onclick=()=>openSignalDetail(f,title);
    charts.append(c);
  });
  scheduleDraw();
}
function pointAtRow(points,row) {
  if(row==null||!points.length)return null;
  const guess=points[row-points[0].row];
  return guess?.row===row?guess:points.find(p=>p.row===row);
}
function updateSignalValues(point){
  for(const f of S.signalView?.visible||[]) {
    $('featureValue'+f.i).textContent=displayNum(point?.features?.[f.i]);
  }
}
function bindSignalBrowser(){
  const selectMode=mode=>{
    if(!S.signalView||S.signalView.mode===mode)return;
    if(!S.cursorPinned)S.cursorRow=null;
    S.signalView.mode=mode;S.signalView.page=0;renderSignalBrowser();
  };
  $('signalBrowse').onclick=()=>selectMode('browse');
  $('signalCompare').onclick=()=>selectMode('compare');
  $('signalSearch').oninput=()=>{
    if(!S.signalView)return;
    S.signalView.query=$('signalSearch').value;S.signalView.page=0;renderSignalBrowser();
  };
  $('signalPrev').onclick=()=>{S.signalView.page--;renderSignalBrowser();};
  $('signalNext').onclick=()=>{S.signalView.page++;renderSignalBrowser();};
}
function requestBody() {
  const err=mappingError();if(err)throw new Error(err);
  const mapping=Object.fromEntries(namedInputs().map(x=>[x.name,x.column]));
  const d=selectedData(),m=selectedModel(),w=selectedWeight(),targets=currentTargets();
  const warmup=Number($('warmup').value);
  if(!Number.isInteger(warmup)||warmup<0)throw new Error('不评分点数必须为非负整数。');
  return {python:python(),model_id:m.id,weight_id:w.id,dataset_id:d.id,mapping,targets,
    input_kind:'normalized',scaler_path:'',
    time_column:$('timeColumn').value,warmup,max_points:$('maxPoints').value?Number($('maxPoints').value):null,
    sample_interval:Number($('sampleInterval').value),threads:Number($('threads')?.value||1),device:$('deviceSelect')?.value||'cpu',
    speed:speed(),format:d.format||{},trusted_model:$('trustedModel')?.checked||false};
}
const targetTitle = (o, known=true) => known ? o.label+' 预测轨迹' : '预测轨迹';
const TARGET_PAGE_SIZE=3;
const formatTargetValue=(v,o)=>Number.isFinite(converted(v,o))?displayNum(converted(v,o))+(presentation(o).unit?' '+presentation(o).unit:''):'—';
const targetDisplayName=o=>o.label+(o.label!==o.id?' ('+o.id+')':'')+(o.unit?' · '+o.unit:'');
function truthBinding(o){
  const targets=S.runTargets??currentTargets();
  return Object.hasOwn(targets,o.id)?targets[o.id]?.column:'';
}
function truthCaption(o){
  const column=truthBinding(o);
  if(column)return '真值列：'+column;
  if(S.seenTruth?.has(o.id))return '真值来自历史记录';
  return '未绑定真值 · 仅预测';
}
function hasTruth(o){return !!truthBinding(o)||!!S.seenTruth?.has(o.id);}
// Series identities are stable across focus, pagination and PNG; truth is always dashed.
const curveVisibility={prediction:true,truth:true,warmup:true};
function warmupCount(){return Math.max(0,Number(S.requestWarmup??$('warmup').value)||0)}
function syncCurveControls(){
  for(const [id,key] of [['mainPredLegend','prediction'],['mainTruthLegend','truth'],['warmupCurve','warmup']])
    $(id)?.setAttribute('aria-pressed',String(curveVisibility[key]));
  const w=$('warmupCurve');if(w){w.disabled=warmupCount()===0||!curveVisibility.prediction;
  w.title='显示/隐藏前 '+warmupCount()+' 个初始化预测点（仅图形，不改变评分）';}
  $('mainPredLegend').title='显示/隐藏所有预测曲线';$('mainTruthLegend').title='显示/隐藏所有真实值曲线';
}
function seriesTone(o,kind){
  const index=Math.max(0,activeSpecs().findIndex(x=>x.id===o.id));
  return '--'+kind+'-'+(index%8+1);
}
function setSeriesLegend(el,o,kind,known=true){
  const role=kind==='forecast'?'预测':'真值', label=known?role+' · '+o.label:(kind==='forecast'?'预测值':'真实值');
  el.style.setProperty('--curve', 'var('+seriesTone(o,kind)+')');
  el.title=label;
  const text=el.querySelector('span')||el.appendChild(document.createElement('span'));
  text.textContent=label;
  el.dataset.short=kind==='forecast'?'预测':'真值';
}
function seriesColors(css,o){
  return {
    forecast:css.getPropertyValue(seriesTone(o,'forecast')).trim(),
    truth:css.getPropertyValue(seriesTone(o,'actual')).trim()
  };
}
function renderTargets(specs, known=!!(S.runOutputs||selectedModel())){
  const key=JSON.stringify([S.runOutputs?S.runModel?.id:selectedModel()?.id,specs.map(o=>o.id)]);
  if(S.targetKey!==key){S.targetKey=key;S.targetFocus=specs[0].id;S.targetPage=0;S.displayModes=new Map();}
  $('targetNavigation').classList.toggle('hidden',specs.length<2);
  $('targetTotal').textContent=specs.length+' 个模型输出 · 切换仅影响显示';
  options($('targetFocus'),specs.map(o=>({id:o.id,name:targetDisplayName(o)})),S.targetFocus);
  const main=focusSpec();
  $('targetFocus').title=targetDisplayName(main);
  setSeriesLegend($('mainPredLegend'),main,'forecast',known);
  setSeriesLegend($('mainTruthLegend'),main,'actual',known);
  $('mainPredLegend').querySelector('span').textContent='预测值';
  $('mainTruthLegend').querySelector('span').textContent='真实值';
  $('chartHeading').textContent='预测轨迹';
  $('readoutTitle').textContent='当前预测';
  $('readoutTitle').title=known?targetDisplayName(main):'当前预测';
  $('lcdUnit').textContent=unit();renderDisplayOptions(main,known);
  $('mainChart').setAttribute('aria-label',main.label+' 的预测轨迹');
  document.querySelectorAll('.metric-unit').forEach(el=>el.textContent=metricUnit());
  const others=specs.filter(o=>o.id!==main.id),pages=Math.max(1,Math.ceil(others.length/TARGET_PAGE_SIZE));
  S.targetPage=Math.min(S.targetPage??0,pages-1);
  $('targetPages').classList.toggle('hidden',pages===1);
  $('targetPrev').disabled=S.targetPage===0;
  $('targetNext').disabled=S.targetPage>=pages-1;
  $('targetPage').textContent=(S.targetPage+1)+' / '+pages+' 页';
  S.visibleTargets=others.slice(S.targetPage*TARGET_PAGE_SIZE,(S.targetPage+1)*TARGET_PAGE_SIZE);
  $('extraTargets').replaceChildren();
  S.visibleTargets.forEach((o,i)=>{
    const card=document.createElement('article');card.className='card target-card';
    const u=presentation(o).unit,heading=targetTitle(o)+(u?' · '+u:'');
    card.innerHTML='<div class="card-head"><h3>'+esc(heading)+'</h3><div class="target-actions">'+
      '<button class="secondary target-activate" type="button">设为主图</button><button class="symbol-button target-save" type="button" aria-label="保存曲线 PNG" title="保存曲线 PNG">'+actionIconMarkup('image')+'</button></div></div>'+
      '<div class="target-meta"><span class="legend pred"></span><span class="legend truth" id="targetTruthLegend'+i+'">真实值</span>'+
      '<span class="target-source" id="targetSource'+i+'"></span></div>'+
      '<canvas id="targetCanvas'+i+'" tabindex="0" data-target-index="'+i+'" aria-label="'+esc(o.label)+' 的预测轨迹"></canvas>'+
      '<p class="target-metrics" id="targetMetrics'+i+'"></p>';
    setSeriesLegend(card.querySelector('.legend.pred'),o,'forecast');
    setSeriesLegend(card.querySelector('.legend.truth'),o,'actual');
    card.querySelector('.target-save').onclick=()=>savePlot('targetCanvas'+i,o);
    card.querySelector('.target-activate').onclick=()=>{switchTarget(o.id);$('targetFocus').focus({preventScroll:true});$('targetNavigation').scrollIntoView({block:'nearest'});};
    $('extraTargets').append(card);
  });
  renderFocusReadout(S.points[S.points.length-1]);scheduleDraw();
}
function switchTarget(id){
  if(!activeSpecs().some(o=>o.id===id)||id===focusSpec().id)return;
  // Keep the pinned row when comparing the same instant across targets.
  S.targetFocus=id;S.targetPage=0;renderTargets(activeSpecs());
}
function savePlot(id,o,signal=null){
  draw();const source=$(id);if(!source?._chart?.points.length){toast('暂无曲线可导出，请先运行。');return;}
  const c=document.createElement('canvas'),ratio=window.devicePixelRatio||1;
  const p=pointAtRow(source._chart.points,o?S.cursorPinned?S.cursorRow:null:signal.pinned?signal.cursor:null);
  const extra=p?23:0;
  c.width=source.width;c.height=source.height+Math.round((50+extra)*ratio);
  const ctx=c.getContext('2d'),css=getComputedStyle(document.documentElement);
  ctx.scale(ratio,ratio);const w=c.width/ratio,h=c.height/ratio;
  ctx.fillStyle=css.getPropertyValue('--panel').trim();ctx.fillRect(0,0,w,h);
  ctx.fillStyle=css.getPropertyValue('--text').trim();ctx.font='14px sans-serif';
  const u=o?presentation(o).unit:'';ctx.fillText((o?targetTitle(o):signal.title)+(u?' ('+u+')':'')+' · 横轴：'+dataAxis().name,12,20,w-24);
  ctx.font='12px sans-serif';
  if(o){
    const colors=seriesColors(css,o);
    const sample=(x,stop,color,dash,label)=>{
      const length=stop-x;if(length<42)return;
      ctx.strokeStyle=color;ctx.lineWidth=2;ctx.setLineDash(dash);ctx.beginPath();ctx.moveTo(x,35);ctx.lineTo(x+21,35);ctx.stroke();ctx.setLineDash([]);
      ctx.fillText(label,x+26,39,length-27);
    };
    const pred=curveVisibility.prediction,truth=curveVisibility.truth&&hasTruth(o);
    const label='预测 · '+o.label+(!curveVisibility.warmup?'（隐藏初始化）':'');
    if(pred&&truth){const split=Math.min(w-100,Math.max(140,w*.57));sample(12,split-5,colors.forecast,[],label);sample(split,w-12,colors.truth,[5,4],'真值 · '+o.label);}
    else if(pred)sample(12,w-12,colors.forecast,[],label);
    else if(truth)sample(12,w-12,colors.truth,[5,4],'真值 · '+o.label);
  }else ctx.fillText(signal.note||S.signalValueNote||'',12,39,w-24);
  if(p)ctx.fillText(o?pointDetails(p,o):axisReadout(p)+' · 数值 '+displayNum(p.features?.[signal.feature.i]),12,58,w-24);
  ctx.drawImage(source,0,50+extra,source.width/ratio,source.height/ratio);
  const a=document.createElement('a');a.download='FluxScope_'+(signal?.feature.raw?'preview':S.run||'chart')+'_'+(o?o.id:'input_'+((signal.feature.exportIndex??signal.feature.i)+1))+(o&&S.overviewZoom?.range?'_zoom':'')+'.png';
  a.href=c.toDataURL('image/png');a.click();toast('曲线已下载');
}
function pointError(point,o){
  const p=resultFor(point,o),error=converted(p.error,o),u=metricFor(o);
  return Number.isFinite(error)?(error>0?'+':'')+displayNum(error)+(u?' '+u:''):'—';
}
function pointDetails(point,o){
  const p=resultFor(point,o);
  return axisReadout(point)+' · 预测 '+formatTargetValue(p.prediction,o)+
    (hasTruth(o)?' · 真值 '+(Number.isFinite(p.truth)?formatTargetValue(p.truth,o):'此时刻无真值'):' · 未绑定真值')+
    ' · 误差 '+pointError(point,o)+(Number.isFinite(p.truth)&&!p.is_scored?' · 不计分':'')+' · 样本 #'+(point.row+1);
}
function renderTargetCharts(point,pinned){
  const main=focusSpec();
  $('mainTruthLegend').classList.toggle('hidden',!hasTruth(main));
  syncCurveControls();
  $('targetInspect').classList.toggle('hidden',!pinned||!!S.floatTip);
  $('targetInspect').textContent=pinned&&!S.floatTip?pointDetails(point,main):'';
  const tip=$('chartTip');
  tip.hidden=!S.floatTip||!pinned;
  if(pinned&&S.floatTip){
    $('chartTipValues').textContent=pointDetails(point,main);
    positionChartTip();
  }
  $('clearTargetCursor').classList.toggle('hidden',!pinned||!!S.floatTip);
  S.visibleTargets?.forEach((o,i)=>{
    const p=resultFor(point,o),metric=scopedSummary(o),u=metricFor(o);
    $('targetTruthLegend'+i).classList.toggle('hidden',!hasTruth(o));
    $('targetTruthLegend'+i).classList.toggle('curve-muted',!curveVisibility.truth);
    $('targetCanvas'+i)?.closest('.target-card')?.querySelector('.legend.pred')?.classList.toggle('curve-muted',!curveVisibility.prediction);
    $('targetSource'+i).textContent=truthCaption(o);
    const values=point?(pinned?axisReadout(point)+' · ':'最新 · ')+'预测 '+formatTargetValue(p.prediction,o)+
      (hasTruth(o)?' · 真值 '+(Number.isFinite(p.truth)?formatTargetValue(p.truth,o):'此时刻无真值'):''):'等待预测';
    $('targetMetrics'+i).textContent=values+
      ' · RMSE '+displayNum(converted(metric?.RMSE??p.rmse,o,true),2)+(u?' '+u:'')+' · MAE '+displayNum(converted(metric?.MAE??p.mae,o,true),2)+(u?' '+u:'')+
      ' · 已评分 '+(metric?.scored??p.scored??0)+' 点'+(pinned?' · 误差 '+pointError(point,o):'');
  });
}
function renderFocusReadout(point){
  const o=focusSpec(),p=resultFor(point,o),m=scopedSummary(o),u=metricUnit();
  $('lcdValue').textContent=displayNum(converted(p.prediction,o));fitReadout();
  $('truthValue').textContent=Number.isFinite(p.truth)?formatTargetValue(p.truth,o):'—';
  $('errorValue').textContent=Number.isFinite(converted(p.error,o))?(converted(p.error,o)>0?'+':'')+displayNum(converted(p.error,o))+(u?' '+u:''):'—';
  $('rmseValue').textContent=displayNum(converted(m?.RMSE??p.rmse,o,true),2);
  $('maeValue').textContent=displayNum(converted(m?.MAE??p.mae,o,true),2);
  $('rmseCaption').textContent='已评分 '+(m?.scored??p.scored??0)+' 点';
  $('maeCaption').textContent=hasTruth(o)?'按当前目标评分点计算':'未绑定真值，仅执行推理';
  if(point){
    const terminal={completed:'已完成',stopped:'已结束',failed:'运行失败',interrupted:'运行中断'};
    $('lcdState').textContent=S.paused?'已暂停':S.ending?'正在结束':terminal[S.summary?.status]||
      (p.is_scored?'正在评分':Number.isFinite(p.truth)?'初始化 · 不评分':'仅预测 · 不评分');
    $('flowOutput').textContent=o.label+' · '+formatTargetValue(p.prediction,o)+' · 第'+(point.row+1)+'点';
  }
}
function setStatus(status) {
  const labels={ready:'准备就绪',loading:'载入环境与模型',running:'正在逐点推理',finalizing:'正在保存结果',paused:'已暂停',stopping:'正在结束',completed:'推理完成',stopped:'已结束 · 部分结果',failed:'运行失败',interrupted:'运行中断'};
  const title=labels[status]||labels.ready;
  if($('runBadge'))$('runBadge').querySelector('b').textContent=title;
  $('transportTitle').textContent=title;$('lcdState').textContent=title;
  document.body.classList.toggle('running',['running','loading','paused','stopping','finalizing'].includes(status));
  document.body.classList.toggle('paused',status==='paused');
}
function lockControls(locked) {
  if(!locked&&S.taskController){S.taskController.lock();return;}
  document.querySelectorAll('.config-panel select,.config-panel input,.config-panel button,#advancedBody select,#advancedBody input,#advancedBody button').forEach(el=>{if(el.id!=='inputKind')el.disabled=locked||(S.browserEdition&&el.id==='envSelect');});
  $('startBtn').disabled=locked;$('stopBtn').disabled=!locked;$('pauseBtn').disabled=!locked;
  if(!locked){
    for(const id of ['collectionSelect','modelSelect','weightSelect','datasetGroup','dataSelect'])$(id).disabled=![...$(id).options].some(o=>o.value);
    $('scalerSelect').disabled=$('inputKind').value==='normalized';syncReplayButton();
  }
}
async function start() {
  if(S.queueActive||S.active||S.starting||S.preparing||S.loadingRun)return;
  if(S.remoteSource?.id===S.run&&S.remoteData)return startReplay();
  const body=requestBody();
  if(window.FluxWorkflowUI){S.preparing=true;try{await FluxWorkflowUI.prepare(body);}finally{S.preparing=false;}}
  if((selectedWeight().imported||selectedModel().imported)&&!body.trusted_model)throw new Error('请在模型说明中确认你信任此导入模型。');
  S.remoteSource=null;S.remoteData=null;S.replay=null;clearRunLink();$('chartWindow').value='all';
  resetChartView();S.cursorRow=null;S.cursorPinned=false;S.points=[];S.offset=0;S.summary=null;S.runtime={};S.total=body.max_points?Math.min(body.max_points,selectedData().rows):selectedData().rows;
  S.latencyTotal=0;S.min=Infinity;S.max=0;S.peak=null;S.runModel=structuredClone(selectedModel());S.runOutputs=schema(S.runModel);S.requestWarmup=body.warmup;S.runTargets=body.targets;S.seenTruth=new Set();S.started=Date.now();S.pausedMs=0;
  $('resultActions').classList.add('hidden');$('chartEmpty').classList.remove('hidden');$('chartEmpty').querySelector('b').textContent='正在载入推理环境';
  describeSignals(body.input_kind);buildFeatureCharts(namedInputs());renderTargets(S.runOutputs);resetReadout();lockControls(true);$('pauseBtn').disabled=$('stopBtn').disabled=true;setStatus('loading');showTab('studio');
  const weightName=selectedWeight().name;
  S.starting=true;S.ending=false;
  try{
    const result=await api('/api/start',body);S.run=result.id;S.active=true;S.paused=false;S.userUsedPrediction=true;updateDemoCard();
    $('pauseBtn').disabled=$('stopBtn').disabled=false;
    $('pauseBtn').textContent='Ⅱ 暂停';log('运行 '+result.id+'；'+weightName);
    if(S.runModel.adapter==='builtin'&&['CNN','TCN','Transformer'].includes(S.runModel.architecture))log('此模型按当前历史前缀计算，长序列可能更慢。');
    poll(result.id);
  }catch(e){lockControls(false);setStatus('failed');throw e;}finally{S.starting=false;syncReplayButton();updateDemoCard();}
}
function syncReplayButton(err){
  if(S.queueActive){$('startBtn').disabled=true;return}if(S.taskController)return S.taskController.lock();
  document.dispatchEvent(new Event('fluxscope-run-change'));
  const remote=!!(S.remoteSource?.id===S.run&&S.remoteData);
  $('startBtn').textContent=remote?'▶ 回放云端结果':'▶ 执行推理';
  $('startBtn').disabled=!!(S.active||S.starting||S.loadingRun||(remote?!S.remoteData.length:(err??mappingError())));
  if($('remoteDelete'))$('remoteDelete').disabled=!!(S.active||S.loadingRun||S.deletingRemote||!$('remoteRunSelect').value);
  if($('remoteLocal'))$('remoteLocal').disabled=!!(S.active||S.loadingRun||!remote);
}
function clearRemoteView(){
  if(S.queueActive||S.active||S.starting||S.loadingRun)return;
  clearTimeout(S.timer);S.remoteSource=null;S.remoteData=null;S.replay=null;
  S.run=null;S.points=[];S.summary=null;S.runtime={};S.runOutputs=null;S.runModel=null;S.runTargets=null;S.requestWarmup=null;S.seenTruth=null;S.total=0;S.offset=0;S.cursorRow=null;S.cursorPinned=false;
  if($('remoteRunSelect'))$('remoteRunSelect').value='';
  if(new URLSearchParams(location.search).has('run')){const u=new URL(location.href);u.searchParams.delete('run');history.replaceState(history.state,'',u)}
  resetChartView();$('resultActions').classList.add('hidden');$('chartEmpty').classList.remove('hidden');$('chartEmpty').querySelector('b').textContent='等待数据流入';
  resetReadout();$('progressText').textContent='0 / —';$('transportSubtitle').textContent='等待开始推理';setStatus('ready');lockControls(false);handleMappingState();scheduleDraw();return S.taskController?.clearLocalView?.();
}
function replayProgress(){
  const r=S.replay,source=S.remoteData||[],n=S.points.length;
  if(n){updateReadout();if(S.summary)renderSummary();}
  $('progressText').textContent=n.toLocaleString()+' / '+source.length.toLocaleString();
  const ratio=source.length?100*n/source.length:0;
  $('progressPercent').textContent=num(ratio,1)+'%';$('progressBar').value=ratio;
  if(r){$('lcdState').textContent=S.paused?'回放暂停':'正在回放';$('transportTitle').textContent=S.paused?'云端回放暂停':'正在回放云端结果';}
  $('chartEmpty').classList.toggle('hidden',n>0);scheduleDraw();
}
function finishReplay(stopped=false){
  clearTimeout(S.timer);S.replay=null;S.active=false;S.paused=false;S.ending=false;
  S.points=S.remoteData.slice();S.offset=S.points.length;S.total=S.points.length;
  resetChartView();$('chartWindow').value='all';lockControls(false);setStatus(S.summary?.status||'completed');
  $('pauseBtn').textContent='Ⅱ 暂停';$('resultActions').classList.remove('hidden');
  $('transportTitle').textContent=stopped?'已结束回放':'云端回放完成';
  $('transportSubtitle').textContent='已保存结果 · 未重新计算或下载';
  replayProgress();syncReplayButton();
}
function replayTick(r){
  if(S.replay!==r||S.paused)return;
  const now=performance.now(),dt=Math.max(0,Math.min(250,now-r.last));r.last=now;
  const data=S.remoteData,n=data.length,rate=speed();
  let next=r.index;
  if(rate==='max'||rate==='max70'){const step=Math.max(1,Math.ceil(n/75));r.fastCredit=(r.fastCredit||0)+step*(rate==='max70'?.7:1);const count=Math.floor(r.fastCredit+1e-9);r.fastCredit=Math.max(0,r.fastCredit-count);next=Math.min(n,r.index+count);r.elapsed=Math.max(r.elapsed,r.times[next-1]||0);}
  else{r.fastCredit=0;r.elapsed+=dt*Number(rate)/1000;while(next<n&&r.times[next]<=r.elapsed)next++;}
  if(next>r.index){for(let i=r.index;i<next;i++)S.points.push(data[i]);r.index=next;replayProgress();}
  if(r.index===n){finishReplay();return}
  S.timer=setTimeout(()=>replayTick(r),40);
}
function startReplay(){
  if(S.active||!S.remoteData?.length)return;
  const data=S.remoteData,first=data[0],step=Number(S.remoteSource?.interval)||1;
  const useTime=data.every((p,i)=>Number.isFinite(p.time)&&(i===0||p.time>=data[i-1].time));
  const times=data.map(p=>useTime?p.time-first.time:(p.row-first.row)*step);
  resetChartView();S.cursorRow=null;S.cursorPinned=false;S.points=[];S.offset=0;S.total=data.length;S.active=true;S.paused=false;S.ending=false;
  S.replay={index:0,elapsed:0,last:performance.now(),times};
  $('chartWindow').value='all';$('resultActions').classList.add('hidden');resetReadout();lockControls(true);setStatus('running');
  $('pauseBtn').textContent='Ⅱ 暂停';$('transportSubtitle').textContent='本地动态回放已保存的云端结果 · 统计来自服务器全量';
  replayTick(S.replay);
}
document.addEventListener('visibilitychange',()=>{if(document.hidden&&S.replay&&!S.paused)pauseReplay();});
function pauseReplay(){
  if(!S.replay)return;
  S.paused=!S.paused;clearTimeout(S.timer);$('pauseBtn').textContent=S.paused?'▶ 继续':'Ⅱ 暂停';
  setStatus(S.paused?'paused':'running');replayProgress();
  if(!S.paused){S.replay.last=performance.now();replayTick(S.replay)}
}
async function deleteRemoteRun(id){
  if(S.active||S.starting||S.loadingRun)throw Error('请先结束当前运行或回放。');
  if(!id)return;
  if(!confirm('永久删除当前浏览器中的这条云端结果？虚拟机原始运行档案与已下载的文件不受影响。'))return;
  S.deletingRemote=true;syncReplayButton();
  try{await api('/api/delete-run',{id});}finally{S.deletingRemote=false;syncReplayButton();}
  if(S.run===id){clearRemoteView();if(new URLSearchParams(location.search).get('run')===id){const u=new URL(location.href);u.searchParams.delete('run');history.replaceState(history.state,'',u)}}
  await refreshRemoteRuns();if(S.tab==='history')await loadHistory();toast('本地云端记录已删除');
}
function resetReadout() {
  ['lcdValue','truthValue','errorValue','pointLatency','rmseValue','maeValue','meanLatency','memoryValue','totalCompute','wallTime','minMaxTime','p95Time','peakMemory'].forEach(id=>$(id).textContent='—');
  if($('pointCounter'))$('pointCounter').textContent='0';$('progressBar').value=0;$('progressPercent').textContent='0%';
  $('lcdBar').style.width='0';$('lcdUnit').textContent=unit();
  $('lcdIndex').textContent='—';$('lcdTime').textContent='';$('lcdState').textContent='等待输入';
  $('progressText').textContent='0 / '+(S.total?S.total.toLocaleString():'—');fitReadout();
  document.querySelectorAll('.metric-unit').forEach(el=>el.textContent=metricUnit());
  renderPointLatency(null);
}
function renderPointLatency(value){
  const el=$('pointLatency'),unit=document.createElement('small');unit.textContent='ms';
  el.replaceChildren(document.createTextNode(displayNum(value,3)+' '),unit);
  el.title=Number.isFinite(value)?String(value)+' ms':'';
}
async function poll(runId) {
  if(S.run!==runId)return;
  try {
    const reply=await api('/api/events?id='+encodeURIComponent(runId)+'&offset='+S.offset);
    if(S.run!==runId)return;
    $('connection').classList.remove('offline');
    S.offset=reply.offset;S.runtime=reply.runtime||S.runtime;S.total=S.runtime.total||S.total;
    const specs=activeSpecs();
    for(const p of reply.points){for(const o of specs)if(!S.seenTruth.has(o.id)&&Number.isFinite(resultFor(p,o).truth))S.seenTruth.add(o.id);S.points.push(p);S.latencyTotal+=p.inference_ms;S.min=Math.min(S.min,p.inference_ms);S.max=Math.max(S.max,p.inference_ms);S.peak=p.memory_peak_MiB??S.peak;}
    if(reply.points.length){$('chartEmpty').classList.add('hidden');updateReadout();scheduleDraw();}
    const terminal=['completed','stopped','failed','interrupted'].includes(reply.status);
    setStatus(S.ending&&!terminal&&reply.status!=='finalizing'?'stopping':S.paused&&reply.status==='running'?'paused':reply.status);
    if(reply.summary)S.summary=reply.summary;
    if(reply.more){S.timer=setTimeout(()=>poll(runId),20);return;}
    if(terminal){
      if(S.points.length){$('chartWindow').value='all';resetChartView();scheduleDraw();}
      S.active=false;S.ending=false;lockControls(false);S.summary=reply.summary;renderSummary();updateDemoCard();
      if($('endRunDialog').open)$('endRunDialog').close('cancel');
      if(reply.storage_warning){toast(reply.storage_warning,true);log(reply.storage_warning,true);}
      if(reply.failure){log(reply.failure.error,true);toast(reply.failure.error,true);$('chartEmpty').querySelector('b').textContent='运行失败，请查看诊断日志';}
      else log('运行结束：'+S.points.length+'条观测；评分'+(S.summary?.scored||0)+'点。');
      $('resultActions').classList.remove('hidden');$('savedRun').textContent='runs/'+runId;
      $('transportSubtitle').textContent=reply.storage_warning?'结果尚未保存，请立即导出':S.remoteSource?.id===runId?(S.remoteSource.sample?'云端计算 · 抽样展示；指标来自全量':'云端计算 · 全量结果已保存至当前浏览器'):'结果、配置和代码快照已保留';
      return;
    }
    $('transportSubtitle').textContent=reply.status==='loading'?'正在加载所选环境、数据与权重':'正在逐点计算';
    S.timer=setTimeout(()=>poll(runId),150);
  }catch(e){
    if(S.run!==runId)return;
    S.progressClock?.observe(S.run,S.points.length,S.total,'offline');$('connection').classList.add('offline');
    $('transportSubtitle').textContent='连接中断，正在重连…';
    S.timer=setTimeout(()=>poll(runId),1500);
  }
}
function updateReadout(){
  const p=S.points[S.points.length-1];if(!p)return;
  renderFocusReadout(p);
  $('lcdIndex').textContent='#'+(p.row+1);$('lcdTime').textContent=axisReadout(p);
  renderPointLatency(p.inference_ms);
  if($('pointCounter'))$('pointCounter').textContent=S.points.length.toLocaleString();
  $('meanLatency').textContent=displayNum(S.latencyTotal/S.points.length,3);
  $('memoryValue').textContent=displayNum(p.memory_MiB);
  $('totalCompute').textContent=displayNum(S.latencyTotal/1000,3)+' s';
  $('wallTime').textContent=displayNum((Date.now()-S.started)/1000,1)+' s';
  $('minMaxTime').textContent=displayNum(S.min,3)+' / '+displayNum(S.max,3)+' ms';
  $('peakMemory').textContent=displayNum(S.peak)+' MiB';
  const ratio=S.total?Math.min(100,S.points.length/S.total*100):0;
     S.progressClock??=window.FluxWorkflow?new FluxWorkflow.ProgressClock():null;const eta=S.progressClock?.observe(S.run,S.points.length,S.live?null:S.total,S.active&&!S.paused&&!S.remoteSource?'running':'idle');
   const span=n=>n>=3600?Math.ceil(n/3600)+'小时':n>=60?Math.ceil(n/60)+'分钟':n+'秒';
   $('progressText').textContent=S.points.length.toLocaleString()+' / '+(S.live?'未知总量':S.total?.toLocaleString()||'—')+(eta?' · 约剩 '+span(eta.min)+'–'+span(eta.max):'');
  $('progressPercent').textContent=num(ratio,1)+'%';$('progressBar').value=ratio;
}
function renderSummary(){
  const s=S.summary;if(!s)return;
  renderFocusReadout(S.points[S.points.length-1]);scheduleDraw();
  $('meanLatency').textContent=displayNum(s.inference_mean_ms,3);$('totalCompute').textContent=displayNum(s.inference_total_seconds,3)+' s';
  $('wallTime').textContent=displayNum(s.replay_wall_seconds,2)+' s';
  $('minMaxTime').textContent=displayNum(s.inference_min_ms,3)+' / '+displayNum(s.inference_max_ms,3)+' ms';
  $('p95Time').textContent=displayNum(s.inference_p95_ms,3)+' ms';$('peakMemory').textContent=displayNum(s.memory_peak_MiB)+' MiB';
  $('memoryValue').textContent=displayNum(s.memory_final_MiB);
  $('lcdState').textContent=s.status==='completed'?'已完成':s.status==='stopped'?'已结束':s.status==='failed'?'运行失败':'运行中断';
}
async function control(body){if(S.run&&S.active)return api('/api/control',{id:S.run,...body});}
function renderLibrary(){
  if(!$('importExistingModel')){
    const label=document.createElement('label');label.textContent='登记方式';
    const select=document.createElement('select');select.id='importExistingModel';
    label.append(select);$('importModelName').parentElement.before(label);
    select.onchange=()=>{
      rememberImportDefinitionChange(select.value);
      refreshImportFields();
      const m=S.catalog.models.find(x=>x.id===select.value);if(!m)return;
      $('importFeatures').value=m.features.join(',');$('importAdapter').value=m.adapter;
      if(m.adapter==='builtin')$('importArchitecture').value=m.architecture||'GRU';
      else $('customArchitecture').value=m.architecture||'';
      $('importOutputFactor').value=m.output_factor??1;
      $('importOutputUnit').value=m.output_unit||'';$('importOutputName').value=m.output_name||'';
    };
    const archiveButton=document.createElement('button');archiveButton.id='archiveImportedWeight';archiveButton.className='secondary';archiveButton.textContent=S.browserEdition?'移除所选模型 / 权重':'归档所选权重';archiveButton.setAttribute('aria-label',S.browserEdition?'移除左侧选中的用户模型和权重':'归档左侧选中的用户权重');
    $('clearBrowserResources').before(archiveButton);
    archiveButton.onclick=guard(async()=>{
      const w=selectedWeight();if(!w?.imported)throw new Error('请先在左侧选择一条用户导入的权重配置。内置正式配置保持只读。');
      if(!confirm(S.browserEdition?'移除浏览器中的这份模型和权重？运行档案和原文件不受影响。':'归档此配置？文件和旧登记快照会保留，可从 Archive 恢复。'))return;
      await api('/api/archive-weight',{id:w.id});S.catalog=await api('/api/catalog');renderModels();renderLibrary();saveWorkspace();toast(S.browserEdition?'已移除浏览器中的权重，原文件保留。':'配置已归档，原文件保留。');
    });
  }
  options($('importExistingModel'),S.catalog.models,$('importExistingModel').value,'新建模型定义');
  refreshImportFields();
  renderConditionLibrary();
  $('libraryStats').innerHTML='<div>'+S.catalog.models.length+'<small>模型定义</small></div><div>'+S.catalog.weights.length+'<small>权重配置</small></div><div>'+S.catalog.datasets.length+'<small>数据文件</small></div>';
  const groups={};for(const w of S.catalog.weights.filter(visibleWeight))groups[w.collection]=(groups[w.collection]||0)+1;
  $('libraryTable').innerHTML='<thead><tr><th>权重分组</th><th>配置数量</th><th>文件管理</th></tr></thead><tbody>'+Object.entries(groups).map(([name,n])=>'<tr><td>'+esc(displayName(name))+'</td><td>'+n+'</td><td>SHA256去重</td></tr>').join('')+'</tbody>';
  renderConditionLibrary();
}
async function refreshRemoteRuns(){
  if(!S.browserEdition)return;
  let wrap=$('remoteRunPicker');
  if(!wrap){wrap=document.createElement('div');wrap.id='remoteRunPicker';wrap.className='field';const label=document.createElement('label');label.textContent='已保存的云端结果';label.htmlFor='remoteRunSelect';const select=document.createElement('select');select.id='remoteRunSelect';const del=symbolButton('remoteDelete','删除选中记录','delete');del.classList.add('danger-btn');const local=document.createElement('button');local.id='remoteLocal';local.className='secondary full';local.textContent='新建本地推理';const choice=document.createElement('div');choice.className='saved-run-choice';choice.append(select,del);wrap.append(label,choice,local);document.querySelector('.config-panel').prepend(wrap);select.onchange=guard(async()=>{if(select.value)await loadRun(select.value);else clearRemoteView()});del.onclick=guard(()=>deleteRemoteRun(select.value));local.onclick=()=>clearRemoteView()}
  const select=$('remoteRunSelect'),rows=await api('/api/history');select.replaceChildren(new Option('选择本地云端运行记录',''));
  for(const r of rows.filter(r=>r.remote_source)){const label=[r.remote_source.model,r.remote_source.weight,r.remote_source.dataset,r.display_sample?'抽样 '+r.display_sample.stride+' 点间隔':'全量',r.id.slice(11,19)].filter(Boolean).join(' · ');select.append(new Option(label,r.id))}
  select.value=[...select.options].some(o=>o.value===S.run)?S.run:'';syncReplayButton();
}
let historyLoadSerial=0;
let historyRowsById=new Map();
function historyShort(value,limit=64){const text=String(value??''),chars=Array.from(text),tail=Math.min(14,Math.floor((limit-1)/3));return chars.length>limit?chars.slice(0,limit-tail-1).join('')+'…'+chars.slice(-tail).join(''):text;}
function historyAction(kind,label,attribute,id){const b=symbolButton('',label,kind);b.setAttribute(attribute,id);if(kind==='delete')b.classList.add('danger-btn');if(kind==='info')b.classList.add('history-details');return b.outerHTML;}
function historyStatus(value){return ({completed:'已完成',running:'运行中',paused:'已暂停',stopped:'已停止',failed:'失败',interrupted:'已中断',queued:'排队中',loading:'加载中',finalizing:'正在保存'})[value]||String(value||'未知');}
function historyDatasetName(row){return S.catalog?.datasets?.find(d=>d.id===row.dataset_id)?.name||row.remote_source?.dataset||row.dataset_id||'—';}
function showHistoryDetails(id){
 const row=historyRowsById.get(id);if(!row)return;
 let dialog=$('historyDetailsDialog');
 if(!dialog){dialog=document.createElement('dialog');dialog.id='historyDetailsDialog';dialog.setAttribute('aria-labelledby','historyDetailsTitle');
  const head=document.createElement('div');head.className='modal-head';const title=document.createElement('h2');title.id='historyDetailsTitle';title.textContent='运行详情';const close=dialogCloseButton('closeHistoryDetails');close.onclick=()=>dialog.close();head.append(title,close);dialog.append(head,document.createElement('dl'));document.body.append(dialog);}
 const list=dialog.querySelector('dl');list.replaceChildren();
 const fields=[['运行编号',row.id],['模型',row.model||'—'],['数据名称',historyDatasetName(row)],['数据编号',row.dataset_id||'—'],['状态',historyStatus(row.status)]];
 if(row.summary?.outputs?.length>1){for(const output of row.summary.outputs){const metrics=row.summary.target_metrics?.[output.id];for(const key of ['RMSE','MAE'])fields.push([key+' · '+(output.label||output.id),metrics?.[key]??'—']);}}
 else for(const key of ['RMSE','MAE'])fields.push([key,row.summary?.[key]??'—']);
 for(const [label,value] of fields){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=String(value);list.append(dt,dd);}
 dialog.showModal();
}
async function loadHistory(){
 const serial=++historyLoadSerial,rows=await api('/api/history');
 if(S.browserEdition)await refreshRemoteRuns();
 if(serial!==historyLoadSerial)return;
 historyRowsById=new Map(rows.map(row=>[row.id,row]));
 if($('historyCount'))$('historyCount').textContent=rows.length+' 条记录';
 $('historyList').innerHTML=rows.length?rows.map(r=>{
  const model=String(r.model||'—'),dataset=String(historyDatasetName(r));
  const metrics=r.summary?.outputs?.length>1?'RMSE '+r.summary.outputs.slice(0,2).map(o=>historyShort(o.label||o.id,12)+': '+num(r.summary.target_metrics?.[o.id]?.RMSE)).join(' / ')+(r.summary.outputs.length>2?' · 另'+(r.summary.outputs.length-2)+'个目标':''):'RMSE '+num(r.summary?.RMSE)+' / MAE '+num(r.summary?.MAE);
  return '<article class="card history-row"><div class="history-info"><div class="history-heading"><h3 aria-label="'+esc(model+' · '+r.id)+'"><span class="history-desktop-id">'+esc(historyShort(r.id,52))+'</span><span class="history-mobile-model">'+esc(historyShort(window.FluxCatalog?.clean(model)||model,96))+'</span></h3></div><p class="history-resources"><span class="history-model" aria-label="'+esc(model)+'">'+esc(historyShort(model,96))+'</span><span class="history-dataset" aria-label="'+esc(dataset)+'">'+esc(historyShort(dataset,96))+'</span></p></div><div class="history-side"><div class="history-state-line"><span class="history-status">'+esc(historyStatus(r.status))+'</span><span class="history-summary">'+esc(metrics)+'</span></div><div class="history-actions" role="group" aria-label="运行操作">'+historyAction('info','运行详情','data-run-details',r.id)+historyAction('chart','查看曲线','data-load-run',r.id)+historyAction('report','下载报告','data-run-report',r.id)+historyAction('delete','删除','data-delete-run',r.id)+'</div></div></article>';
 }).join(''):'<div class="card form-card"><p>还没有运行记录。开始第一次观测后，记录会保存在这里。</p></div>';
}

async function loadRun(id){
  if(S.active||S.starting||S.loadingRun)throw new Error('请先结束当前运行，再查看历史曲线。');
  S.loadingRun=true;syncReplayButton();if($('remoteRunSelect'))$('remoteRunSelect').disabled=true;
  try{if(S.taskController)await S.taskController.loadRun(id);else await loadRunInner(id)}finally{S.loadingRun=false;if($('remoteRunSelect'))$('remoteRunSelect').disabled=false;syncReplayButton()}
}
async function loadRunInner(id){
  resetChartView();clearTimeout(S.timer);S.cursorRow=null;S.cursorPinned=false;const info=await api('/api/run?id='+encodeURIComponent(id));
  const req=info.request,w=S.catalog.weights.find(w=>w.id===req.weight_id),d=S.catalog.datasets.find(d=>d.id===req.dataset_id);
  showTab('studio');
  if(w&&d?.kind==='normalized'){
    refreshDatasetGroups(d.dataset);
    renderDatasets(d.id);
    syncSelection('collection',w.collection);
    syncSelection('model',w.model_id);
    syncSelection('weight',w.id);
    $('warmup').value=req.warmup??0;$('timeColumn').value=req.time_column||'';
    $('scalerSelect').value=req.scaler_path||'';
    for(const el of $('featureMapping').querySelectorAll('select'))el.value=req.mapping?.[el.dataset.feature]||el.dataset.feature;
    const specs=schema(req.model);
    bindOutputOptions(req.targets||Object.fromEntries(specs.map((spec,i)=>[spec.id,{column:i===0?req.target_column||'':'',factor:req.target_factor??1}])),false);
    handleMappingState();$('maxPoints').value=req.max_points||'';
  }
  S.runTargets=req.targets??(req.target_column?{[schema(req.model)[0].id]:{column:req.target_column}}:{});S.seenTruth=new Set();
  S.run=id;S.offset=0;S.points=[];S.summary=info.summary;S.runtime=info.runtime;S.runModel=info.request.model;S.runOutputs=info.runtime?.outputs?.length?info.runtime.outputs:schema(S.runModel);S.requestWarmup=info.request.warmup;
  S.latencyTotal=0;S.min=Infinity;S.max=0;S.peak=null;S.total=info.runtime.total;S.started=Date.now();
  describeSignals(req.input_kind||d?.kind);buildFeatureCharts(S.runModel.features.map(name=>({name,column:req.mapping?.[name]||name})));renderTargets(S.runOutputs);resetReadout();$('chartWindow').value='all';showTab('studio');
  S.remoteSource=info.remote_source?{id,...info.remote_source,sample:info.display_sample,interval:req.sample_interval}:null;
  S.remoteData=S.remoteSource&&Array.isArray(info.points)?info.points:null;
  if($('remoteRunSelect'))$('remoteRunSelect').value=info.remote_source?id:'';
  if(S.remoteData){S.points=S.remoteData.slice();S.total=S.points.length;S.offset=S.points.length;for(const p of S.points)for(const o of activeSpecs())if(Number.isFinite(resultFor(p,o).truth))S.seenTruth.add(o.id);S.active=false;S.paused=false;setStatus(info.status);$('resultActions').classList.remove('hidden');$('savedRun').textContent='runs/'+id;$('transportSubtitle').textContent=info.display_sample?'云端计算 · 抽样展示；指标来自全量':'云端计算 · 全量结果已保存至当前浏览器';replayProgress();lockControls(false);}
  else poll(id);log('查看历史运行 '+id);
}
async function download(path){
  try{
    const response=await fetch('/api/download?path='+encodeURIComponent(path));
    if(!response.ok){const error=await response.json();throw new Error(error.error||'下载失败');}
    const blob=await response.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
    a.href=url;a.download=path.split('/').pop();document.body.append(a);a.click();a.remove();
    toast('已下载 '+a.download);
    setTimeout(()=>URL.revokeObjectURL(url),60000);
  }catch(e){toast(e.message,true);log(e.message,true);}
}
async function upload(file){
  if(!file)throw new Error('请先选择文件。');
  const response=await fetch('/api/upload?name='+encodeURIComponent(file.name),{method:'POST',headers:{'X-Flux-Token':S.token},body:file});
  const value=await response.json();if(!response.ok)throw new Error(value.error);return value;
}
const dataQueues={raw:[],normalized:[]};
const registeredFiles={raw:[],normalized:[],model:[]};
const importQueues={model:[],get data(){return dataQueues[$('importDataKind').value];},set data(files){dataQueues[$('importDataKind').value]=files;}};
function selectImportRole(kind){
  $('importDataKind').value=kind;
  $('importRaw').setAttribute('aria-pressed',String(kind==='raw'));
  $('importProcessed').setAttribute('aria-pressed',String(kind==='normalized'));
  $('dataRoleNote').textContent=kind==='raw'?'原始数据只用于查看曲线，不运行模型。':'处理数据用于预测，按文件值输入模型。';
  $('importDataFile').value='';
  renderImportQueue('data');
}
async function filesMatch(a,b){
  if(a.size!==b.size)return false;
  const chunk=1024*1024;
  for(let start=0;start<a.size;start+=chunk){
    const [aa,bb]=await Promise.all([a.slice(start,start+chunk).arrayBuffer(),b.slice(start,start+chunk).arrayBuffer()]);
    const x=new Uint8Array(aa),y=new Uint8Array(bb);
    if(x.some((value,i)=>value!==y[i]))return false;
  }
  return true;
}
const sameName=(a,b)=>a.name.normalize('NFC').toLowerCase()===b.name.normalize('NFC').toLowerCase();
function registeredList(kind){
  return registeredFiles[kind==='data'?$('importDataKind').value:'model'];
}
const queueCard={data:'importDataCard',model:'importModelCard'};
const uploadInput={data:'importDataFile',model:'importWeightFile'};
const filePicker={data:'pickDataFile',model:'pickModelFile'};
const manifestFile=f=>/\.flux\.json$/i.test(f.name);
function refreshImportFields(){
  const n=importQueues.data.length;
  $('dataNameField').hidden=n>1;
  $('importDataBtn').textContent=n>1?'检查并登记 '+n+' 个文件':'检查并登记';
  const online=S.browserEdition||document.body.classList.contains('browser-edition');
  const models=importQueues.model, allManifests=models.length>0&&models.every(item=>manifestFile(item.file));
  const auto=online||allManifests;
  const existing=!auto&&!!$('importExistingModel')?.value, adapter=$('importAdapter').value;
  if($('importExistingModel'))$('importExistingModel').parentElement.hidden=auto;
  $('modelNameField').hidden=auto&&models.length>1||existing;
  $('adapterField').hidden=auto||existing;
  $('architectureField').hidden=auto||existing||adapter!=='builtin';
  $('customArchitectureField').hidden=auto||existing||adapter==='builtin';
  $('importFeatures').parentElement.hidden=auto||existing;
  $('importPluginFile').parentElement.hidden=auto||existing||adapter!=='python';
  $('legacyOutputFields').classList.toggle('hidden',auto||existing);
  $('outputSchema').hidden=auto||existing;
  $('importWarmup').parentElement.hidden=auto||existing;
  const hint=$('modelSchemaHint');
  hint.hidden=auto||existing;
  hint.textContent=adapter==='builtin'&&['BiLSTM','CNN','TCN','Transformer'].includes($('importArchitecture').value)?
    '此内置结构只匹配兼容权重，需 3 个输入、1 个输出。其他结构请用导出模型或适配器。':
    '按已训练模型填写特征与输出。多个同结构权重会登记到同一模型。';
  $('importModelBtn').textContent=models.length>1?'登记 '+models.length+' 个文件':'登记模型与权重';
  updateImportLayout({auto,existing,models});
}
function renderImportQueue(kind){
  const list=$(kind+'Queue'),items=importQueues[kind];
  list.replaceChildren();
  $(kind+'FileStatus').textContent=items.length?('已选 '+items.length+' 个文件'):'未选择任何文件';
  const labels=distinctLabels(items.map(item=>item.file.name));
  const prior=registeredList(kind);
  const warn=items.some((item,i)=>prior.some(entry=>sameName(entry.file,item.file))||
    items.some((other,j)=>j!==i&&sameName(other.file,item.file)));
  const warning=$(kind+'SameName');
  warning.classList.toggle('hidden',!warn);
  warning.textContent=warn?'⚠ 发现同名文件。仅在内容和导入设置都相同时跳过。':'';
  for(const [i,name] of labels.entries()){
    const row=document.createElement('li'),label=document.createElement('span'),remove=document.createElement('button');
    label.textContent=name;
    remove.type='button';setActionIcon(remove,'remove','移除 '+name);
    remove.setAttribute('aria-label','移除 '+name);
    remove.disabled=!!S.importing;
    remove.onclick=()=>{
      if(S.importing)return;
      items.splice(i,1);
      $(uploadInput[kind]).value='';
      renderImportQueue(kind);
      (list.querySelectorAll('button')[Math.min(i,items.length-1)]||$(filePicker[kind])).focus();
    };
    row.append(label,remove);list.append(row);
  }
  refreshImportFields();
}
function queueFiles(kind,files){
  if(S.importing)return;
  // A basename, length and timestamp can match for distinct files in separate folders.
  for(const file of files)importQueues[kind].push({file});
  renderImportQueue(kind);
}
function bindImportQueues(){
  for(const kind of ['data','model']){
    const input=$(uploadInput[kind]);
    input.onchange=()=>queueFiles(kind,input.files);
    $(filePicker[kind]).onclick=()=>{if(!S.importing)input.click();};
    // Reset the native selection so choosing the same disk file after dismissal or removal still fires change.
    input.addEventListener('click',()=>{if(!S.importing)input.value='';});
    const drop=kind==='data'?input.closest('.dropzone'):$(queueCard.model);
    drop.addEventListener('dragover',e=>{
      if(!Array.from(e.dataTransfer.types).includes('Files'))return;
      e.preventDefault();e.dataTransfer.dropEffect=S.importing?'none':'copy';
      if(!S.importing)drop.classList.add('is-over');
    });
    drop.addEventListener('dragleave',e=>{if(!drop.contains(e.relatedTarget))drop.classList.remove('is-over');});
    drop.addEventListener('drop',e=>{
      if(!e.dataTransfer.files.length)return;
      e.preventDefault();drop.classList.remove('is-over');
      queueFiles(kind,e.dataTransfer.files);
    });
  }
  $('importAdapter').onchange=refreshImportFields;
  $('importArchitecture').onchange=refreshImportFields;
}
function summaryForBatch(kind,ok,bad,skipped,report){
  const status=$('import'+(kind==='data'?'Data':'Model')+'Result');
  status.replaceChildren();
  status.classList.toggle('error-text',!ok.length&&!!bad.length);
  if(ok.length===1&&!bad.length&&!skipped.length)status.textContent=report(ok[0]);
  else {
    status.textContent='已登记 '+ok.length+' 个文件'+(bad.length?'，'+bad.length+' 个未登记（保留待处理）':'')+(skipped.length?'，跳过 '+skipped.length+' 个重复文件':'');
    const list=document.createElement('ul');list.className='import-details';
    for(const row of [...ok.map(value=>[value.label+'：'+report(value),'normal']),
                      ...bad.map(value=>[value.label+'：'+value.message,'error-text']),
                      ...skipped.map(value=>['⚠ '+value.label+'：同名、内容和设置相同，已跳过','duplicate-text'])]){
      const li=document.createElement('li');li.textContent=row[0];li.className=row[1];list.append(li);
    }
    if(list.childElementCount)status.append(list);
  }
  toast(ok.length?(bad.length?'部分文件已登记，失败项可单独重试。':'文件已登记。'):skipped.length&&!bad.length?'重复文件未再次登记。':'没有文件登记成功，请查看各项提示。',!ok.length&&!skipped.length);
}
async function sameImport(entry,file,context){
  if(!sameName(entry.file,file)||entry.context.key!==context.key||!await filesMatch(entry.file,file))return false;
  for(let i=0;i<context.aux.length;i++){
    const a=context.aux[i],b=entry.context.aux[i];
    if(a!==b&&(!a||!b||!await filesMatch(a,b)))return false;
  }
  return true;
}
async function runImportBatch(kind,process,finish,report,contextFor){
  const items=importQueues[kind],status=$('import'+(kind==='data'?'Data':'Model')+'Result');
  if(S.importing)return;
  if(!items.length){status.textContent='请先选择文件。';status.classList.add('error-text');return;}
  const ok=[],bad=[],skipped=[],prior=registeredList(kind),labels=distinctLabels(items.map(item=>item.file.name));
  const controls=[...document.querySelectorAll('#importDataCard input,#importDataCard select,#importDataCard button,#importModelCard input,#importModelCard select,#importModelCard button,#chooseLocalData,#chooseLocalModel,#startBtn')];
  const disabled=controls.map(el=>el.disabled);
  S.importing=true;controls.forEach(el=>el.disabled=true);
  status.classList.remove('error-text');
  try{
    for(const [i,item] of items.entries()){
      const label=labels[i];
      status.textContent='正在检查 '+(i+1)+' / '+items.length+'：'+label;
      try{
        let duplicate=false;
        const context=contextFor(item);
        for(const entry of prior){
          // A deleted source cannot prove identity; keep the new selection.
          if(await sameImport(entry,item.file,context).catch(()=>false)){duplicate=true;break;}
        }
        if(duplicate){skipped.push({item,label});continue;}
        ok.push({item,label,...await process(item)});prior.push({file:item.file,context});
      }catch(e){bad.push({item,label,message:e.message});}
    }
    importQueues[kind]=bad.map(v=>v.item);
    $(uploadInput[kind]).value='';
    summaryForBatch(kind,ok,bad,skipped,report);
    if(ok.length){
      S.catalog=await api('/api/catalog');
      if(S.taskController)await S.taskController.imported(ok,kind);else finish(ok,bad);renderLibrary();saveWorkspace();
      if($('assetCount'))$('assetCount').textContent=S.catalog.weights.length+' 套配置';
    }
  }finally{
    S.importing=false;
    controls.forEach((el,i)=>{if(el.id!=='startBtn')el.disabled=disabled[i];});
    syncReplayButton();
    renderImportQueue('data');renderImportQueue('model');
  }
}
async function importData(){
  const format={sheet:$('importSheet').value,array_key:$('arrayKey').value,array_columns:$('arrayColumns').value};
  const interpreter=python(),kind=$('importDataKind').value,name=importQueues.data.length===1?$('importDataName').value.trim():'';
  await runImportBatch('data',async item=>{
    item.upload??=await upload(item.file);
    const f=item.upload,p=await api('/api/preview',{python:interpreter,data_path:f.path,format});
    const d=await api('/api/import-data',{path:f.path,name:name||f.name,kind,columns:p.columns,rows:p.rows,numeric:p.numeric,format});
    const flagged=Object.entries(p.numeric??{}).filter(([,v])=>v.numeric_rows>0&&v.missing_rows>0).map(([k,v])=>k+'（'+v.missing_rows+' 条）');
    return {d,warning:flagged.length?'；部分数值列需检查：'+flagged.join('、'):'',rows:p.rows};
  },([{d}])=>{
    if(!S.active){
      S.views[d.kind]={id:d.id,group:'custom'};
      if(S.view===d.kind){refreshDatasetGroups('custom');renderDatasets(d.id);}
    }
    const link=document.createElement('button');link.type='button';
    link.className='secondary import-view-link';link.textContent=d.kind==='raw'?'查看原始曲线':'前往预测';
    link.onclick=()=>{
      showTab(d.kind==='raw'?'raw':'studio');
      if(!S.active||d.kind==='raw'){refreshDatasetGroups('custom');renderDatasets(d.id);}
    };
    $('importDataResult').append(document.createTextNode(' '),link);
  },value=>'已登记 '+value.rows+' 行'+value.warning,()=>({key:JSON.stringify(format),aux:[]}));
}
function addOutput(){
  const row=document.createElement('div');row.className='output-row';
  row.innerHTML='<div class="output-heading"><span>预测目标</span><button type="button" class="symbol-button output-remove" aria-label="移除此目标" title="移除此目标">'+actionIconMarkup('remove')+'</button></div><div class="output-fields"><label>目标 ID<input data-out="id" placeholder="例如 SOH"></label><label>名称<input data-out="label" placeholder="可选"></label>'+
    '<label>单位<input data-out="unit" placeholder="可选"></label><label>倍率<input data-out="factor" type="number" step="any" value="1"></label>'+
    '</div>';
  const identify=()=>{const name=row.querySelector('[data-out="label"]').value.trim()||row.querySelector('[data-out="id"]').value.trim()||'预测目标';row.querySelector('.output-heading span').textContent=name;row.querySelector('button').setAttribute('aria-label','移除 '+name)};
  row.addEventListener('input',identify);
  row.querySelector('button').onclick=()=>row.remove();
  $('outputRows').append(row);row.querySelector('input').focus();
}
function modelOutputs(){
  const rows=[...$('outputRows').querySelectorAll('.output-row')].map(row=>{
    const f=k=>row.querySelector('[data-out='+k+']').value.trim();
    return {id:f('id'),label:f('label')||f('id'),unit:f('unit'),factor:Number(f('factor'))};
  });
  if(rows.some(x=>!x.id||!Number.isFinite(x.factor)||x.factor===0))throw new Error('每个输出都需要目标 ID 和有效的非零倍率。');
  return rows;
}
async function importModel(){
  const files=importQueues.model, online=S.browserEdition;
  const declared=S.catalog.models.find(x=>x.id===$('importExistingModel').value);
  const adapter=declared?.adapter||$('importAdapter').value;
  const architecture=declared?.architecture||(adapter==='builtin'?$('importArchitecture').value:$('customArchitecture').value.trim());
  const config={name:$('importModelName').value.trim(),adapter,architecture,features:declared?declared.features.join(','):$('importFeatures').value,
    output_name:$('importOutputName').value.trim(),output_factor:Number($('importOutputFactor').value),
    output_unit:$('importOutputUnit').value,warmup:Number($('importWarmup').value)};
  let shared=declared?.id||'', plugin, scaler;
  const pluginFile=$('importPluginFile').files[0],scalerFile=$('importScalerFile').files[0];
  const declaredOutputs=[...$('outputRows').querySelectorAll('input')].map(el=>el.value);
  await runImportBatch('model',async item=>{
    const f=item.file, isManifest=manifestFile(f)||online;
    if(online&&!/\.json$/i.test(f.name))throw Error('浏览器请选择 .flux.json；其他模型请使用云端推理。');
    const outputs=isManifest||shared?[]:modelOutputs();
    if(!isManifest&&adapter==='python'&&!declared?.plugin_path&&!pluginFile)throw Error('请选择与本批权重匹配的 Python 适配器。');
    if(!isManifest&&adapter==='python'&&!declared?.plugin_path&&pluginFile)plugin??=await upload(pluginFile);
    if(scalerFile)scaler??=await upload(scalerFile);
    item.upload??=await upload(f);
    const body=isManifest?{name:files.length===1?config.name:'',adapter:'builtin',architecture:'GRU'}:
      {...config,existing_model_id:shared,plugin_path:declared?.plugin_path||plugin?.path,...(outputs.length?{outputs}:{})};
    const result=await api('/api/import-model',{...body,weight_path:item.upload.path,scaler_path:scaler?.path});
    if(!isManifest)shared=result.model.id;
    return {result};
  },([{result}],bad)=>{
    if(!S.active){
      renderModels(result.model.id);renderCollections('用户导入');renderWeights(result.weight.id);
    }
    if(shared&&bad.some(x=>!manifestFile(x.item.file))&&!online){
      // Retrying the pending files may continue the group rather than creating a duplicate definition.
      renderLibrary();$('importExistingModel').value=shared;refreshImportFields();
    }
  },value=>'已登记 '+value.result.model.name,({file})=>({
    key:online||manifestFile(file)?'manifest':JSON.stringify([declared?.id,config,declaredOutputs]),aux:[online||manifestFile(file)?null:pluginFile,scalerFile]}));
}
function drawCanvas(canvas, points, series, small=false,axisTitle='',signalCompare=false,axis=dataAxis(),config={}){
  if(!canvas||!canvas.clientWidth)return;
  const axisView=window.FluxAxisView?.prepare(canvas,points,series,axis,config)||null;
  const ratio=window.devicePixelRatio||1,w=canvas.clientWidth,h=canvas.clientHeight;
  if(canvas.width!==Math.round(w*ratio)||canvas.height!==Math.round(h*ratio)){canvas.width=Math.round(w*ratio);canvas.height=Math.round(h*ratio);}
  const ctx=canvas.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);
  const first=points[0],end=points[points.length-1];
  const key=JSON.stringify([w,h,ratio,small,signalCompare,axisTitle,axis.id,axis.name,
    document.documentElement.dataset.theme,S.requestWarmup,config.noWarmup,config.axes,config.noXCaption,config.key,axisView?.key||null,series.map(s=>[s.color,!!s.dash])]);
  const cache=canvas._base;
  if(!first){canvas._chart=null;canvas._base=null;return;}
  if(config.key&&cache?.key===key&&cache.first===first&&cache.end===end&&cache.length===points.length){
    ctx.drawImage(cache.bitmap,0,0,w,h);
    drawCursor(ctx,canvas._chart,series,config.cursor,small,signalCompare);return;
  }
  const css=getComputedStyle(document.documentElement),line=css.getPropertyValue('--line').trim(),muted=css.getPropertyValue('--muted').trim();
  const compactAxes=small&&(signalCompare||config.axes);
  let low=Infinity,high=-Infinity;
  for(const p of points)for(const s of series){const v=s.value(p);if(v!=null&&Number.isFinite(v)){low=Math.min(low,v);high=Math.max(high,v);}}
  const empty=!Number.isFinite(low);
  if(empty||!points.length){canvas._chart=null;canvas._base=null;return;}
  if(axisView?.range){[low,high]=axisView.range;}
  if(low===high){
    const wiggle=low===0?1:Math.max(Math.abs(low)*.05,Number.MIN_VALUE);
    low=Math.max(-Number.MAX_VALUE,low-wiggle);high=Math.min(Number.MAX_VALUE,high+wiggle);
  }
  const xValue=axis.value,t0=xValue(points[0]),t1=xValue(points[points.length-1]);
  const scale=(x,a,b)=>a===b?.5:Number.isFinite(b-a)?(x-a)/(b-a):(x/2-a/2)/(b/2-a/2);
  const lerp=(a,b,t)=>a*(1-t)+b*t;
  const yScale=axisView?axisView.ticks(low,high,small?2:4):scaleLabels(low,high,small?2:4),withAxes=!small||compactAxes;
  ctx.font=(small?'10':'11')+'px Consolas';
  const needed=withAxes?Math.max(...yScale.ticks.map(mark=>ctx.measureText(mark.label).width),0):0;
  const mobileMain=canvas.id==='mainChart'&&document.body.classList.contains('mobile-layout');
  const pad=compactAxes?{l:Math.max(46,Math.min(w*.36,Math.ceil(needed)+12)),r:12,t:yScale.base?24:13,b:24}:
    small?{l:3,r:3,t:8,b:15}:mobileMain?{l:Math.max(44,Math.min(w*.36,Math.ceil(needed)+18)),r:12,t:24,b:config.noXCaption?24:36}:
    {l:Math.max(62,Math.min(w*.36,Math.ceil(needed)+24)),r:24,t:28,b:config.noXCaption?28:42};
  const pw=w-pad.l-pad.r,ph=h-pad.t-pad.b;
  if(pw<=0||ph<=0)return;
  const xx=x=>pad.l+scale(x,t0,t1)*pw;
  const yy=axisView?y=>pad.t+(1-axisView.fraction(y,low,high))*ph:y=>pad.t+(1-scale(y,low,high))*ph;
  ctx.lineWidth=1;ctx.strokeStyle=line;ctx.fillStyle=muted;ctx.textAlign='right';
  for(const {value,label} of yScale.ticks){
    const y=yy(value);ctx.beginPath();ctx.moveTo(pad.l,y);ctx.lineTo(w-pad.r,y);ctx.stroke();
    if(withAxes)ctx.fillText(label,pad.l-(small?6:13),y+3,pad.l-8);
  }
  if(compactAxes||!small){
    if(!small){
      ctx.textAlign='left';ctx.fillStyle=css.getPropertyValue('--text').trim();
      const title=[axisTitle,axisView?.caption,yScale.base?'相对 '+displayNum(yScale.base):''].filter(Boolean).join(' · ');
      if(title)ctx.fillText(fitCanvasText(ctx,title,Math.max(20,pw)),pad.l,14,Math.max(20,pw));
      ctx.fillStyle=muted;
      if(!config.noXCaption){ctx.textAlign='center';ctx.fillText(axis.name,pad.l+pw/2,h-5,pw);}
    }
    if(compactAxes&&yScale.base){ctx.textAlign='left';ctx.fillText('相对 '+displayNum(yScale.base),pad.l,12,pw);}
    const ticks=compactAxes?1:pw<420?3:4;
    const labels=new Set();
    for(let i=0;i<=ticks;i++){
      const candidate=lerp(t0,t1,i/ticks),value=axis.id==='sample'?Math.round(candidate):candidate;
      const label=axis.id==='sample'?String(value):displayNum(value);
      if(labels.has(label))continue;
      labels.add(label);ctx.textAlign=t0===t1?'center':i===0?'left':i===ticks?'right':'center';
      ctx.fillText(label,xx(value),compactAxes||config.noXCaption?h-9:h-21,Math.max(25,pw/(ticks+1)));
    }
  }
  if(!small&&!config.noWarmup){
    const warmup=S.requestWarmup ?? Number($('warmup').value);
    const last=pointAtRow(points,Math.min(warmup-1,points[points.length-1].row));
    if(last){ctx.fillStyle=css.getPropertyValue('--accent-soft').trim();const end=xx(xValue(last));ctx.fillRect(pad.l,pad.t,Math.max(end-pad.l,1),ph);ctx.fillStyle=muted;if(end-pad.l>50){ctx.textAlign='left';ctx.fillText('初始化',pad.l+6,pad.t+13);}}
  }
  // Downsample each contiguous segment separately: never draw a line over missing labels.
  const compress=(pts,s)=>{
    if(pts.length<=pw*3)return pts;
    const out=[];let b=null;
    const flush=()=>{if(b){out.push(...[...new Set([b.first,b.min,b.max,b.last])].sort((a,c)=>a.row-c.row));b=null;}};
    for(const p of pts){
      const v=s.value(p);
      if(!Number.isFinite(v)){flush();if(out.length&&out[out.length-1]!==null)out.push(null);continue;}
      const pixel=Math.floor(xx(xValue(p)));
      if(b&&b.pixel!==pixel)flush();
      if(!b)b={first:p,last:p,min:p,max:p,pixel};
      b.last=p;if(v<s.value(b.min))b.min=p;if(v>s.value(b.max))b.max=p;
    }
    flush();return out;
  };
  if(axisView){ctx.save();ctx.beginPath();ctx.rect(pad.l,pad.t,pw,ph);ctx.clip();}
  for(const s of series){
    ctx.strokeStyle=s.color;ctx.lineWidth=small?1.4:1.7;ctx.lineJoin='round';
    ctx.setLineDash(s.dash?[5,4]:[]);ctx.beginPath();
    let last=null,count=0;const singletons=[];
    for(const p of compress(s.connectMissing?points.filter(p=>Number.isFinite(s.value(p))):points,s)){
      const v=p?s.value(p):null;
      if(!Number.isFinite(v)){if(count===1)singletons.push(last);last=null;count=0;continue;}
      const x=xx(xValue(p)),y=yy(v);if(count===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
      last=[x,y];count++;
    }
    ctx.stroke();ctx.setLineDash([]);
    if(last)singletons.push(last);
    ctx.fillStyle=s.color;
    for(const [x,y] of singletons){ctx.beginPath();ctx.arc(x,y,small?2:3,0,Math.PI*2);ctx.fill();}
  }
  if(axisView)ctx.restore();
  canvas._chart={points,xx,yy,pad,w,h,t0,t1,xValue,low,high,yScale,axisView};
  if(config.key){
    const bitmap=cache?.bitmap||document.createElement('canvas');
    bitmap.width=canvas.width;bitmap.height=canvas.height;bitmap.getContext('2d').drawImage(canvas,0,0);
    canvas._base={bitmap,key,first,end,length:points.length};
  }
  drawCursor(ctx,canvas._chart,series,config.cursor,small,signalCompare);
}
function drawCursor(ctx,c,series,row,small=false,signalCompare=false){
  if(!c||(small&&!signalCompare))return;
  const p=pointAtRow(c.points,row===undefined?S.cursorRow:row);if(!p)return;
  const x=c.xx(c.xValue(p));
  ctx.save();if(c.axisView){ctx.beginPath();ctx.rect(c.pad.l,c.pad.t,c.w-c.pad.l-c.pad.r,c.h-c.pad.t-c.pad.b);ctx.clip();}ctx.strokeStyle=getComputedStyle(document.documentElement).getPropertyValue('--muted').trim();ctx.lineWidth=1;ctx.setLineDash([4,4]);
  ctx.beginPath();ctx.moveTo(x,c.pad.t);ctx.lineTo(x,c.h-c.pad.b);ctx.stroke();ctx.setLineDash([]);
  for(const s of series){const v=s.value(p);if(!Number.isFinite(v))continue;ctx.beginPath();ctx.fillStyle=s.color;ctx.arc(x,c.yy(v),4,0,Math.PI*2);ctx.fill();}
  ctx.restore();
}
function basePoints(){
  const n=$('chartWindow').value;return n==='all'?S.points:S.points.slice(-Number(n));
}
function zoomPoints(view,base){
  if(!view?.range||!base.length)return base;
  const [lo,hi]=view.range.map(row=>pointAtRow(base,row));
  if(!lo||!hi)return base;
  const index=p=>base[p.row-base[0].row]===p?p.row-base[0].row:base.indexOf(p);
  return base.slice(index(lo),index(hi)+1);
}
function visiblePoints(){return S.overviewZoom?.range?zoomPoints(S.overviewZoom,S.points):basePoints();}
function cleanCursor(){
  S.cursorRow=null;S.cursorPinned=false;S.floatTip=false;$('floatChartTip').setAttribute('aria-pressed','false');scheduleDraw();
}
function resetChartView(){
  S.overviewZoom={range:null,back:[],selecting:false};cleanCursor();
}
function positionChartTip(){
  const tip=$('chartTip'),wrap=tip.parentElement;
  if(tip.hidden||!wrap.clientWidth)return;
  const maxX=Math.max(0,wrap.clientWidth-tip.offsetWidth),maxY=Math.max(0,wrap.clientHeight-tip.offsetHeight);
  const pos=S.tipPosition||{x:Math.max(0,maxX-8),y:8};
  tip.style.left=Math.max(0,Math.min(pos.x,maxX))+'px';
  tip.style.top=Math.max(0,Math.min(pos.y,maxY))+'px';
}
function pointAtPointer(canvas,e){
  const c=canvas._chart;if(!c?.points.length)return null;
  const rect=canvas.getBoundingClientRect(),f=Math.min(1,Math.max(0,(e.clientX-rect.left-c.pad.l)/(c.w-c.pad.l-c.pad.r)));
  const t=c.t0*(1-f)+c.t1*f;
  let lo=0,hi=c.points.length-1;while(lo<hi){const mid=(lo+hi)>>1;if(c.xValue(c.points[mid])<t)lo=mid+1;else hi=mid;}
  if(lo>0&&Math.abs(c.xValue(c.points[lo-1])-t)<Math.abs(c.xValue(c.points[lo])-t))lo--;
  return c.points[lo];
}
function zoomControls(prefix){
  return ['Select','In','Back','Reset'].map(key=>$(prefix+key));
}
function updateZoomControls(prefix,view,points){
  const [select,more,back,reset]=zoomControls(prefix);
  select.disabled=points.length<2;more.disabled=points.length<=2;
  select.setAttribute('aria-pressed',String(!!view.selecting));
  back.disabled=!view.back.length;reset.disabled=!view.range&&!view.selecting;
  const note=$(prefix+'Note');
  const text=view.selecting?'在图上横向拖动选区':view.range&&points.length?
    '放大 '+view.back.length+' 级 · 样本 '+(points[0].row+1)+'–'+(points[points.length-1].row+1):'';
  if(note.textContent!==text)note.textContent=text;
}
function bindPlotZoom(canvas,prefix,getView,clear){
  let drag=null,suppressClick=false;
  const [select,more,back,reset]=zoomControls(prefix);
  const band=canvas.parentElement.querySelector('.zoom-band');
  function end(){
    drag=null;band.hidden=true;
  }
  function change(range){
    const view=getView();
    if(range){
      const pts=canvas._chart?.points;
      if(!pts?.length||pts[0].row===range[0]&&pts[pts.length-1].row===range[1])return;
      view.back.push(view.range);
      if(view.back.length>25)view.back.shift();
    }else view.back=[];
    view.range=range;view.selecting=false;end();clear();scheduleDraw();
  }
  select.onclick=()=>{const view=getView();view.selecting=!view.selecting;end();scheduleDraw();};
  more.onclick=()=>{
    const pts=canvas._chart?.points;if(!pts||pts.length<=2)return;
    const cursor=getView().cursor??S.cursorRow,focus=pointAtRow(pts,cursor),size=Math.max(2,Math.ceil(pts.length/2));
    const i=focus?focus.row-pts[0].row:Math.floor(pts.length/2);
    const a=Math.max(0,Math.min(i-Math.floor(size/2),pts.length-size));
    change([pts[a].row,pts[a+size-1].row]);
  };
  back.onclick=()=>{
    const v=getView();if(!v.back.length)return;
    v.range=v.back.pop();v.selecting=false;end();clear();scheduleDraw();
  };
  reset.onclick=()=>change(null);
  canvas.addEventListener('pointerdown',e=>{
    suppressClick=false;
    if(!getView().selecting||e.button!==0||!canvas._chart?.points.length)return;
    drag={id:e.pointerId,start:e.clientX};
    canvas.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  canvas.addEventListener('pointermove',e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const bounds=canvas.getBoundingClientRect(),c=canvas._chart;
    const clamp=x=>Math.max(c.pad.l,Math.min(x-bounds.left,c.w-c.pad.r));
    const a=clamp(drag.start),b=clamp(e.clientX);
    band.style.left=Math.min(a,b)+'px';band.style.width=Math.abs(a-b)+'px';band.hidden=false;
  });
  canvas.addEventListener('pointerup',e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const start=drag.start;end();suppressClick=true;
    if(Math.abs(e.clientX-start)<7)return;
    const a=pointAtPointer(canvas,{clientX:start}),b=pointAtPointer(canvas,e);
    if(a&&b&&a.row!==b.row)change([Math.min(a.row,b.row),Math.max(a.row,b.row)]);
  });
  canvas.addEventListener('pointercancel',end);
  canvas.addEventListener('lostpointercapture',end);
  canvas.addEventListener('click',e=>{
    if(!suppressClick&&!getView().selecting)return;
    suppressClick=false;e.stopImmediatePropagation();
  },true);
  // Ignore drag-mode clicks; double-click is a shortcut only on mouse.
  canvas.addEventListener('dblclick',e=>{if(e.pointerType!=='touch'&&!getView().selecting&&getView().range)change(null);});
  canvas.addEventListener('keydown',e=>{
    if(e.key==='Escape'&&getView().selecting){getView().selecting=false;end();scheduleDraw();}
  });
}
function openSignalDetail(feature,title,points=visiblePoints(),note=S.signalValueNote||''){
  S.signalDetail={feature,title,note,base:points.slice(),range:null,back:[],selecting:false,cursor:null,pinned:false};
  $('signalDetailTitle').textContent=title;
  $('signalDetailInfo').textContent=note;
  const full=$('detailFull'),label=feature.raw?'完整预览范围':'全部样本';
  full.title=label;full.setAttribute('aria-label',label);
  $('signalDialog').showModal();scheduleDraw();
}
function bindDetailInspector(){
  resetChartView();
  const main=$('mainChart'),detail=$('signalDetailCanvas'),dialog=$('signalDialog');
  bindPlotZoom(main,'chartZoom',()=>S.overviewZoom,cleanCursor);
  bindPlotZoom(detail,'detailZoom',()=>S.signalDetail,()=>{
    if(S.signalDetail){S.signalDetail.cursor=null;S.signalDetail.pinned=false;}
  });
  $('closeSignalDialog').onclick=()=>dialog.close();
  dialog.addEventListener('close',()=>{S.signalDetail=null;detail._base=null;detail._chart=null;scheduleDraw();});
  $('saveSignalPlot').onclick=()=>{if(S.signalDetail)savePlot(detail.id,null,S.signalDetail);};
  $('detailFull').onclick=()=>{
    const v=S.signalDetail;if(!v)return;
    if(!v.feature.raw)v.base=S.points.slice();
    v.range=null;v.back=[];v.selecting=false;v.cursor=null;v.pinned=false;scheduleDraw();
  };
  detail.onpointermove=e=>{
    const v=S.signalDetail;if(!v||v.pinned||v.selecting)return;
    const p=pointAtPointer(detail,e);if(p&&v.cursor!==p.row){v.cursor=p.row;scheduleDraw();}
  };
  detail.onclick=e=>{
    const v=S.signalDetail,p=pointAtPointer(detail,e);
    if(!v||!p)return;
    v.pinned=!v.pinned;v.cursor=p.row;scheduleDraw();
  };
  detail.onpointerleave=()=>{const v=S.signalDetail;if(v&&!v.pinned){v.cursor=null;scheduleDraw();}};
  detail.addEventListener('keydown',e=>{
    const v=S.signalDetail,pts=detail._chart?.points;
    if(!v||!pts?.length)return;
    if(e.key==='Escape'){if(v.cursor!==null){e.preventDefault();v.cursor=null;v.pinned=false;scheduleDraw();}return;}
    if(!['ArrowLeft','ArrowRight'].includes(e.key))return;
    e.preventDefault();const p=pointAtRow(pts,v.cursor)||pts[pts.length-1],i=p.row-pts[0].row+(e.key==='ArrowLeft'?-1:1);
    v.cursor=pts[Math.min(pts.length-1,Math.max(0,i))].row;v.pinned=true;scheduleDraw();
  });
  $('floatChartTip').onclick=()=>{
    if(S.floatTip){$('dockChartTip').click();return;}
    const pts=visiblePoints(),point=pointAtRow(pts,S.cursorRow)||pts.at(-1);
    if(!point)return;
    S.cursorRow=point.row;S.cursorPinned=true;S.floatTip=true;
    $('floatChartTip').setAttribute('aria-pressed','true');scheduleDraw();
  };
  $('dockChartTip').onclick=()=>{
    S.floatTip=false;$('floatChartTip').setAttribute('aria-pressed','false');$('floatChartTip').focus({preventScroll:true});scheduleDraw();
  };
  const handle=$('dragChartTip'),tip=$('chartTip');
  let move=null;
  handle.onpointerdown=e=>{
    if(e.button!==0)return;
    move={id:e.pointerId,x:e.clientX-tip.offsetLeft,y:e.clientY-tip.offsetTop};
    handle.setPointerCapture(e.pointerId);e.preventDefault();
  };
  handle.onpointermove=e=>{
    if(move?.id!==e.pointerId)return;
    S.tipPosition={x:e.clientX-move.x,y:e.clientY-move.y};positionChartTip();
  };
  handle.onlostpointercapture=()=>{move=null;};
  handle.onkeydown=e=>{
    const v={ArrowLeft:[-12,0],ArrowRight:[12,0],ArrowUp:[0,-12],ArrowDown:[0,12]}[e.key];
    if(!v)return;
    e.preventDefault();S.tipPosition={x:tip.offsetLeft+v[0],y:tip.offsetTop+v[1]};positionChartTip();
  };
}
function draw(){
  const captureOnly=!!S.runtime?.capture_only,captureChanged=document.body.classList.contains('capture-only')!==captureOnly;document.body.classList.toggle('capture-only',captureOnly);if(captureChanged)document.dispatchEvent(new Event('fluxscope-run-change'));
  if(S.browserEdition){const remote=S.remoteSource?.id===S.run?S.remoteSource:null;let banner=$('remoteRunSource');if(!banner){banner=document.createElement('p');banner.id='remoteRunSource';banner.className='hint';document.querySelector('.config-panel').prepend(banner)}banner.hidden=!remote;banner.textContent=remote?'当前轨迹：云端推理 · '+remote.model+' / '+remote.weight+' / '+remote.dataset+(remote.sample?' · 每 '+remote.sample.stride+' 点展示 / 原始 '+remote.sample.total+' 点，导出仅含展示样本':' · 全量结果')+'（点击回放云端结果；新任务请选择新建本地推理）':'';const connection=$('connection');if(connection){connection.innerHTML=remote?'<i></i> 云端推理结果':'<i></i> 浏览器推理';connection.title=remote?'计算和统计来自服务器；当前浏览器展示已接收结果':'GRU 在当前浏览器计算'}}
  const css=getComputedStyle(document.documentElement),accent=css.getPropertyValue('--accent').trim(),orange=css.getPropertyValue('--orange').trim(),pts=visiblePoints();
  const axis=dataAxis();
  if(S.tab==='raw')for(const {i,points} of S.raw?.visible||[]){
    drawCanvas($('rawCanvas'+i),points,[{value:p=>p.features[0],color:accent}],true,'',false,axis,{axes:true,key:'raw:'+i});
  }
  const trace=(o,canvas)=>{
    const {unit:u,factor}=presentation(o),colors=seriesColors(css,o);
    const scaled=v=>Number.isFinite(v)?v*factor:null;
    const warm=warmupCount();
    const series=[
      ...(curveVisibility.prediction?[{value:p=>!curveVisibility.warmup&&p.row<warm?null:scaled(resultFor(p,o).prediction),color:colors.forecast}]:[]),
      ...(curveVisibility.truth&&hasTruth(o)?[{value:p=>scaled(resultFor(p,o).truth),color:colors.truth,dash:true}]:[])
    ];
    drawCanvas(canvas,pts,series,false,o.label+(u?' ('+u+')':''),false,axis,{key:[o.id,factor,warm,curveVisibility.prediction,curveVisibility.truth,curveVisibility.warmup],noXCaption:canvas.id==='mainChart'});
    if(pts.length&&!canvas._chart){const ctx=canvas.getContext('2d');ctx.fillStyle=css.getPropertyValue('--muted').trim();ctx.font='12px sans-serif';ctx.textAlign='center';ctx.fillText('当前没有可见曲线',canvas.clientWidth/2,canvas.clientHeight/2);}
  };
  const main=focusSpec(), inspection=pointAtRow(pts,S.cursorRow);
  trace(main,$('mainChart'));
  S.visibleTargets?.forEach((o,i)=>trace(o,$('targetCanvas'+i)));
  renderTargetCharts(inspection||pts[pts.length-1],!!inspection);
  const comparing=S.signalView?.mode==='compare', cursor=comparing&&pointAtRow(pts,S.cursorRow);
  updateSignalValues(cursor||pts[pts.length-1]);
  $('signalCursor').classList.toggle('hidden',!comparing||!pts.length);
  $('signalCursor').textContent=pts.length?(cursor?'游标读数 · ':'最新读数 · ')+axisReadout(cursor||pts[pts.length-1]):'';
  for(const {i} of S.signalView?.visible||[])drawCanvas($('featureCanvas'+i),pts,[{value:p=>p.features?.[i],color:[accent,'#9a8b60','#6993a1','#9976a0'][i%4]}],true,'',comparing,axis,{key:'signal:'+i,axes:true});
  drawCanvas($('errorChart'),pts,[{value:p=>converted(resultFor(p,main).error,main),color:orange}],true,'',false,axis,{key:['residual',main.id,presentation(main).factor]});
  const view=S.overviewZoom;
  $('mainChart').classList.toggle('select-zoom',view.selecting);
  $('saveChart').disabled=!$('mainChart')._chart?.points.length;
  $('refreshChart').disabled=!pts.length;
  const dock=$('targetInspect').parentElement;
  dock.classList.toggle('hidden',!inspection||!!S.floatTip);
  $('floatChartTip').disabled=!pts.length;
  updateZoomControls('chartZoom',view,pts);
  const v=S.signalDetail;
  if(v&&$('signalDialog').open){
    const subset=zoomPoints(v,v.base),canvas=$('signalDetailCanvas'),i=v.feature.i;
    canvas.classList.toggle('select-zoom',v.selecting);
    drawCanvas(canvas,subset,[{value:p=>p.features?.[i],color:accent}],false,v.title,false,axis,{key:'detail:'+i,cursor:v.cursor,noWarmup:true});
    updateZoomControls('detailZoom',v,subset);
    $('saveSignalPlot').disabled=!subset.length;
    const p=pointAtRow(subset,v.cursor)||subset[subset.length-1];
    $('signalDetailValues').textContent=p?(v.cursor===null?(v.feature.raw?'末点 · ':'最新 · '):'')+axisReadout(p)+' · 数值 '+displayNum(p.features?.[i]):'暂无数据';
  }
}
function scheduleDraw(){if(!S.frame){S.frame=true;requestAnimationFrame(()=>{S.frame=false;draw();});}}
function bind(){
  document.body.classList.add('compact-studio');
  bindSignalBrowser();bindDetailInspector();
  const feedback=$('toast');document.querySelector('.breadcrumb').after(feedback);
  feedback.setAttribute('aria-live','polite');feedback.setAttribute('aria-atomic','true');

  $('modelSelect').parentElement.before($('collectionSelect').parentElement);
  document.querySelectorAll('.section-label>span:first-child').forEach(el=>{el.textContent=el.textContent.replace('01 /','01 ·').replace('02 /','02 ·');});
  const advanced=document.createElement('dialog');advanced.id='advancedDialog';
  advanced.innerHTML='<div class="modal-head"><h2>数据映射与运行环境</h2><button type="button" class="dialog-close" id="closeAdvanced" aria-label="关闭" title="关闭"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><div id="advancedBody"></div>';
  document.body.append(advanced);
  const button=document.createElement('button');button.className='secondary full';button.id='openAdvanced';button.textContent='数据映射 / Python环境 ⚙';
  document.querySelector('.config-panel').append(button);
  for(const d of [...document.querySelectorAll('.config-panel>details')]){d.open=true;d.querySelector('summary').style.display='none';$('advancedBody').append(d);}
  const envLabel=$('envSelect').parentElement;$('advancedBody').prepend(envLabel);envLabel.after($('scanEnvs'));
  const envInfo=document.createElement('p');envInfo.id='environmentInfo';envInfo.className='environment-info hint';
  $('scanEnvs').after(envInfo);
  const mappingIntro=document.createElement('p');mappingIntro.className='hint';
  mappingIntro.textContent='必需输入由所选模型声明。请选择文件中对应的数据列；真值可不提供。';
  $('mappingStatus').before(mappingIntro);
  button.onclick=()=>$('advancedDialog').showModal();$('closeAdvanced').onclick=()=>$('advancedDialog').close();
  const results=document.createElement('dialog');results.id='resultsDialog';
  results.innerHTML='<div class="modal-head"><h2>结果导出与运行诊断</h2><button type="button" class="dialog-close" id="closeResults" aria-label="关闭" title="关闭"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div>';
  document.body.append(results);results.append($('resultActions'),document.querySelector('.event-card'));
  const resultButton=document.createElement('button');resultButton.className='secondary';resultButton.id='openResults';resultButton.textContent='结果 / 日志';
  $('themeToggle').before(resultButton);resultButton.onclick=()=>$('resultsDialog').showModal();$('closeResults').onclick=()=>results.close();
  document.querySelector('.readout-foot').textContent='不裁剪预测；按目标单位显示。';
  document.querySelector('.lcd-meter').hidden=true;
  const cleanText=document.createTreeWalker($('guidePage'),NodeFilter.SHOW_TEXT);
  while(cleanText.nextNode())cleanText.currentNode.textContent=displayName(cleanText.currentNode.textContent);
  const residual=document.createElement('div');residual.className='residual-chart';residual.innerHTML='<span>逐点误差</span><canvas id="errorChart" aria-label="当前观测区间预测误差"></canvas>';
  document.querySelector('.readout-stats').before(residual);
  document.querySelector('.page-heading').remove();
  document.querySelectorAll('.section-label').forEach(el=>{if(el.textContent.includes('03 /'))el.remove();});
  document.querySelectorAll('.nav').forEach(b=>b.onclick=()=>showTab(b.dataset.tab==='studio'&&S.view==='raw'?'raw':b.dataset.tab));
  bindImportQueues();
  $('goImport').onclick=()=>showTab('assets');
  const openImport=(card,id)=>{
    showTab('assets');$(card).scrollIntoView({block:'nearest'});$(id).focus({preventScroll:true});
  };
  $('chooseLocalData').onclick=()=>{selectImportRole(S.view);openImport('importDataCard','pickDataFile');};
  $('importRaw').onclick=()=>selectImportRole('raw');
  $('importProcessed').onclick=()=>selectImportRole('normalized');
  $('demoRun').onclick=guard(()=>demo('normalized'));
  $('demoRaw').onclick=guard(()=>demo('raw'));
  $('chooseLocalModel').onclick=()=>openImport('importModelCard','pickModelFile');
  $('exitDemo').onclick=guard(exitDemo);
  $('clearBrowserResources').onclick=guard(async()=>{
    if(S.active||S.starting||S.importing)throw Error('请先完成当前操作。');
    if(!confirm('清除本浏览器中已导入的数据和模型？原始文件和运行档案会保留。'))return;
    await api('/api/clear-resources',{});
    S.catalog=await api('/api/catalog');registeredFiles.raw=[];registeredFiles.normalized=[];registeredFiles.model=[];
    clearPrediction();S.views={raw:{},normalized:{}};S.lastPredictionForm=null;
    refreshDatasetGroups();renderDatasets();renderLibrary();saveWorkspace();toast('已清除本机导入资源，运行档案仍保留。');
  });
  $('rawSearch').oninput=()=>{if(S.raw?.data){S.raw.page=0;renderRawCharts();}};
  $('rawPrev').onclick=()=>{if(S.raw?.data){S.raw.page--;renderRawCharts();}};
  $('rawNext').onclick=()=>{if(S.raw?.data){S.raw.page++;renderRawCharts();}};
  $('modelSelect').onchange=()=>{syncSelection('model',$('modelSelect').value);};
  $('collectionSelect').onchange=()=>syncSelection('collection',$('collectionSelect').value);
  $('weightSelect').onchange=()=>weightChanged();
  $('datasetGroup').onchange=()=>renderDatasets();
  $('inputKind').onchange=()=>showTab($('inputKind').value==='raw'?'raw':'studio');
  $('dataSelect').onchange=()=>dataChanged();
  $('warmup').oninput=()=>{updateScoreNote();syncCurveControls();scheduleDraw();};
  for(const [id,key] of [['mainPredLegend','prediction'],['mainTruthLegend','truth'],['warmupCurve','warmup']]) $(id).onclick=()=>{curveVisibility[key]=!curveVisibility[key];syncCurveControls();scheduleDraw();};
  $('targetDisplay').onchange=()=>{
    S.displayModes?.set(focusSpec().id,$('targetDisplay').value);
    renderTargets(activeSpecs());
  };
  $('timeColumn').onchange=()=>{bindOutputOptions(currentTargets(true));handleMappingState();};
  $('addOutput').onclick=addOutput;
  $('envSelect').onchange=()=>{$('pythonPath').value=$('envSelect').value;$('probeResult').textContent='';};
  $('startBtn').onclick=guard(start);
  $('pauseBtn').onclick=guard(async()=>{if(!S.active||S.ending)return;if(S.replay){pauseReplay();return}const paused=!S.paused;await control({paused});S.paused=paused;$('pauseBtn').textContent=S.paused?'▶ 继续':'Ⅱ 暂停';setStatus(S.paused?'paused':'running');log(S.paused?'已暂停；隐藏状态保留。':'继续当前序列。');});
  const endDialog=$('endRunDialog');
  $('stopBtn').onclick=()=>{
    if(!S.active||S.ending||endDialog.open)return;if(S.replay){finishReplay(true);return}
    endDialog.dataset.run=S.run;endDialog.returnValue='cancel';endDialog.showModal();
  };
  endDialog.addEventListener('close',guard(async()=>{
    if(endDialog.returnValue!=='end'||endDialog.dataset.run!==S.run||!S.active||S.ending)return;
    S.ending=true;$('pauseBtn').disabled=$('stopBtn').disabled=true;
    try{await control({stop:true,paused:false});if(S.active){S.paused=false;setStatus('stopping');log('已请求结束，保存已完成的结果。');}}
    catch(error){S.ending=false;if(S.active)$('pauseBtn').disabled=$('stopBtn').disabled=false;throw error;}
  }));
  $('speedRange').oninput=guard(async()=>{$('speedLabel').textContent=speedNames[Number($('speedRange').value)];if(!S.ending&&!S.replay)await control({speed:speed()});});
  $('themeToggle').onclick=()=>{document.documentElement.dataset.theme=document.documentElement.dataset.theme==='dark'?'light':'dark';setActionIcon($('themeToggle'),document.documentElement.dataset.theme==='dark'?'sun':'moon','切换主题');scheduleDraw();};
  const more=$('plotMore'),group=$('plotExtras');
  const closeMore=()=>more.setAttribute('aria-expanded','false');
  more.onclick=()=>more.setAttribute('aria-expanded',String(more.getAttribute('aria-expanded')!=='true'));
  group.addEventListener('click',e=>{if(e.target.closest('button')&&more.getAttribute('aria-expanded')==='true'){closeMore();if(more.offsetWidth)more.focus();}});
  document.addEventListener('click',e=>{if(!e.target.closest('.primary-chart-tools'))closeMore();});
  more.closest('.primary-chart-tools').addEventListener('keydown',e=>{if(e.key==='Escape'&&more.getAttribute('aria-expanded')==='true'){closeMore();more.focus();}});
  $('chartWindow').onchange=()=>{resetChartView();if(more.getAttribute('aria-expanded')==='true'){closeMore();if(more.offsetWidth)more.focus();}};
  window.addEventListener('resize',scheduleDraw);
  if(typeof ResizeObserver==='function'){
    const observer=new ResizeObserver(scheduleDraw);
    observer.observe($('mainChart').parentElement);
    let numberFrame=0;const numberObserver=new ResizeObserver(()=>{if(!numberFrame)numberFrame=requestAnimationFrame(()=>{numberFrame=0;fitReadout();});});numberObserver.observe($('lcdValue').parentElement);
  }
  $('saveChart').onclick=()=>savePlot('mainChart',focusSpec());
  $('refreshChart').onclick=()=>{
    document.querySelectorAll('#studioPage canvas').forEach(c=>{c._base=null;});
    scheduleDraw();toast('已重绘当前视图，保留范围与游标。');
  };
  $('clearTargetCursor').onclick=cleanCursor;
  $('targetFocus').onchange=()=>switchTarget($('targetFocus').value);
  $('targetPrev').onclick=()=>{S.targetPage--;renderTargets(activeSpecs());};
  $('targetNext').onclick=()=>{S.targetPage++;renderTargets(activeSpecs());};
  $('scanEnvs').onclick=guard(async()=>{const r=await api('/api/envs');options($('envSelect'),r.envs.map(x=>({id:x.path,name:x.name})),python());toast('已扫描 '+r.envs.length+' 个Python环境。');});
  $('probeBtn').onclick=guard(async()=>{const b=$('probeBtn');b.disabled=true;$('probeResult').textContent='正在检测依赖与硬件…';try{const p=await api('/api/probe',{python:python()});$('probeResult').textContent='Python '+p.version+' · CUDA '+(p.cuda?'可用':'不可用')+' · '+Object.entries(p.packages).map(([k,v])=>k+': '+v).join(' / ');}finally{b.disabled=false;}});
  $('previewBtn').onclick=guard(async()=>{const b=$('previewBtn');b.disabled=true;try{const d=selectedData();const p=await api('/api/preview',{python:python(),data_path:d.path,format:d.format||{}});$('statsContent').innerHTML='<p>'+p.rows+' 行 · '+p.columns.length+' 列</p><div class="table-scroll"><table><tr>'+p.columns.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr>'+p.sample.map(r=>'<tr>'+p.columns.map(c=>'<td>'+esc(r[c])+'</td>').join('')+'</tr>').join('')+'</table></div><pre>'+esc(JSON.stringify(p.numeric,null,2))+'</pre>';$('statsDialog').showModal();}finally{b.disabled=false;}});
  $('detailsToggle').onclick=()=>{$('statsContent').innerHTML='<table>'+Object.entries(S.summary||{status:'暂无完整统计，请先运行',received:S.points.length}).map(([k,v])=>'<tr><td>'+esc(k)+'</td><td>'+esc(displayName(typeof v==='object'?JSON.stringify(v):v))+'</td></tr>').join('')+'</table>';$('statsDialog').showModal();};
  $('closeStats').onclick=()=>$('statsDialog').close();
  $('importDataBtn').onclick=guard(importData);$('importModelBtn').onclick=guard(importModel);
  initArchivePresentation();
  $('refreshHistory').onclick=guard(loadHistory);
  $('closeEndRun').onclick=()=>$('endRunDialog').close('cancel');
  $('historyList').onclick=guard(async e=>{
    const details=e.target.closest('[data-run-details]');if(details){showHistoryDetails(details.dataset.runDetails);return;}
    if(e.target.dataset.deleteRun){
      const id=e.target.dataset.deleteRun;
      if(S.active||S.starting||S.loadingRun)throw Error('请先结束当前运行。');
      if(S.browserEdition&&id.startsWith('RUN_remote_')){await deleteRemoteRun(id);return}
      if(!confirm('删除这次运行记录？可从Archive/deleted_runs恢复。'))return;
      await api('/api/delete-run',{id});
      if(S.run===id){
        resetChartView();clearTimeout(S.timer);S.run=null;S.points=[];S.summary=null;S.runOutputs=null;S.runModel=null;S.runTargets=null;S.seenTruth=null;S.cursorRow=null;S.cursorPinned=false;
        $('resultActions').classList.add('hidden');
        resetReadout();handleMappingState();setStatus('ready');$('chartEmpty').classList.remove('hidden');
        $('chartEmpty').querySelector('b').textContent='等待数据流入';scheduleDraw();
      }
      await loadHistory();toast('已删除');
    }
    if(e.target.dataset.loadRun)await loadRun(e.target.dataset.loadRun);
    if(e.target.dataset.runReport)download('runs/'+e.target.dataset.runReport+'/report.html');
  });
  $('downloadCsv').onclick=()=>download('runs/'+S.run+'/predictions.csv');
  $('downloadSummary').onclick=()=>download('runs/'+S.run+'/summary.json');
  $('downloadReport').onclick=()=>download('runs/'+S.run+'/report.html');
  $('exportPackage').onclick=guard(async()=>{if(S.browserEdition){window.open('https://github.com/jimjury/FluxScope-Hub/archive/refs/heads/main.zip','_blank','noopener');return}const b=$('exportPackage');b.disabled=true;b.textContent='正在打包…';try{const r=await api('/api/package',{});download(r.path);toast('压缩包已生成：'+num(r.bytes/1024/1024)+' MiB');}finally{b.disabled=false;b.textContent='打包分享 ↗';}});
  $('featureCharts').onpointermove=e=>{
    if(S.signalView?.mode!=='compare'||S.cursorPinned||S.overviewZoom.selecting||e.target.tagName!=='CANVAS')return;
    const p=pointAtPointer(e.target,e);
    if(p&&p.row!==S.cursorRow){S.cursorRow=p.row;scheduleDraw();}
  };
  $('featureCharts').onpointerleave=()=>{if(S.signalView?.mode==='compare'&&!S.cursorPinned)cleanCursor();};
  $('mainChart').onpointermove=e=>{
    if(S.cursorPinned||S.overviewZoom.selecting)return;
    const p=pointAtPointer($('mainChart'),e);
    if(p&&p.row!==S.cursorRow){S.cursorRow=p.row;scheduleDraw();}
  };
  $('mainChart').onclick=e=>{
    const p=pointAtPointer($('mainChart'),e);if(!p)return;
    S.cursorPinned=S.floatTip||!S.cursorPinned;S.cursorRow=p.row;scheduleDraw();
  };
  $('mainChart').onpointerleave=()=>{if(!S.cursorPinned)cleanCursor();};
  const inspectSecondary=(e,toggle)=>{
    if(!e.target.matches('canvas[data-target-index]')||S.overviewZoom.selecting)return;
    const p=pointAtPointer(e.target,e);if(!p)return;
    if(toggle)S.cursorPinned=S.floatTip||!S.cursorPinned;
    else if(S.cursorPinned||S.cursorRow===p.row)return;
    S.cursorRow=p.row;scheduleDraw();
  };
  $('extraTargets').onpointermove=e=>inspectSecondary(e,false);
  $('extraTargets').onclick=e=>inspectSecondary(e,true);
  $('extraTargets').onpointerleave=()=>{if(!S.cursorPinned)cleanCursor();};
  const keys=e=>{
    if(e.key==='Escape'){cleanCursor();return;}
    if(!['ArrowLeft','ArrowRight'].includes(e.key)||e.target.tagName!=='CANVAS')return;
    const pts=visiblePoints();if(!pts.length)return;
    e.preventDefault();
    const p=pointAtRow(pts,S.cursorRow),i=p?pts.indexOf(p):pts.length-1;
    S.cursorRow=pts[Math.max(0,Math.min(pts.length-1,i+(e.key==='ArrowLeft'?-1:1)))].row;
    S.cursorPinned=true;scheduleDraw();
  };
  $('mainChart').addEventListener('keydown',keys);
  $('extraTargets').addEventListener('keydown',keys);
  $('mainChart').tabIndex=0;
  initWorkspaceLayout();
  initSpatialLayout();
}
async function boot(){
 try{
  bind();
  const r=await api('/api/bootstrap');S.token=r.token;S.catalog=r.catalog;S.capabilities=r.capabilities||{};S.browserEdition=r.root?.startsWith('GitHub Pages');
  $('version').textContent='v'+r.version;$('footerPath').textContent=S.browserEdition?'浏览器本地计算':r.root;
  options($('envSelect'),r.envs.map(x=>({id:x.path,name:x.name})),r.settings.python||r.envs.find(x=>x.current)?.path);
  $('pythonPath').value=$('envSelect').value;
  if(S.browserEdition){
    $('openAdvanced').textContent='数据映射与运行环境';
    $('advancedBody').prepend($('environmentInfo'));
    for(const heading of document.querySelectorAll('.config-panel .section-label>span:first-child'))if(heading.textContent==='执行环境')heading.textContent='映射与评分';
    $('envSelect').parentElement.remove();$('scanEnvs').remove();$('pythonPath').closest('details').remove();$('openAdvanced').textContent='列映射与评分';$('advancedDialog').querySelector('h2').textContent='列映射与评分';
    $('environmentInfo').textContent='计算在当前浏览器运行，导入资源保存在当前设备。';
    $('clearBrowserResources').classList.remove('hidden');
    if(r.storage_warning){$('browserStorageNote').classList.remove('hidden');$('browserStorageNote').textContent='⚠ '+r.storage_warning;}
  }else $('environmentInfo').textContent='选择已检测到的本机 Python / Conda，或手动填写解释器的完整路径，再检测依赖。';
  refreshDatasetGroups();renderDatasets();
   {
     try{restoreWorkspace(readWorkspace());}catch{}
     setPlaybackSpeed('1');
    document.addEventListener('change',saveWorkspace);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)saveWorkspace();});
  }
  if($('assetCount'))$('assetCount').textContent=S.catalog.weights.length+' 套配置';renderLibrary();updateDemoCard();scheduleDraw();
  log('本地观测台就绪。当前资源：'+S.catalog.models.length+'种模型 / '+S.catalog.weights.length+'项权重配置 / '+S.catalog.datasets.length+'份数据。');
  if(S.browserEdition)await refreshRemoteRuns();
  const remoteRun=new URLSearchParams(location.search).get('run');if(window.FLUX_TASK_PROFILE?.id!=='soh'&&S.browserEdition&&/^RUN_remote_[a-f0-9]{32}(_sample_[0-9]+)?$/.test(remoteRun||''))await loadRun(remoteRun);
 }catch(e){if(window.FluxWorkbenchLayout){window.FluxWorkbenchBootError=true;const loading=$('workbenchLoading');if(loading){loading.replaceChildren();const message=document.createElement('p');message.textContent='观测台初始化失败，请刷新页面重试。';const retry=document.createElement('button');retry.type='button';retry.textContent='刷新重试';retry.onclick=()=>location.reload();loading.append(message,retry);}}throw e;
 }finally{window.FluxWorkbenchReady=!window.FluxWorkbenchBootError;if(!window.FluxWorkbenchLayout)finishWorkbenchLoading();if(window.FluxWorkbenchReady)document.dispatchEvent(new Event('fluxscope-workbench-ready'));}
}
function finishWorkbenchLoading(){document.documentElement.classList.remove('workbench-loading');document.body.removeAttribute('aria-busy');document.getElementById('workbenchLoading')?.remove();}

guard(boot)();



// Mobile work areas share the original controls, results and chart renderers.
function initMobileWorkAreas(layout={}){
 const adapted=!!layout.adapted;
 const root=document.documentElement,rail=document.querySelector('.rail'),brand=layout.brand||rail.querySelector('.brand'),panel=rail.querySelector('.config-panel'),actions=layout.actions||document.querySelector('.top-actions'),studio=$('studioPage'),bar=$('transport');
 const home=document.createComment('configuration position'),brandHome=document.createComment('brand position'),actionHome=document.createComment('tools position');panel.before(home);brand.before(brandHome);actions.before(actionHome);
 function sheet(title){const d=document.createElement('dialog');d.className='mobile-sheet';d.setAttribute('aria-label',title);const h=document.createElement('div');h.className='mobile-sheet-head';const t=document.createElement('h2');t.textContent=title;const close=dialogCloseButton('');close.onclick=()=>d.close();h.append(t,close);d.append(h);document.body.append(d);d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();}});return d;}
 const downloadHome=document.createComment('desktop download'),downloadButton=$('exportPackage');downloadButton.before(downloadHome);
 const available=()=>{const zoom=cssPageZoom();return {zoom,width:document.body.clientWidth||innerWidth/zoom,height:Math.min(innerHeight,window.visualViewport?.height||innerHeight)/zoom};};
 const parameters=initParameterSections(adapted?{mobile:()=>available().width<=950}:{});
 const config=sheet('参数与连接'),tools=sheet('更多操作'),head=document.createElement('div');head.className='mobile-head';
 const command=document.createElement('div');command.className='mobile-head-actions';
 for(const [label,dialog] of [['参数',config],['更多',tools]]){const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=label;button.onclick=()=>dialog.showModal();command.append(button);}head.append(command);
 const views=document.createElement('div');views.className='mobile-work-views';views.setAttribute('role','group');views.setAttribute('aria-label','观测内容');let selected='chart';
 const chart=document.querySelector('.chart-card'),readout=document.querySelector('.readout-card'),metrics=studio.querySelector('.metric-grid'),lower=studio.querySelector('.lower-grid'),inputs=studio.querySelector('.inputs-card'),performance=document.querySelector('.performance-card'),residual=document.querySelector('.residual-chart'),flow=studio.querySelector('.flowbar');
 const metricsHome=document.createComment('metric position'),performanceHome=document.createComment('performance position'),barHome=document.createComment('transport position');metrics.before(metricsHome);performance.before(performanceHome);bar.before(barHome);
 const residualHome=document.createComment('error plot position'),flowHome=document.createComment('task context position');residual.before(residualHome);flow.before(flowHome);
 const buttons=[];
 for(const [key,label] of [['chart','轨迹'],['metrics','指标'],['inputs','输入']]){const button=document.createElement('button');button.type='button';button.textContent=label;button.onclick=()=>{selected=key;if(S.tab!=='studio')showTab('studio');fit();scheduleDraw();};views.append(button);buttons.push([key,button]);}studio.prepend(views);
 const nav=layout.nav||rail.querySelector('nav'),navHome=document.createComment('navigation position'),viewHome=document.createComment('work view position');nav.before(navHome);views.before(viewHome);nav.setAttribute('aria-label','主要页面');
 const extras=(layout.more||[]).filter(Boolean).map(node=>{const home=document.createComment('mobile action position');node.before(home);return {node,home};});
 const plotSheet=sheet('图表工具'),plotTools=chart.querySelector('.primary-chart-tools'),plotHome=document.createComment('chart tools position');plotTools.before(plotHome);
 const plotTrigger=document.createElement('button');plotTrigger.type='button';plotTrigger.className='plot-icon mobile-plot-trigger';plotTrigger.textContent='⋯';plotTrigger.setAttribute('aria-label','图表工具');plotTrigger.onclick=()=>plotSheet.showModal();chart.querySelector('.card-head').append(plotTrigger);
 tools.addEventListener('click',e=>{const button=e.target.closest('.top-actions button,#openResults,#experimentToolsOpen');if(button&&button.id!=='themeToggle'&&tools.open)tools.close();});
 nav.addEventListener('click',e=>{if(e.target.closest('[data-tab]')&&tools.open)tools.close();});
 const regions=[[chart,['chart']],[readout,['chart','metrics']],[metrics,['metrics']],[inputs,['inputs']],[performance,['metrics']],[residual,['metrics']]];
 const runDetails=$('previewRunDetails'),dialogStyles=new Map();
 const contentDialogs='.mobile-sheet,#sdDialog,#previewRunDetails,#experimentTools,#advancedDialog,#resultsDialog,#signalDialog,#axisSettingsDialog,#correlationDialog,#statsDialog,#historyDetailsDialog,#otherTargetsDialog,#rawColumnsDialog';
 const mobileDialogStyles={'position':'fixed','top':'12px','right':'12px','bottom':'12px','left':'12px','width':'auto','height':'auto','min-width':'0px','min-height':'0px','max-width':'none','max-height':'none','box-sizing':'border-box','margin':'0px','overflow-y':'auto'};
 const dialogProperties=Object.keys(mobileDialogStyles);
 const setStyle=(node,name,value)=>{if(node.style.getPropertyValue(name)!==value||node.style.getPropertyPriority(name)!=='important')node.style.setProperty(name,value,'important');};
 function fitDialogs(mobile){
  for(const dialog of document.querySelectorAll(contentDialogs)){
   if(mobile){
    if(!dialogStyles.has(dialog))dialogStyles.set(dialog,dialogProperties.map(name=>[name,dialog.style.getPropertyValue(name),dialog.style.getPropertyPriority(name)]));
    // Let the fixed containing block resolve both dimensions, as in the old mobile layout.
    // No conversion between CSS zoom, visual viewport pixels and dialog coordinates.
    for(const [name,value]of Object.entries(mobileDialogStyles))setStyle(dialog,name,value);
   }else if(dialogStyles.has(dialog)){
    for(const [name,value,priority]of dialogStyles.get(dialog)){if(value)dialog.style.setProperty(name,value,priority);else dialog.style.removeProperty(name);}dialogStyles.delete(dialog);
   }
  }
 }
 function placeRunDetails(mobile){
  if(!mobile||!runDetails)return;
  if(runDetails.open){for(const node of [performance,residual])if(node.parentElement!==runDetails)runDetails.append(node);}
  else{if(performance.parentElement!==lower)lower.prepend(performance);if(residual.parentElement!==lower)lower.append(residual);}
 }
 let lastMode=false,capacityFrame=false;
 function fit(){
  if(S.runtime?.capture_only)selected='inputs';
   const {zoom,width,height}=available(),mobile=width<=950;
   const availableHeight=height+'px';if(root.style.getPropertyValue('--mobile-available-height')!==availableHeight)root.style.setProperty('--mobile-available-height',availableHeight);
   layout.beforeFit?.(width);parameters?.fit();
  const landscape=mobile&&width>=600&&height<480;document.body.classList.toggle('mobile-layout',mobile);document.body.classList.toggle('mobile-landscape',landscape);document.body.classList.toggle('mobile-medium',mobile&&width>=680&&!landscape);
   if(mobile){
   if(!lastMode&&S.signalView?.mode==='compare')selected='inputs';
     if(panel.parentElement!==config){config.append(panel,flow);(layout.headHost||rail).prepend(head);head.prepend(brand);tools.append(nav,...extras.map(e=>e.node),actions);lower.append(residual);residual.classList.add('card');plotSheet.append(plotTools);if(adapted){lower.prepend(performance);studio.querySelector('.observatory').after(metrics);document.body.append(bar);}layout.enter?.();}
  }else if(lastMode){
    if(config.open)config.close();if(tools.open)tools.close();if(plotSheet.open)plotSheet.close();plotHome.after(plotTools);home.after(panel);brandHome.after(brand);actionHome.after(actions);head.remove();residualHome.after(residual);residual.classList.remove('card');flowHome.after(flow);if(adapted){metricsHome.after(metrics);performanceHome.after(performance);barHome.after(bar);for(const {node,home}of extras)home.after(node);}layout.leave?.();
  }
   if(landscape){tools.prepend(nav);head.insertBefore(views,command);}else{if(!adapted||!mobile)navHome.after(nav);viewHome.after(views);}
  lastMode=mobile;
   placeRunDetails(mobile);fitDialogs(mobile);
   for(const [element,visible] of regions)element.hidden=mobile&&!visible.includes(selected)&&!(runDetails?.open&&(element===performance||element===residual));
  lower.hidden=mobile&&selected==='chart';studio.querySelector('.observatory').hidden=mobile&&selected==='inputs';
  for(const [key,button] of buttons){button.disabled=!!S.runtime?.capture_only&&key!=='inputs';button.setAttribute('aria-pressed',String(key===selected));button.tabIndex=0;}
  document.body.dataset.mobileView=selected;
  if(S.browserEdition){downloadButton.textContent='下载本地版';if(mobile)downloadButton.remove();else if(!downloadButton.isConnected)downloadHome.after(downloadButton);setActionIcon($('themeToggle'),document.documentElement.dataset.theme==='dark'?'sun':'moon','切换主题');}
  if(S.remoteSource){$('demoCard').classList.add('hidden');$('flowData').textContent=S.remoteSource.dataset||'服务器数据';$('flowModel').textContent=S.remoteSource.model||'服务器模型';}
  if(mobile&&selected==='chart'&&chart.offsetParent){const wrap=chart.querySelector('.chart-wrap'),r=chart.getBoundingClientRect(),w=wrap.getBoundingClientRect(),footer=bar.getBoundingClientRect().height/zoom;const size=Math.max(landscape?120:160,Math.min(300,Math.floor(height-footer-12-Math.max(0,r.top/zoom)-(r.height-w.height)/zoom)));const value=size+'px';if(root.style.getPropertyValue('--mobile-chart-space')!==value)root.style.setProperty('--mobile-chart-space',value);}
  if(!capacityFrame){capacityFrame=true;requestAnimationFrame(()=>{capacityFrame=false;if(S.signalView&&S.tab==='studio'&&!inputs.hidden&&S.signalView.pageSize!==signalPageCapacity())renderSignalBrowser();});}
     if(!mobile&&!adapted){const available=(bar.getBoundingClientRect().top-studio.getBoundingClientRect().top)/zoom-4;if(available>0&&Math.abs(parseFloat(studio.style.height||'0')-available)>.5)studio.style.setProperty('height',available+'px','important')}else studio.style.removeProperty('height');
if(bar){const value=Math.ceil(bar.getBoundingClientRect().height/zoom+24)+'px';if(root.style.getPropertyValue('--mobile-transport-space')!==value)root.style.setProperty('--mobile-transport-space',value);}
 }
 addEventListener('resize',fit);window.visualViewport?.addEventListener('resize',fit);document.addEventListener('fluxscope-run-change',fit);new MutationObserver(fit).observe(root,{attributes:true,attributeFilter:['style']});
  let fitFrame=0;const deferFit=()=>{if(!fitFrame)fitFrame=requestAnimationFrame(()=>{fitFrame=0;fit();});};
  const watchedDialogs=new WeakSet(),dialogObserver=new MutationObserver(()=>{deferFit();scheduleDraw();});
  const watchDialogs=()=>{for(const dialog of document.querySelectorAll('dialog'))if(!watchedDialogs.has(dialog)){watchedDialogs.add(dialog);dialogObserver.observe(dialog,{attributes:true,attributeFilter:['open']});}deferFit();};
  new MutationObserver(watchDialogs).observe(document.body,{childList:true});watchDialogs();
  runDetails?.addEventListener('close',()=>{if(!runDetails.open)deferFit();});
  if(typeof ResizeObserver!=='undefined'){const layoutObserver=new ResizeObserver(deferFit);layoutObserver.observe(bar);layoutObserver.observe(inputs);layoutObserver.observe(rail);layoutObserver.observe(document.querySelector('.topbar'));if(adapted)layoutObserver.observe(document.body);}fit();
  return {fit,dialogs:{config,tools,plot:plotSheet},select:key=>{if(buttons.some(([id])=>id===key)){selected=key;fit();scheduleDraw();}}};
}
if(!window.FluxWorkbenchLayout)initMobileWorkAreas();

// Mobile speed selection delegates to the existing playback handler.
(()=>{
 'use strict';
 const range=document.getElementById('speedRange'),label=document.getElementById('speedLabel');
 if(!range||!label)return;
 const caption=range.parentElement.querySelector('span');caption.id='mobileSpeedCaption';
 const select=document.createElement('select');select.id='mobileSpeed';
  select.setAttribute('aria-labelledby','mobileSpeedCaption');select.title='回放速度（2×为最大速度的70%）';
  speedNames.forEach((name,i)=>select.add(new Option(name,String(i))));
 range.parentElement.append(select);
 const sync=()=>{select.value=range.value;select.disabled=range.disabled;};
 select.addEventListener('change',()=>{range.value=select.value;range.dispatchEvent(new Event('input',{bubbles:true}));});
 range.addEventListener('input',sync);range.addEventListener('change',sync);
 new MutationObserver(sync).observe(label,{childList:true,characterData:true,subtree:true});
 new MutationObserver(sync).observe(range,{attributes:true,attributeFilter:['disabled']});
 sync();
})();

// Presentation changes reuse original archive actions and form controls.
function initArchivePresentation(){
 const page=$('historyPage'),heading=page.querySelector('h1'),toolbar=page.querySelector('.history-toolbar');
 const head=document.createElement('div');head.className='archive-heading';heading.before(head);head.append(heading,toolbar);
 const count=document.createElement('span');count.id='historyCount';count.setAttribute('role','status');heading.after(count);
 const modes=document.createElement('div');modes.className='archive-modes';modes.setAttribute('role','group');modes.setAttribute('aria-label','档案显示方式');
 toolbar.prepend(modes);const key='fluxscope.archive.layout.'+(window.FLUX_TASK_PROFILE?.id||'soc')+'.'+(document.body.classList.contains('browser-edition')?'browser':'local');
 let layout='grid';try{layout=localStorage.getItem(key)||layout}catch{}
 const apply=value=>{layout=['grid','list'].includes(value)?value:'grid';$('historyList').dataset.layout=layout;for(const b of modes.children)b.setAttribute('aria-pressed',String(b.dataset.layout===layout));try{localStorage.setItem(key,layout)}catch{}};
 for(const [value,kind,label] of [['grid','grid','卡片'],['list','list','列表']]){const b=document.createElement('button');b.type='button';b.className='secondary';b.dataset.layout=value;setActionIcon(b,kind,label,label);b.onclick=()=>apply(value);modes.append(b);}
 apply(layout);
}
function initParameterSections(options={}){
 const panel=document.querySelector('.config-panel');if(!panel||panel.querySelector('.parameter-sections'))return;
 const nav=document.createElement('div');nav.className='parameter-sections';nav.setAttribute('role','group');nav.setAttribute('aria-label','参数分组');
 const sections={};for(const [id,label] of [['model','模型'],['data','数据'],['settings','设置']]){const section=document.createElement('section');section.className='parameter-section';section.dataset.parameter=id;section.id='parameter-'+id;section.setAttribute('aria-label',label+'参数');sections[id]=section;}
 const entries=[];let current='model';for(const child of [...panel.children]){
  let group=current;
   if(child.id==='openAdvanced'||child.classList.contains('data-view-control')||child.classList.contains('preview-source-group')||child.classList.contains('preview-link-group'))group='settings';
   else if(child.classList.contains('preview-data-group')||child.querySelector('#dataSelect,#datasetGroup,#sohMode')||['chooseLocalData','sdOpen','dataNote','sohSubset','sohExport','sohNotice'].includes(child.id))group='data';
  else if(child.classList.contains('prediction-config'))group='model';
  else if(child.classList.contains('section-label'))group=current=child.textContent.includes('数据输入')?'data':child.textContent.includes('模型配置')?'model':'settings';
  const home=document.createComment('parameter control position');child.before(home);entries.push({child,home,group});
 }
 const media=matchMedia('(max-width:950px)');
 function fitSections(){
  // A task adapter can replace the entire panel. Its controls own the new
  // lifecycle; an old breakpoint callback must never reinsert detached fields.
  if(!entries.some(e=>e.home.parentNode===panel)){media.removeEventListener('change',fitSections);return;}
   if(options.mobile?options.mobile():media.matches){
   panel.prepend(nav);for(const section of Object.values(sections))panel.append(section);
   for(const {child,group} of entries)sections[group].append(child);
  }else{
   // Controls added by another adapter, such as the SD entry, keep their real order.
   for(const [group,section] of Object.entries(sections)){let previous=null;for(const child of [...section.children]){
    let entry=entries.find(e=>e.child===child);if(!entry){const home=document.createComment('additional parameter control position');if(previous)previous.home.after(home);else panel.append(home);entry={child,home,group};entries.push(entry)}previous=entry;
   }}
   for(const {child,home} of entries)home.after(child);
   nav.remove();for(const section of Object.values(sections))section.remove();
  }
 }
 media.addEventListener('change',fitSections);fitSections();
 const choose=id=>{for(const s of Object.values(sections))s.dataset.active=String(s.dataset.parameter===id);for(const b of nav.children)b.setAttribute('aria-pressed',String(b.dataset.parameter===id));};
 for(const [id,label] of [['model','模型'],['data','数据'],['settings','设置']]){const b=document.createElement('button');b.type='button';b.textContent=label;b.dataset.parameter=id;b.setAttribute('aria-controls','parameter-'+id);b.onclick=()=>choose(id);nav.append(b);}
 choose('model');
 panel.addEventListener('click',e=>{if(e.target.closest('#chooseLocalModel,#chooseLocalData,#goImport'))panel.closest('dialog[open]')?.close();});
  return {fit:fitSections};
}

function initSpatialLayout(){
 const body=$('advancedBody'),environment=$('pythonPath').closest('details'),mapping=$('mappingDetails');
 environment.classList.add('environment-section');mapping.classList.add('mapping-section');body.prepend(environment);
 const left=document.createElement('div'),right=document.createElement('div'),picker=document.createElement('div');
 left.className='environment-selection';right.className='environment-execution';picker.className='environment-picker';
 picker.append($('envSelect').parentElement,$('scanEnvs'));left.append(picker,$('environmentInfo'),$('pythonPath').parentElement);
 right.append($('deviceSelect').closest('.two'),$('probeBtn'),$('probeResult'));const columns=document.createElement('div');columns.className='environment-content';columns.append(left,right);environment.append(columns);
 const timing=document.createElement('div');timing.className='mapping-timing';const pair=$('warmup').closest('.two');
 $('timeColumn').parentElement.before(timing);timing.append($('timeColumn').parentElement,$('warmup').parentElement,$('maxPoints').parentElement,$('sampleInterval').parentElement);pair.remove();
 const footer=document.createElement('div');footer.className='mapping-actions';mapping.append(footer);footer.append($('previewBtn'));
 const legend=$('outputSchema').querySelector('legend'),caption=document.createElement('span');caption.textContent=legend.textContent;legend.replaceChildren(caption,$('addOutput'));setActionIcon($('addOutput'),'plus','添加输出','添加输出');
}
