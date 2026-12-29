/* A task profile using the original SOC DOM, state and renderers. */
(()=>{
 if(window.FLUX_TASK_PROFILE?.id!=='soh')return;
 const P={task:null,mode:'single',sid:'1',selected:new Set(['1']),results:new Map(),reference:true,job:null,active:false,paused:false,token:0,catalog:[]};
 let readyResolve;P.ready=new Promise(resolve=>readyResolve=resolve);
 const label=x=>String(x).replace(/\s*·\s*legacy\s*·\s*/gi,' · ');
 const get=id=>document.getElementById(id);
 const scoreTruth=r=>Object.hasOwn(r,'score_true')?r.score_true:r.true;
 const ms=rows=>{const a=rows.filter(r=>Number.isFinite(scoreTruth(r))&&Number.isFinite(r.pred)).map(r=>({...r,true:scoreTruth(r)}));if(!a.length)return null;return {RMSE:Math.sqrt(a.reduce((s,r)=>s+(r.pred-r.true)**2,0)/a.length)*100,MAE:a.reduce((s,r)=>s+Math.abs(r.pred-r.true),0)/a.length*100,MAPE:a.reduce((s,r)=>s+Math.abs(r.pred-r.true)/Math.max(Math.abs(r.true),1e-8),0)/a.length*100,scored:a.length}};
 const data=s=>{const pred=P.results.get(s.id)||(P.reference?P.testSegments?.get(s.id):null),byCycle=new Map((pred?.rows||[]).map(r=>[r.x,r]));return {...s,rows:s.rows.map(r=>{const v=byCycle.get(r.x);return {...r,pred:v?.pred??null,score_true:v?v.true:null}})}},volts=s=>{const r=s?.rows[0],a=P.task.features.indexOf('v_low'),b=P.task.features.indexOf('v_high');return r&&a>=0&&b>=0?r.features[a].toFixed(3)+'–'+r.features[b].toFixed(3)+' V':''};
 const points=s=>(s?.rows||[]).map((r,i)=>({row:i,original_cycle:r.x,time:i,prediction:Number.isFinite(r.pred)?r.pred*100:null,truth:Number.isFinite(scoreTruth(r))?scoreTruth(r)*100:(Number.isFinite(r.pred)?null:Number.isFinite(r.true)?r.true*100:null),error:Number.isFinite(scoreTruth(r))&&Number.isFinite(r.pred)?(r.pred-scoreTruth(r))*100:null,features:r.features,is_scored:Number.isFinite(scoreTruth(r))&&Number.isFinite(r.pred),inference_ms:null}));
 const selected=()=>P.task?.segments.filter(s=>P.selected.has(s.id))||[];
 function syncSourceControls(){const busy=!!(P.active||P.loading||S.loadingRun||S.queueActive||S.live),picker=get('remoteRunSelect');if(picker)picker.disabled=busy;if(get('remoteDelete'))get('remoteDelete').disabled=busy||!!S.deletingRemote||!picker?.value;if(get('remoteLocal'))get('remoteLocal').disabled=busy||!P.remoteContext;if(get('inputKind'))get('inputKind').disabled=busy||!P.task;get('dataSelect').disabled=busy||!P.task;get('weightSelect').disabled=busy||!P.catalog.length;}
 function lock(){if(!get('sohMode'))return;for(const e of document.querySelectorAll('.config-panel select,.config-panel input,.config-panel button'))e.disabled=!!(P.active||P.loading||S.live);get('taskProfile').disabled=!!(P.active||S.live);if(S.live){get('startBtn').disabled=true;get('pauseBtn').disabled=true;get('stopBtn').disabled=false;return;}for(const id of ['collectionSelect','weightSelect','dataSelect','sohMode'])get(id).disabled=P.active;get('startBtn').disabled=P.active||P.loading||!P.workspaceReady||S.queueActive||!P.task||!P.selected.size||P.canRun===false;get('pauseBtn').disabled=!P.active;get('stopBtn').disabled=!P.active;get('pauseBtn').textContent=P.paused?'▶ 继续':'Ⅱ 暂停';get('startBtn').textContent='本地推理';get('taskProfile').disabled=P.active;get('sohExport').disabled=!P.task||P.active;for(const id of ['demoRaw','demoRun'])get(id).disabled=!P.task||P.active;get('sohSubset').querySelectorAll('input').forEach(e=>e.disabled=P.active);get('sohGrid')?.querySelectorAll('button').forEach(e=>e.disabled=P.active);syncSourceControls()}
 function summary(){
  if(S.live||S.runtime?.source==='live')return;
  const all=selected().map(data).filter(Boolean),m=all.map(s=>ms(s.rows)).filter(Boolean),mean=k=>m.length?m.reduce((s,x)=>s+x[k],0)/m.length:null;
  get('rmseValue').textContent=displayNum(mean('RMSE'),3);get('maeValue').textContent=displayNum(mean('MAE'),3);get('sohMape').textContent=displayNum(mean('MAPE'),3);
  get('rmseValue').nextElementSibling.textContent='%';get('maeValue').nextElementSibling.textContent='%';
  get('chartHeading').textContent=P.mode==='multi'?'分段预测（'+all.length+'/'+P.selected.size+'）':'预测轨迹';
 }
 const oldReadout=renderFocusReadout;renderFocusReadout=function(p){oldReadout(p);if(P.task&&get('sohMape')&&!S.live&&S.runtime?.source!=='live'){if(P.reference&&Number.isFinite(p?.prediction))get('lcdState').textContent='历史参考';summary()}};
 function show(stats=null){
  if(S.live)return;if(S.runtime?.source==='live'){S.runtime={};S.run=null;P.job=null;P.reference=true;P.received=[];P.results.clear();}
  if(P.mode==='multi'&&P.selected.size&&!P.selected.has(P.sid)){P.sid=[...P.selected][0];get('dataSelect').value=P.sid}
  const contextKey=JSON.stringify([P.task.id,P.mode,P.sid,[...P.selected]]),changed=P.viewKey!==contextKey;P.viewKey=contextKey;
   const single=P.mode==='single',seg=P.task.segments.find(s=>s.id===P.sid),actual=P.selected.has(P.sid)?data(seg):null;S.points=points(actual);S.total=S.points.length;if(changed){S.cursorRow=null;S.cursorPinned=false;}S.requestWarmup=0;S.runTargets={SOH:{column:'SOH'}};S.seenTruth=new Set(['SOH']);S.runOutputs=P.model.outputs;S.runModel=P.model;
  const m=actual?ms(actual.rows):null;S.summary={status:'completed',...m};renderTargets(S.runOutputs);S.displayModes.set('SOH',S.displayModes.get('SOH')||'raw');renderDisplayOptions(S.runOutputs[0],true);if(changed){buildFeatureCharts(P.task.features);resetChartView();}
  get('chartEmpty').classList.toggle('hidden',!!S.points.length);get('mainChart').parentElement.hidden=!single;get('sohGrid').hidden=single;
  get('dataSelect').title=seg.label+' · '+volts(seg);get('flowData').textContent=seg.label+' · '+seg.rows.length+'点';get('flowModel').textContent='CNN · SOHUDA';
  renderFocusReadout(S.points.findLast(p=>Number.isFinite(p.prediction))||S.points.at(-1));renderPointLatency(null);get('meanLatency').textContent=stats?displayNum(stats.mean,3):'—';get('memoryValue').textContent=stats?displayNum(stats.memory,2):'—';get('peakMemory').textContent=stats?displayNum(stats.peak,2):'—';get('totalCompute').textContent=stats?displayNum(stats.total/1000,3)+' s':'—';get('wallTime').textContent=stats?displayNum(stats.wall,2)+' s':'—';
  for(const id of ['minMaxTime','p95Time'])get(id).textContent='—';
  get('transportTitle').textContent=P.reference?'准备开始':P.active?'推理中':P.results.size?'推理完成':'准备开始';get('connection').innerHTML='<i></i> '+(S.browserEdition?'浏览器推理':'本地 CPU');if(P.reference&&S.points.some(p=>Number.isFinite(p.prediction)))get('lcdState').textContent='历史参考';get('progressText').textContent=selected().filter(s=>(P.results.get(s.id)?.rows.length||0)>=P.packet.data.filter(r=>r.segment===s.id).length).length+' / '+P.selected.size+' 段';const wanted=P.packet.data.filter(r=>P.selected.has(r.segment)).length,received=selected().reduce((n,g)=>n+(P.results.get(g.id)?.rows.length||0),0);get('progressBar').value=wanted?Math.min(100,100*received/wanted):0;get('progressPercent').textContent=Math.round(get('progressBar').value)+'%';
  if(!single&&changed){get('sohGrid').innerHTML=selected().map((s,i)=>'<article><header><h3>'+esc(s.label)+' · '+volts(s)+'</h3><button class="secondary" data-segment="'+s.id+'">单段推理</button></header><p id="sohMetric'+i+'"></p><canvas id="sohChart'+i+'"></canvas></article>').join('');get('sohGrid').querySelectorAll('[data-segment]').forEach(e=>{e.disabled=P.active;e.onclick=()=>{get('sohMode').value='single';P.mode='single';P.sid=e.dataset.segment;get('dataSelect').value=P.sid;P.selected=new Set([P.sid]);subset();show(P.stats)}})}
   get('resultActions').classList.toggle('hidden',!S.run||P.reference||!P.received?.length);if(S.run)get('savedRun').textContent='runs/'+S.run;
   summary();scheduleDraw();requestAnimationFrame(drawGroups);lock();
 }
 function drawGroups(){if(S.live||S.runtime?.source==='live'||P.mode!=='multi')return;selected().forEach((s,i)=>{const v=data(s),m=v?ms(v.rows):null;drawCanvas(get('sohChart'+i),points(v),[{value:p=>curveVisibility.prediction?p.prediction:null,color:'#16816b'},{value:p=>curveVisibility.truth?p.truth:null,color:'#ac702c',dash:true}],false,'',false,dataAxis(),{key:'soh-'+s.id,noWarmup:true,noXCaption:true});get('sohMetric'+i).textContent=['RMSE','MAE','MAPE'].map(k=>k+' '+displayNum(m?.[k],3)+' %').join(' · ')})}
 async function choose(id,datasetId=null){
  if(P.active||S.live)return;const token=++P.token,previous={task:P.task,weight:P.weight,canRun:P.canRun};P.loading=true;lock();
  try{
   const weight=P.catalog.find(w=>w.id===id),model=S.catalog.models.find(m=>m.id===weight?.model_id);
   const dataset=datasetId?S.catalog.datasets.find(d=>d.id===datasetId):(S.catalog.datasets.find(d=>d.id===weight?.dataset_id)||S.catalog.datasets.find(d=>d.experiment_id&&d.experiment_id===weight?.experiment_id));
   if(!weight||!model||!dataset)throw Error('缺少对应的模型或实验数据，请先加载匹配的资源');
   const packet=await api('/api/experiment-context',{dataset_id:dataset.id});FluxExperiment.validate(packet);if(token!==P.token)return;
   bindContext(packet,weight,model,dataset);if(P.workspaceReady&&!S.restoring&&!S.loadingRun)saveWorkspace();
  }catch(e){if(token!==P.token)return;if(previous.task&&P.catalog.some(w=>w.id===previous.weight?.id)){P.canRun=previous.canRun;get('collectionSelect').value='all';get('weightSelect').innerHTML=P.catalog.map(w=>'<option value="'+esc(w.id)+'">'+esc(label(w.name))+'</option>').join('');get('weightSelect').value=previous.weight.id;toast(e.message+'；当前资源选择已保留。',true)}else{P.canRun=false;toast(e.message,true)}}finally{if(token===P.token){P.loading=false;lock()}}
 }
 function bindContext(packet,weight,model,dataset){
   FluxExperiment.validate(packet);P.canRun=S.catalog.weights.some(w=>w.id===weight.id)&&S.catalog.datasets.some(d=>d.id===dataset.id);P.received=[];S.run=null;P.viewKey=null;
   const segments=packet.display_groups.map(g=>({id:g.id,label:g.label||'片段 '+g.id,rows:g.rows.map(r=>({x:r.key,features:r.features,true:r.truth,pred:null}))}));
   const tests=new Map(segments.map(g=>[g.id,{id:g.id,rows:[]} ]));
   for(const r of packet.reference||[]){const original=packet.data.find(row=>row.segment===r.group&&row.Cycle===r.sample_key);if(original)tests.get(r.group)?.rows.push({x:r.sample_key,features:packet.features.map(f=>original[f]),pred:r.prediction,true:r.truth})}
   S.runtime={};P.remoteContext=false;P.packet=packet;P.weight=weight;P.model=model;P.dataset=dataset;P.task={id:packet.experiment_id||weight.id,label:packet.name||weight.name,features:packet.features,segments};P.testSegments=tests;P.sid=segments[0].id;P.reference=true;P.results.clear();P.stats=null;
   // A saved result carries names without making private weights executable.
   // Reuse the existing selector for that context, keeping the real catalog and
   // P.canRun unchanged. Remove only stale context / empty placeholder options.
   const weightSelect=get('weightSelect'),weightId=String(weight.id??'');
   for(const option of [...weightSelect.options])if(option.dataset.runContext||!option.value)option.remove();
   const weightName=label(weight.name||P.task.label||'已保存权重');
   if(![...weightSelect.options].some(option=>option.value===weightId)){const option=new Option(weightName,weightId);option.dataset.runContext='true';weightSelect.add(option)}
   weightSelect.value=weightId;weightSelect.title=weightName;
   P.selected=new Set(P.mode==='single'?[P.sid]:segments.map(s=>s.id));get('modelSelect').innerHTML='<option value="'+esc(model.id)+'">'+esc(model.name||model.architecture)+'</option>';
   get('dataSelect').innerHTML=segments.map(s=>'<option value="'+esc(s.id)+'">'+esc(s.label)+' · '+volts(s)+'</option>').join('');subset();show();
 }
 function subset(){get('sohSubset').innerHTML=P.task?P.task.segments.map(s=>'<label title="'+esc(s.label)+' · '+volts(s)+'"><input aria-label="选择'+esc(s.label)+'" type="checkbox" value="'+s.id+'" '+(P.selected.has(s.id)?'checked':'')+'><span>'+esc(s.id)+'</span></label>').join(''):'<p>加载实验资源后可选择推理片段。</p>';get('sohSubset').hidden=P.mode==='single';get('sohSubset').querySelectorAll('input').forEach(e=>e.onchange=()=>{e.checked?P.selected.add(e.value):P.selected.delete(e.value);show(P.stats)})}
 function filter(){
  const direction=get('collectionSelect').value,items=P.catalog.filter(w=>direction==='all'||w.collection===direction);
   P.collection=direction;
  get('weightSelect').innerHTML=items.map(w=>'<option value="'+esc(w.id)+'">'+esc(label(w.name))+'</option>').join('');
   if(items.length)return choose(items[0].id);else{P.task=null;P.canRun=false;get('startBtn').disabled=true;get('weightSelect').innerHTML='<option value="">尚未加载 SOH 权重</option>';get('dataSelect').innerHTML='<option value="">先加载匹配的实验资源</option>';subset();lock()}
 }
 function requestSpec(){if(P.canRun===false||!P.task||!P.selected.size)throw Error('请先加载对应资源并选择片段');return {python:python(),model_id:P.model.id,weight_id:P.weight.id,dataset_id:P.dataset.id,mapping:{},targets:{SOH:{column:'SOH',factor:100}},input_kind:'normalized',scaler_path:'',time_column:'',sample_interval:1,warmup:0,max_points:P.packet.data.length,threads:1,device:'cpu',speed:speed(),format:P.dataset.format||{},trusted_model:true,group_selection:[...P.selected]};}
 async function readEvents(id,offset){
  for(let attempt=0;;attempt++){try{return await api('/api/events?id='+encodeURIComponent(id)+'&offset='+offset)}catch(e){if(e.status&&e.status<500||attempt>=4)throw e;get('transportTitle').textContent='连接中断，正在重连';await new Promise(r=>setTimeout(r,Math.min(4000,500*2**attempt)))}}
 }
 async function pollJob(run,token,started,offset=0){
   for(;;){
    await new Promise(r=>setTimeout(r,100));if(token!==P.token)return;
    const reply=await readEvents(run.id,offset);if(token!==P.token)return;offset=reply.offset;P.offset=offset;
    for(const point of reply.points||[]){
     let group=P.results.get(point.group);if(!group){const spec=P.task.segments.find(s=>s.id===point.group);if(!spec)throw Error('结果片段键不匹配');group={id:point.group,label:spec.label,rows:[]};P.results.set(point.group,group)}
     const original=P.packet.data.find(row=>row.segment===point.group&&row.Cycle===point.sample_key);if(!original||original.display_index!==point.display_row)throw Error('结果样本位置不匹配');
     group.rows.push({x:point.sample_key,features:point.features,pred:point.prediction/100,true:point.truth==null?null:point.truth/100});P.received.push(point);
    }
    const s=reply.summary,total=P.received.reduce((a,r)=>a+(r.inference_ms||0),0),latest=P.received.at(-1);
    P.stats={mean:s?.inference_mean_ms??(P.received.length?total/P.received.length:null),total:s?s.inference_total_seconds*1000:total,memory:s?.memory_final_MiB??latest?.memory_MiB??null,peak:s?.memory_peak_MiB??latest?.memory_peak_MiB??null,wall:(Date.now()-started)/1000};
    const terminal=!reply.more&&['completed','stopped','failed','interrupted'].includes(reply.status);if(terminal){P.active=false;P.paused=false;S.active=false;S.paused=false;document.body.classList.remove('running')}
    show(P.stats);get('transportTitle').textContent=P.paused?'已暂停':terminal?(reply.status==='completed'?'推理完成':reply.status==='stopped'?'已结束':'运行失败'):'推理中';
    get('pointLatency').firstChild.textContent=displayNum(latest?.inference_ms,3)+' ';
    for(const [id,key] of [['minMaxTime',null],['p95Time','inference_p95_ms']])if(s)get(id).textContent=key?displayNum(s[key],3)+' ms':displayNum(s.inference_min_ms,3)+' / '+displayNum(s.inference_max_ms,3)+' ms';
    P.progressClock??=new FluxWorkflow.ProgressClock();const remaining=P.progressClock.observe(P.job,P.received.length,reply.runtime?.total,reply.more?'catch-up':reply.status);if(remaining)get('progressText').textContent+=' · 约剩 '+remaining.min+'–'+remaining.max+'秒';
    if(terminal){if(reply.failure){toast(reply.failure.error,true);dispatchEvent(new CustomEvent('fluxscope-failure',{detail:{kind:'inference',message:reply.failure.error}}));}if(reply.storage_warning)toast(reply.storage_warning,true);break}
   }
 }
 async function start(){
  if(P.active||S.queueActive||!P.task||!P.selected.size)return;if(P.mode==='single')P.selected=new Set([P.sid]);
  S.runtime={};const token=++P.token,started=Date.now();P.active=true;P.paused=false;P.reference=false;P.results.clear();P.stats=null;P.received=[];S.active=true;show();document.body.classList.add('running');get('transportTitle').textContent='计算中';
  try{
   const request=requestSpec();
   const run=await api('/api/start',request);P.job=run.id;S.run=run.id;
   if(token!==P.token){await api('/api/control',{id:run.id,stop:true});return}
   await pollJob(run,token,started);
  }catch(e){if(token!==P.token)return;P.active=false;S.active=false;document.body.classList.remove('running');lock();const lost=e.submission_unknown||e instanceof TypeError||e.status>=500;get('transportTitle').textContent=lost?'连接中断':'运行失败';dispatchEvent(new CustomEvent('fluxscope-failure',{detail:{kind:lost?'connection':'inference',message:e.message}}));toast(e.message,true)}
 }
 function refreshCatalog(){
  P.catalog=S.catalog.weights.filter(w=>S.catalog.models.find(m=>m.id===w.model_id)?.task_profile?.id==='soh');
   const old=get('collectionSelect').value,groups=[...new Set(P.catalog.map(w=>w.collection||'用户导入'))];if(get('sdOpen')&&!groups.includes('SD 卡'))groups.push('SD 卡');get('collectionSelect').innerHTML='<option value="all">全部实验分组</option>'+groups.map(d=>'<option value="'+esc(d)+'">'+esc(d)+'</option>').join('');
  if([...get('collectionSelect').options].some(o=>o.value===old))get('collectionSelect').value=old;
 }
 async function loadRun(id,initial=false){
  if(!initial&&!P.workspaceReady)await P.ready;const token=++P.token;
  if(P.active&&P.job!==id)throw Error('请先结束当前推理');const info=await api('/api/run?id='+encodeURIComponent(id)),req=info.request;if(token!==P.token)return;
  if(req.model?.task_profile?.id!=='soh')throw Error('请切换到对应的任务工作区查看此记录');
  if(info.runtime?.source==='live'){get('sohGrid').hidden=true;get('mainChart').parentElement.hidden=false;return loadRunInner(id);}
  const context=info.experiment_context||await api('/api/experiment-context',{run_id:id});
   if(token!==P.token)return;const w=P.catalog.find(w=>w.id===req.weight_id)||{id:req.weight_id,name:info.remote_source?.weight||context.name||'已保存权重'},d=S.catalog.datasets.find(d=>d.id===req.dataset_id)||{id:req.dataset_id};bindContext(context,w,req.model,d);P.remoteContext=!!info.remote_source;
   P.selected=new Set(req.group_selection||[]);FluxExperiment.select(P.packet,[...P.selected]);P.mode=P.selected.size===1?'single':'multi';P.sid=[...P.selected][0];get('sohMode').value=P.mode;get('dataSelect').value=P.sid;P.results.clear();P.received=[];P.reference=false;S.run=id;P.job=id;subset();show();
  let offset=0;for(;;){const page=await api('/api/events?id='+encodeURIComponent(id)+'&offset='+offset);if(token!==P.token)return;offset=page.offset;
   for(const p of page.points||[]){const original=P.packet.data.find(r=>r.segment===p.group&&r.Cycle===p.sample_key);if(!original||original.display_index!==p.display_row||!P.selected.has(p.group))throw Error('历史结果与原实验样本不匹配');let group=P.results.get(p.group);if(!group){group={id:p.group,rows:[]};P.results.set(p.group,group)}group.rows.push({x:p.sample_key,pred:p.prediction/100,true:p.truth==null?null:p.truth/100,features:p.features});P.received.push(p)}
   if(!page.more)break;
  }
  const q=info.summary;P.stats=q?{mean:q.inference_mean_ms,total:q.inference_total_seconds*1000,memory:q.memory_final_MiB,peak:q.memory_peak_MiB,wall:q.replay_wall_seconds}:null;subset();show(P.stats);showTab('studio');get('transportTitle').textContent=info.status==='completed'?'推理完成':info.status==='stopped'?'已结束':'运行中断';
  if(['queued','loading','running','paused','finalizing'].includes(info.status)){P.active=true;S.active=true;P.paused=!!info.control?.paused;document.body.classList.add('running');lock();const token=++P.token;pollJob({id},token,Date.now(),offset).catch(e=>{P.active=false;S.active=false;document.body.classList.remove('running');lock();get('transportTitle').textContent='连接中断';toast(e.message,true)})}
 }
 async function init(){
  if(document.body.classList.contains('soh-profile'))return;
  if(typeof S==='undefined'||!S.token||(window.FluxWorkbenchLayout?!window.FluxWorkbenchReady:document.documentElement.classList.contains('workbench-loading'))){setTimeout(init,80);return}document.body.classList.add('soh-profile');
  P.catalog=S.catalog.weights.filter(w=>S.catalog.models.find(m=>m.id===w.model_id)?.task_profile?.id==='soh');get('warmupCurve')?.remove();get('pointCounter')?.parentElement.remove();get('chartTime')?.remove();
  const originalSetView=setDataView;setDataView=function(kind,options){if(!document.body.classList.contains('soh-profile'))return originalSetView(kind,options);S.view='normalized';if(get('inputKind'))get('inputKind').value='normalized';if(kind==='raw'){if(P.task||S.runtime?.source==='live')get('demoRaw').click();else toast('请先加载实验数据。',true)}};
  const originalShowTab=showTab;showTab=function(which,...args){if(which==='raw'&&P.task){get('demoRaw').onclick();return}return originalShowTab(which,...args)};
  // Keep the shared task-scoped workspace persistence and explicit recovery.
  const config=document.querySelector('.config-panel'),shared=[...config.querySelectorAll('#chooseLocalData,#chooseLocalModel,#sdOpen,#remoteRunPicker,#remoteRunSource,.data-view-control,a.secondary')];config.replaceChildren();
  config.innerHTML='<label>实验 / 权重分组<select id="collectionSelect"></select></label><label>模型<select id="modelSelect"><option value="registered-soh">CNN · SOHUDA / MK-MMD</option></select></label><label>迁移任务<select id="weightSelect"></select></label><label>推理范围<select id="sohMode"><option value="single">单段推理</option><option value="multi">多段推理</option></select></label><label>片段 / 电压区间<select id="dataSelect"></select></label><div id="sohSubset" class="task-choices" hidden></div><button class="secondary full" id="sohExport">导出结果</button><p id="sohNotice" role="status" hidden></p>';
  config.append(...shared);get('chooseLocalData')&&(get('chooseLocalData').textContent='加载实验数据');get('chooseLocalModel')&&(get('chooseLocalModel').textContent='加载模型权重');get('speedRange').value='6';get('speedLabel').textContent='最大';refreshCatalog();

  const m=document.querySelector('.metric-grid .metric-card').cloneNode(true);m.querySelector('span').textContent='MAPE';m.querySelector('strong').id='sohMape';m.querySelector('small').className='';m.querySelector('small').textContent='%';m.querySelector('p')?.remove();document.querySelector('.metric-grid').insertBefore(m,get('meanLatency').closest('.metric-card'));get('rmseValue').closest('.metric-card').querySelector('span').textContent='RMSE';get('maeValue').closest('.metric-card').querySelector('span').textContent='MAE';
  const grid=document.createElement('div');grid.id='sohGrid';grid.className='task-grid';grid.hidden=true;document.querySelector('.chart-card').append(grid);
  get('collectionSelect').onchange=()=>{if(get('collectionSelect').value==='SD 卡'&&!P.catalog.some(w=>w.collection==='SD 卡')&&get('sdOpen')){get('collectionSelect').value=P.collection||'all';get('sdOpen').click();return;}return filter()};get('weightSelect').onchange=()=>choose(get('weightSelect').value);get('dataSelect').onchange=()=>{if(!P.task)return;P.sid=get('dataSelect').value;if(P.mode==='single')P.selected=new Set([P.sid]);show(P.stats)};
  get('sohMode').onchange=()=>{P.mode=get('sohMode').value;if(!P.task){subset();return;}P.selected=new Set(P.mode==='single'?[P.sid]:P.task.segments.map(s=>s.id));subset();show(P.stats)};
  get('startBtn').onclick=start;get('pauseBtn').onclick=async()=>{if(!P.active||!P.job)return;try{await api('/api/control',{id:P.job,paused:!P.paused});P.paused=!P.paused;get('transportTitle').textContent=P.paused?'已暂停':'推理中';lock()}catch(e){toast(e.message,true)}};get('stopBtn').onclick=()=>{if(P.active&&!get('endRunDialog').open){get('endRunDialog').returnValue='cancel';delete get('endRunDialog').dataset.run;get('endRunDialog').showModal()}};get('endRunDialog').addEventListener('close',async()=>{if(get('endRunDialog').returnValue==='end'&&P.active&&P.job){try{await api('/api/control',{id:P.job,stop:true});get('transportTitle').textContent='正在结束'}catch(e){toast(e.message,true)}}});
  get('sohExport').onclick=()=>{if(S.runtime?.source==='live'){get('exportPortableResult').click();return;}if(!P.task)return;const blob=new Blob([JSON.stringify({schema_version:1,origin:P.reference?'historical_reference':'model_inference',run_id:P.reference?null:S.run,label:label(P.task.label),features:P.task.features,model:'CNN · SOHUDA',segments:selected().map(data).filter(Boolean),scope:'full_display_original_test_predictions',metric_definition:'RMSE/MAE = absolute SOH error x100, display %; MAPE = relative percentage error; original predicted samples only',performance:P.stats},null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='SOH-results.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
  get('demoRun').onclick=()=>{if(P.active)return;P.reference=true;P.results.clear();P.stats=null;show()};
  get('demoRaw').onclick=()=>{if(!P.task&&S.runtime?.source!=='live')return;const names=S.runtime?.source==='live'?S.runModel.features:P.task.features;get('statsContent').innerHTML=names.map((f,i)=>'<h3>'+esc(f)+'</h3><canvas id="sohRaw'+i+'" style="width:100%;height:160px"></canvas>').join('');get('statsDialog').showModal();names.forEach((f,i)=>drawCanvas(get('sohRaw'+i),S.points,[{value:p=>p.features[i],color:'#16816b'}],false,f,false,dataAxis(),{noWarmup:true}))};
  for(const id of ['mainPredLegend','mainTruthLegend'])get(id).addEventListener('click',()=>requestAnimationFrame(drawGroups));get('targetDisplay').addEventListener('change',()=>requestAnimationFrame(summary));addEventListener('resize',()=>requestAnimationFrame(drawGroups));
  window.sohProfile={state:P,show,points,metrics:ms,drawGroups};
   S.taskController={lock,capture:requestSpec,restore:async request=>{if(P.active||S.queueActive)throw Error('请先结束当前推理');await choose(request.weight_id,request.dataset_id);if(P.weight?.id!==request.weight_id||P.dataset?.id!==request.dataset_id)throw Error('原资源不可用');FluxExperiment.select(P.packet,request.group_selection);P.selected=new Set(request.group_selection);P.sid=request.group_selection[0];P.mode=P.selected.size===1?'single':'multi';get('sohMode').value=P.mode;get('dataSelect').value=P.sid;subset();show(P.stats)},dataset:()=>P.dataset,selection:(origin,value)=>{if(P.active)return;if(origin==='weight'||origin==='resource')return choose(origin==='resource'?value.weight:value);refreshCatalog();return filter()},datasetSelection:id=>{const d=S.catalog.datasets.find(d=>d.id===id);if(d){const w=P.catalog.find(w=>w.dataset_id===id)||P.catalog.find(w=>w.experiment_id===d.experiment_id);if(w)return choose(w.id)}},imported:async(ok,kind)=>{refreshCatalog();const id=kind==='model'?ok[0]?.result?.weight?.id:P.catalog.find(w=>w.experiment_id===ok[0]?.d?.experiment_id)?.id;if(id){get('collectionSelect').value='all';get('weightSelect').innerHTML=P.catalog.map(w=>'<option value="'+esc(w.id)+'">'+esc(label(w.name))+'</option>').join('');get('weightSelect').value=id;await choose(id)}else{filter();toast('资源已保存，请加载对应的实验数据和权重。')}},loadRun};
   S.taskController.clearLocalView=()=>{P.remoteContext=false;P.job=null;P.reference=true;P.results.clear();P.received=[];P.stats=null;if(P.task&&P.canRun)show();else return filter();};
   await filter();const pending=new URLSearchParams(location.search).get('run');if(pending)await loadRun(pending,true);else{try{await restoreWorkspace(readWorkspace());}catch(e){toast('上次配置未恢复：'+e.message,true);}}P.workspaceReady=true;readyResolve();lock();
   const originalCanvas=drawCanvas;drawCanvas=function(canvas,pts,series,...args){if(canvas?.id==='mainChart'||canvas?.id.startsWith('sohChart'))series=series.map((s,i)=>({...s,connectMissing:i===0}));return originalCanvas(canvas,pts,series,...args)};const nativeDraw=draw;draw=function(){nativeDraw();if(S.live||S.runtime?.source==='live')return;get('connection').innerHTML='<i></i> '+(S.browserEdition?'浏览器推理':'本地 CPU');summary();drawGroups()};document.dispatchEvent(new Event('fluxscope-task-ready'));
 }
 document.addEventListener('fluxscope-sd-ready',()=>{if(get('sohMode'))refreshCatalog();});
 document.addEventListener('fluxscope-workbench-ready',()=>init().catch(e=>{readyResolve();console.error(e);}));init().catch(e=>{readyResolve();console.error(e);});
})();
