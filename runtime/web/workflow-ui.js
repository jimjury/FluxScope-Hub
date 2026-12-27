/* One workbench: resource checks, portable results, and explicit live sources. */
(()=>{'use strict';
 const get=id=>document.getElementById(id),core=window.FluxWorkflow;
 const newId=()=>[...crypto.getRandomValues(new Uint8Array(16))].map(v=>v.toString(16).padStart(2,'0')).join('');
 const hash=text=>FluxSD.hashBlob(new Blob([text]));
 const save=(name,blob)=>{const a=document.createElement('a'),url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);};
 let enginePromise;
 async function engineIdentity(){return enginePromise??=(async()=>{const kernels=[];for(const name of ['gru-worker.js','sohuda-kernel.js']){let blob;if(window.FluxBrowserWorkflow)blob=await FluxBrowserWorkflow.assetBlob(name);else{const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);try{const response=await fetch(new URL(name,location.href),{signal:controller.signal,cache:'no-store'});if(!response.ok)throw Error('推理模块不可用');blob=await response.blob();}finally{clearTimeout(timer);}}if(blob.size>4*1024**2)throw Error('推理模块大小无效');kernels.push({name,sha256:await FluxSD.hashBlob(blob)});}return {kind:'browser-f32',kernels};})().catch(error=>{enginePromise=null;throw error;});}
 async function prepare(body){
  const report=core.check(body,S.catalog);if(!report.compatible)throw Error(report.issues.map(r=>r.message).join('；'));
  const checked=S.capabilities?.workflow?await api('/api/workflow/check',body):{resources:core.bindings(S.catalog,body)};
  if(checked.compatible===false)throw Error('资源未通过兼容检查');
   if(body.resource_bindings)core.verifyBindings(body.resource_bindings,checked.resources);
   return Object.assign(body,{resource_bindings:checked.resources,submission_id:body.submission_id||newId(),plan_ref:body.plan_ref||(S.planRef?{...S.planRef,modified:S.planIntent!==core.stable(core.request(body))}:null)});
 }
 async function readRecord(){
  if(S.active||S.starting||S.loadingRun)throw Error('请先结束当前运行');if(!S.run)throw Error('请先选择运行记录');
   let info;try{info=await api('/api/run?id='+encodeURIComponent(S.run));}catch(e){if(S.liveRecord?.id!==S.run)throw e;info=S.liveRecord;}if(!Array.isArray(info.points)){info.points=[];let offset=0;for(;;){const page=await api('/api/events?id='+encodeURIComponent(S.run)+'&offset='+offset);info.points.push(...page.points);offset=page.offset;if(!page.more)break;}}
  if(info.request?.model?.task_profile?.id==='soh'&&!info.experiment_context&&info.runtime?.source!=='live')info.experiment_context=await api('/api/experiment-context',{run_id:S.run});
   if(!info.manifest&&info.request?.manifest)info.manifest=info.request.manifest;
  return core.publicRecord(info);
 }
 async function resultPackage(){const record=await readRecord(),record_json=JSON.stringify(record);const packet={format:'fluxscope.result.v2',record_json,sha256:await hash(record_json),exported_at:new Date().toISOString()};if(new Blob([JSON.stringify(packet)]).size>32*1024**2)throw Error('结果包超过32MiB，请使用CSV导出');return packet;}
 function viewer(packet){return FluxOfflineReport(packet);}
 async function importResult(file){
  if(!file||file.size>32*1024**2)throw Error('请选择32MiB以内的结果文件');let text=await file.text();
   if(file.name.toLowerCase().endsWith('.zip')){const bytes=new Uint8Array(await file.arrayBuffer()),view=new DataView(bytes.buffer);let at=0,found=null,count=0;while(at+30<=bytes.length&&view.getUint32(at,true)===0x04034b50){if(++count>64)throw Error('结果包文件项过多');const flags=view.getUint16(at+6,true),method=view.getUint16(at+8,true),size=view.getUint32(at+18,true),nameSize=view.getUint16(at+26,true),extra=view.getUint16(at+28,true),start=at+30+nameSize+extra,end=start+size;if(flags&9||method!==0||end>bytes.length)throw Error('请选择本工具导出的结果ZIP，或解压后选择record.json');const name=new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(at+30,at+30+nameSize));if(name==='record.json'){if(found!==null)throw Error('结果包包含重复档案');found=new TextDecoder('utf-8',{fatal:true}).decode(bytes.subarray(start,end));}at=end;}if(found===null)throw Error('结果包中缺少record.json');text=found;}
  if(file.name.toLowerCase().endsWith('.html')){const found=text.match(/<script id="fluxscope-data" type="application\/octet-stream">([A-Za-z0-9+/=]+)<\/script>/);if(!found)throw Error('不是本工具导出的离线报告');text=new TextDecoder().decode(Uint8Array.from(atob(found[1]),c=>c.charCodeAt(0)));}
  const packet=JSON.parse(text);if(packet.format!=='fluxscope.result.v2'||typeof packet.record_json!=='string'||await hash(packet.record_json)!==packet.sha256)throw Error('结果格式或摘要不符');
  const record=core.validateRecord(JSON.parse(packet.record_json));if(!['completed','stopped','failed','interrupted'].includes(record.status))throw Error('只可导入已结束的结果');
  const imported=await api('/api/workflow/import-result',{record});await loadRun(imported.id);return imported.id;
 }
 function action(parent,id,label,fn){const b=document.createElement('button');b.id=id;b.type='button';b.className='secondary';b.textContent=label;b.onclick=async()=>{b.disabled=true;try{await fn()}catch(e){toast(e.message,true)}finally{b.disabled=false}};parent.append(b);return b;}
 function fileInput(accept,onfile){const input=document.createElement('input');input.type='file';input.accept=accept;input.onchange=async()=>{try{if(input.files[0])await onfile(input.files[0])}catch(e){toast(e.message,true)}};input.click();}
 function beginRecord(model,body){
  resetChartView();clearTimeout(S.timer);S.run='RUN_live_'+newId();S.runModel=model;S.runOutputs=schema(model);S.runTargets={};S.requestWarmup=body.warmup||0;S.points=[];S.offset=0;S.summary=null;S.runtime={source:'live',capture_only:!!body.capture_only,total:null,features:model.features,outputs:S.runOutputs};S.total=0;S.started=Date.now();S.latencyTotal=0;S.min=Infinity;S.max=0;S.peak=null;S.seenTruth=new Set();S.active=true;S.live=true;S.remoteSource=null;S.remoteData=null;if(get('sohMape'))get('sohMape').textContent='—';
  if(get('sohGrid'))get('sohGrid').hidden=true;get('mainChart').parentElement.hidden=false;describeSignals(body.input_kind);buildFeatureCharts(model.features.map(name=>({name,column:body.mapping?.[name]||name})));renderTargets(S.runOutputs);resetReadout();lockControls(true);get('pauseBtn').disabled=true;get('chartEmpty').classList.remove('hidden');get('chartEmpty').querySelector('b').textContent='等待实时数据';get('flowModel').textContent=model.name||model.architecture||'实时采集';get('flowData').textContent='实时数据';get('transportSubtitle').textContent='正在接收实时数据';showTab('studio');setStatus('running');
 }
  let capture=null,starting=false;
 async function stopLive(){if(capture){capture.stopped=true;try{await capture.close?.()}catch{}if(capture.worker)capture.worker.postMessage({type:'live-stop'});else await finishLive({status:'stopped',processed:S.points.length,scored:0,RMSE:null,MAE:null},capture);}}
 async function finishLive(summary,run){
  if(!run||run.finished)return;run.finished=true;run.stopped=true;try{await run.close?.()}catch{}run.worker?.terminate();
   if(run.failure&&summary.status==='stopped')summary.status='interrupted';S.active=false;S.live=false;S.ending=false;S.summary=summary;S.runtime={...S.runtime,status:summary.status,source:'live'};setStatus(summary.status);lockControls(false);renderSummary();get('resultActions').classList.remove('hidden');if(get('endRunDialog')?.open)get('endRunDialog').close('cancel');
  run.manifest.ended_at=new Date().toISOString();run.manifest.point_count=S.points.length;run.manifest.last_sample_key=S.points.at(-1)?.sample_key??null;run.manifest.end_reason=run.failure?'interrupted':'user_stop';
   const record={id:S.run,status:summary.status,request:{...core.request(run.body),model:run.model},runtime:S.runtime,summary,points:S.points,manifest:run.manifest};
   S.liveRecord=record;get('transportSubtitle').textContent='正在保存实时记录';try{await api('/api/workflow/import-result',{record});get('transportSubtitle').textContent='实时记录已保存';toast('实时记录已保存')}catch(e){run.unsaved=record;record.storage_warning=true;get('transportSubtitle').textContent='实时记录未保存，请立即导出';toast('实时记录未保存，请立即导出：'+e.message,true)}
  S.liveRecord=record;capture=null;if(get('liveMessage'))get('liveMessage').textContent=({completed:'已完成',stopped:'已停止',failed:'采集失败',interrupted:'采集中断'}[summary.status]||'已结束')+' · '+S.points.length+' 点';if(get('liveStart'))get('liveStart').disabled=false;if(get('liveStop'))get('liveStop').disabled=true;
 }
 async function startLive(){
  if(S.active||S.queueActive||capture)throw Error('请先结束当前任务');if(S.liveRecord?.storage_warning&&!confirm('上一段尚未保存，请先导出。仍开始新段？'))return;const names=get('liveFields').value.split(',').map(v=>v.trim()),parser=new core.Frames(names),raw=get('liveRawOnly').checked;
   let m=raw?{id:'live-capture',name:'实时采集',features:names,outputs:[{id:'capture',label:'采集记录',unit:'',factor:1}],task_profile:{id:window.FLUX_TASK_PROFILE?.id||'soc'}}:structuredClone(selectedModel());if(!m)throw Error('请先选择模型');
   const body=raw?{capture_only:true,input_kind:'raw',warmup:0,mapping:{},sample_interval:1}:{model_id:m.id,weight_id:selectedWeight()?.id,input_kind:get('inputKind')?.value||'normalized',warmup:Number(get('warmup')?.value)||0,mapping:Object.fromEntries(inputSelectors().map(el=>[el.dataset.feature,el.value||el.dataset.feature])),scaler_path:get('scalerSelect')?.value||'',sample_interval:Number(get('sampleInterval')?.value)||1};if(!raw&&!body.weight_id)throw Error('请先选择权重');
  let model,scaler=null,weightHash=null,scalerHash=null;
  if(!raw){
   if(!get('trustedModel')?.checked&&(m.imported||selectedWeight()?.imported))throw Error('请先确认信任所选模型');
   if(window.FluxBrowserWorkflow){const blob=await FluxBrowserWorkflow.assetBlob(selectedWeight().path);weightHash=await FluxSD.hashBlob(blob);model=JSON.parse((await blob.text()).replace(/^\uFEFF/,''));}else{const loaded=await api('/api/workflow/model',body);model=loaded.model;weightHash=loaded.sha256;}if(selectedWeight().sha256&&selectedWeight().sha256!==weightHash)throw Error('权重内容已变化，请重新登记原资源');if(core.stable(model.features)!==core.stable(m.features)||core.stable(schema(model))!==core.stable(schema(m)))throw Error('权重与所选模型声明不一致');
   if(!['fluxscope.gru.fp32.v1','fluxscope.sohuda.fp32.v1'].includes(model?.format))throw Error('此权重不支持实时浏览器推理，可选择只采集曲线');
   for(const f of m.features)if(!names.includes(body.mapping?.[f]||f))throw Error('采样字段缺少模型输入：'+f);
   if(body.input_kind==='raw'){
    if(!body.scaler_path)throw Error('原始实时输入需要原训练scaler，或选择已处理数值');
    if(window.FluxBrowserWorkflow){const blob=await FluxBrowserWorkflow.assetBlob(body.scaler_path);scaler=JSON.parse((await blob.text()).replace(/^\uFEFF/,''));scalerHash=await FluxSD.hashBlob(blob);}else{const loaded=await api('/api/workflow/scaler',{weight_id:body.weight_id});scaler=loaded.scaler;scalerHash=loaded.sha256;}
   }
  }
  const engine=raw?{kind:'capture-only',parser:'fluxscope.frames.v1'}:await engineIdentity(),source=get('liveSource').value,run={stopped:false,pending:0,body,model:m,parser,source,manifest:{format:'fluxscope.run.v1',resources:raw?[]:core.bindings(S.catalog,body),source:'live',transport:source,engine,fields:names,created_at:new Date().toISOString(),execution:core.request(body)}};
  let read;
  if(source==='web-serial'){
   if(!navigator.serial||!isSecureContext)throw Error('当前页面不支持浏览器串口，请使用电脑本地采集桥或ESP32转发');
   const port=await navigator.serial.requestPort();await port.open({baudRate:Number(get('liveBaud').value)});const reader=port.readable.getReader(),decoder=new TextDecoder('utf-8',{fatal:true});
    let closed=false;run.close=async()=>{if(closed)return;closed=true;await reader.cancel().catch(()=>{});reader.releaseLock();await port.close().catch(()=>{});};read=async()=>{const item=await reader.read();if(item.done)throw Error('串口已断开');return decoder.decode(item.value,{stream:true});};
  }else{
   const base=source==='device'?(S.browserEdition?new URL('/api/live/',location.href).href:'/api/live/device/'):'/api/live/';
   const call=async(path,body)=>{const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);try{const response=await fetch(base+path,body?{signal:controller.signal,method:'POST',headers:{'Content-Type':'application/json','X-Flux-Token':S.token},body:JSON.stringify(body)}:{signal:controller.signal,cache:'no-store'});const value=await response.json();if(!response.ok)throw Error(response.status===404?'此连接方式尚不可用，请更新对应固件或服务':value.error||'采集连接失败');return value;}finally{clearTimeout(timer);}};
   const opened=await call('session',{action:'start',port:get('livePort').value,rx:Number(get('livePin').value),baud:Number(get('liveBaud').value)});let after=opened.first_seq||0;
    let closed=false;run.close=()=>{if(closed)return;closed=true;return call('session',{action:'stop',session_id:opened.session_id});};run.manifest.session_id=opened.session_id;
   let ended='';read=async()=>{if(ended)throw Error(ended);const response=await call('samples?session='+encodeURIComponent(opened.session_id)+'&after='+after);if(response.session_id!==opened.session_id||!Array.isArray(response.lines)||response.lines.length>64||response.next!==after+response.lines.length||response.lines.some((r,i)=>r.seq!==after+i||typeof r.line!=='string'))throw Error('采集响应序号不连续，请开始新段');after=response.next;if(response.error||!response.active)ended=response.error||'采集源已停止';if(ended&&!response.lines.length)throw Error(ended);await new Promise(r=>setTimeout(r,150));return response.lines.map(r=>r.line).join('\n')+(response.lines.length?'\n':'');};
  }
  capture=run;beginRecord(m,body);run.manifest.run_id=S.run;get('liveStart').disabled=true;get('liveStop').disabled=false;
  if(!raw){
   const worker=new Worker(new URL('./gru-worker.js',location.href));run.worker=worker;
   worker.onmessage=e=>{const msg=e.data;if(msg.type==='runtime')S.runtime=msg.runtime;if(msg.type==='points'){run.pending-=msg.points.length;S.points.push(...msg.points);for(const p of msg.points){S.latencyTotal+=p.inference_ms;S.min=Math.min(S.min,p.inference_ms);S.max=Math.max(S.max,p.inference_ms);}if(S.points.length){get('chartEmpty').classList.add('hidden');updateReadout();scheduleDraw();}}if(msg.type==='summary')finishLive(msg.summary,run);if(msg.type==='error'){run.failure=msg.error;toast(msg.error,true);finishLive({status:'failed',processed:S.points.length,scored:0},run);}};
   worker.onerror=e=>{toast(e.message,true);finishLive({status:'failed',processed:S.points.length,scored:0},run)};
   worker.postMessage({type:'live-start',request:{...body,model,scaler}});
  }
  (async()=>{try{while(!run.stopped){const text=await read();if(run.stopped)break;const frames=parser.push(text);if(!frames.length)continue;if(run.worker){run.pending+=frames.length;if(run.pending>128)throw Error('推理速度低于采样速度，请停止后降低采样率');run.worker.postMessage({type:'live-samples',frames});}else{for(const frame of frames){if(S.points.length>=100000)throw Error('已达到本段100000点上限');S.points.push({row:S.points.length,sample_key:frame.seq,time:(Date.now()-S.started)/1000,features:names.map(n=>frame.values[n]),prediction:null,truth:null,error:null,is_scored:false,inference_ms:null});}get('chartEmpty').classList.add('hidden');scheduleDraw();get('progressText').textContent=S.points.length+' / 未知总量';}}}catch(e){if(!run.stopped){run.failure=e.message;toast(e.message,true);if(run.worker){run.worker.postMessage({type:'live-stop'});}else await finishLive({status:'interrupted',processed:S.points.length,scored:0},run);}}})();
 }
 window.FluxWorkflowUI={prepare,newId,resultPackage,importResult,stopLive,engineIdentity};
 function init(){
  if(typeof S==='undefined'||!S.token||!window.FluxExperimentTools||get('workbenchLoading')){setTimeout(init,100);return;}
  const tools=FluxExperimentTools,state=tools.state,planPanel=document.querySelector('[data-tool-panel=plans]');
  const extras=document.createElement('div');extras.className='tool-actions';planPanel.append(extras);
  action(extras,'importPlan','导入方案',()=>fileInput('.json',async file=>{if(file.size>1024*1024)throw Error('方案文件过大');const packet=JSON.parse(await file.text()),plan=core.validatePlan(packet,window.FLUX_TASK_PROFILE?.id||'soc');if(state.plans.length>=30)throw Error('最多保存30个方案');const p={...plan,id:newId()};if(state.plans.some(v=>v.name===p.name))throw Error('方案名称已存在，请先更改原方案名称');const previous=state.plans;state.plans=previous.concat(p);try{tools.persistPlans();}catch(e){state.plans=previous;throw e;}tools.renderPlans();get('savedPlan').value=p.id;tools.renderPlans();}));
  const history=get('historyPage'),bar=document.createElement('div');bar.className='tool-actions';bar.id='workflowHistoryActions';history.prepend(bar);
   action(bar,'importPortableResult','导入结果',()=>fileInput('.json,.html,.zip',importResult));
  action(bar,'exportPortableResult','导出结果包',async()=>{const packet=await resultPackage();save('FluxScope-result.json',new Blob([JSON.stringify(packet)],{type:'application/json'}));});
  action(bar,'sharePortableResult','分享结果',async()=>{const packet=await resultPackage(),blob=viewer(packet),file=new File([blob],'FluxScope-report.html',{type:'text/html'});if(isSecureContext&&navigator.canShare?.({files:[file]})&&navigator.share){try{await navigator.share({files:[file],title:'运行结果'});return}catch(e){if(e.name==='AbortError')return;}}save(file.name,file);});
  action(bar,'exportOfflineReport','离线报告',async()=>save('FluxScope-report.html',viewer(await resultPackage())));
  action(bar,'showRunProvenance','结果来源',async()=>{const r=await readRecord();let d=get('runProvenanceDialog');if(!d){d=document.createElement('dialog');d.id='runProvenanceDialog';d.className='mobile-sheet';d.setAttribute('aria-label','结果来源');const head=document.createElement('div');head.className='modal-head';const title=document.createElement('h2');title.textContent='结果来源';const close=dialogCloseButton('closeRunProvenance');close.onclick=()=>d.close();head.append(title,close);d.append(head,document.createElement('pre'));document.body.append(d);}d.querySelector('pre').textContent=JSON.stringify(r.manifest||{request:r.request,summary:r.summary},null,2);d.showModal();});
  const tab=document.createElement('button');tab.type='button';tab.className='secondary';tab.textContent='实时数据';tab.setAttribute('role','tab');tab.setAttribute('aria-selected','false');tab.setAttribute('aria-controls','workflowLivePanel');tab.id='toolTab-live';tab.dataset.toolTab='live';document.querySelector('#experimentTools .tool-tabs').append(tab);
  const panel=document.createElement('section');panel.id='workflowLivePanel';panel.dataset.toolPanel='live';panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',tab.id);panel.hidden=true;panel.innerHTML='<div class="tool-fields"><label>连接方式<select id="liveSource"><option value="device">ESP32 UART 转发</option><option value="bridge">电脑本地采集桥</option><option value="web-serial">浏览器串口</option></select></label><label>采样字段（逗号分隔）<input id="liveFields" maxlength="512"></label><label>波特率<select id="liveBaud"><option>9600</option><option>19200</option><option>38400</option><option>57600</option><option selected>115200</option><option>230400</option></select></label><label id="livePinField">UART RX 引脚<select id="livePin"><option value="-1">按实际接线选择</option>'+[4,5,6,7,8,9,14,15,16,17,18].map(n=>'<option value="'+n+'">GPIO '+n+'</option>').join('')+'</select></label><label id="livePortField">串口<select id="livePort"></select></label><label><input id="liveRawOnly" type="checkbox">只采集曲线</label></div><div class="tool-actions"><button type="button" id="liveRefresh" class="secondary">刷新串口</button><button type="button" id="liveStart" class="primary">开始采集</button><button type="button" id="liveStop" class="secondary" disabled>停止并保存</button></div><p id="liveMessage" role="status"></p>';
  document.querySelector('#experimentTools .tool-body').append(panel);get('liveFields').value=selectedModel()?.features.join(',')||'';
   tab.onclick=()=>tools.setTab('live');
  for(const button of document.querySelectorAll('#experimentTools [role=tab]'))button.onkeydown=e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const tabs=[...document.querySelectorAll('#experimentTools [role=tab]')],at=tabs.indexOf(button),next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(at+(e.key==='ArrowLeft'?-1:1)+tabs.length)%tabs.length;tabs[next].click();tabs[next].focus();};
   const sourceSelect=get('liveSource');for(const option of [...sourceSelect.options]){if(option.value==='web-serial'&&(!navigator.serial||!isSecureContext)||option.value==='bridge'&&!S.capabilities?.live_bridge||option.value==='device'&&S.browserEdition&&location.protocol==='https:')option.remove();}if(!sourceSelect.options.length){tab.remove();panel.remove();return;}
   const sourceUI=()=>{const v=get('liveSource').value;get('livePinField').hidden=v!=='device';get('livePortField').hidden=v!=='bridge';get('liveRefresh').hidden=v!=='bridge';};get('liveSource').value=S.browserEdition?'device':'bridge';if(!get('liveSource').value)get('liveSource').selectedIndex=0;get('liveSource').onchange=sourceUI;sourceUI();
  get('liveRefresh').onclick=async()=>{try{const result=await api('/api/live/ports');if(!result.available)throw Error('采集桥环境缺少pyserial，请在工具专用环境安装requirements-serial.txt，或选择受支持的浏览器串口');get('livePort').replaceChildren(...result.ports.map(p=>new Option(p.name+' · '+p.id,p.id)));get('liveMessage').textContent=result.ports.length?'请选择对应串口':'未发现串口';}catch(e){get('liveMessage').textContent=e.message}};
   get('liveStart').onclick=async()=>{if(starting)return;starting=true;get('liveStart').disabled=true;try{get('liveFields').value=get('liveFields').value.trim()||selectedModel()?.features.join(',')||'';await startLive();if(capture)get('liveMessage').textContent='正在采集；无真值时不计算误差';}catch(e){get('liveMessage').textContent=e.message;toast(e.message,true);if(capture)await finishLive({status:'failed',processed:S.points.length,scored:0},capture);}finally{starting=false;if(!capture)get('liveStart').disabled=false;}};
  get('liveStop').onclick=()=>stopLive();
  const previousStop=get('stopBtn').onclick;get('stopBtn').onclick=()=>{if(!S.live)return previousStop?.();const d=get('endRunDialog');if(!d.open){d.dataset.run=S.run;d.returnValue='cancel';d.showModal();}};
   const oldControl=control;control=async body=>S.live?(body.stop?stopLive():Promise.reject(Error('实时采样不能暂停硬件，请停止后开始新段'))):oldControl(body);
 }
 init();
})();
