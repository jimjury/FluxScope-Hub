/* SD UI integrates with existing resource selectors and result display. */
(()=>{
'use strict';
const start=()=>{
 if(!window.FluxSDBridge||!window.FluxSD||!location.pathname.startsWith('/fluxscope/'))return;
 const FC=window.FluxCatalog,task=window.FLUX_TASK_PROFILE?.id||'soc';
 const hasFilter=name=>FC.profiles[task]?.resourceFilters.includes(name)===true;
 const transport=FluxSD.createTransport(window.fetch.bind(window)); // absolute URL bypasses bridge's /api mock
 const dialog=document.createElement('dialog');dialog.id='sdDialog';dialog.setAttribute('aria-labelledby','sdTitle');
 dialog.innerHTML='<div class="sd-heading"><h2 id="sdTitle">SD 卡资源</h2><button type="button" class="dialog-close" id="sdClose" aria-label="关闭" title="关闭"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div>'+
  '<div id="sdResourceFields"><div class="sd-filters">'+
  '<label for="sdCollection">实验组<select id="sdCollection"></select></label><label for="sdModelType">模型 / 输入组合<select id="sdModelType"></select></label>'+
  '<label for="sdDatasetGroup">数据集<select id="sdDatasetGroup"></select></label>'+
  (hasFilter('temperature')?'<label for="sdTemp">数据温度<select id="sdTemp"></select></label>':'')+
  (hasFilter('condition')?'<label for="sdCondition">数据工况<select id="sdCondition"></select></label>':'')+
  (hasFilter('kind')?'<label for="sdKind">数据类型<select id="sdKind"><option value="normalized">处理数据</option><option value="raw">原始曲线</option></select></label>':'')+'</div>'+
  '<label for="sdData">测试序列<select id="sdData"></select></label><label for="sdModel">模型权重<select id="sdModel"></select></label>'+
  '<label class="sd-pair-mode" for="sdIndependent"><input type="checkbox" id="sdIndependent">独立选择数据和权重</label><p id="sdPairStatus" role="status" aria-live="polite"></p>'+
  '<details id="sdResourceDetails" hidden><summary>所选资源详情</summary><p id="sdSelectedDataName"></p><p id="sdSelectedModelName"></p></details></div>'+
  '<progress id="sdProgress" hidden max="100"></progress><p id="sdStatus" role="status" aria-live="polite"></p>'+
  '<div class="sd-actions"><button type="button" class="symbol-button symbol-refresh" id="sdRefresh" aria-label="刷新目录" title="刷新目录"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 9a8.5 8.5 0 1 0 .8 5M20 3v6h-6"/></svg></button><button type="button" class="secondary" id="sdRemount">重新识别</button>'+
  '<button type="button" class="secondary" id="sdEject">弹出 SD 卡</button><button type="button" class="primary" id="sdLoad">加载所选资源</button><button type="button" class="primary" id="sdSaveAgain" hidden>保存结果</button><button type="button" class="secondary" id="sdCancel" hidden>取消</button></div>'+
  '<p id="sdSaved"></p>';
 document.body.append(dialog);
 const el=id=>document.getElementById(id),value=(id,fallback='')=>el(id)?.value||fallback;
 for(const [id,kind,label] of [['sdRemount','recognize','重新识别'],['sdEject','eject','弹出 SD 卡']])setActionIcon(document.getElementById(id),kind,label,label);
 const open=document.createElement('button');open.id='sdOpen';open.type='button';open.className='secondary file-shortcut';open.textContent='SD 卡资源';
 el('chooseLocalData').after(open);
 const save=document.createElement('button');save.id='sdSaveResult';save.type='button';save.className='secondary';save.textContent='保存结果到 SD 卡';
 el('downloadSummary').after(save);
 let catalog=null,index=null,controller=null,busy=false,mounted=false,ejected=false,lastFocus=null,mode='resources';
 const pageCache=new Map();
 const omitted=new Set(); // Explicit single-role loading survives observational refresh/reopen.
 const scoped=items=>items.filter(r=>FC.profile(r)===task);
 function status(text,error=false){el('sdStatus').textContent=text;el('sdStatus').classList.toggle('sd-error',error);}
 function setBusy(value){
  busy=value;
  dialog.setAttribute('aria-busy',String(value));
  for(const id of ['sdIndependent','sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel','sdRefresh','sdRemount','sdEject','sdLoad','sdSaveAgain'])if(el(id))el(id).disabled=value;
  for(const id of ['sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel','sdLoad'])if(el(id))el(id).disabled=value||!mounted||!catalog;
  for(const id of ['sdRefresh','sdEject','sdSaveAgain'])el(id).disabled=value||!mounted;
  el('sdLoad').disabled=value||!selectionReady();
  el('sdClose').disabled=value;el('sdCancel').hidden=!value;
  el('sdProgress').hidden=!value;
  open.disabled=value;save.disabled=value;
 }
 function bytesLabel(n){return n<1024?n+' 字节':n<1024*1024?(n/1024).toFixed(1)+' KiB':(n/1024/1024).toFixed(2)+' MiB';}
 const cleanName=s=>FC.clean(s).replace(/\s*\|\s*(?:处理数据|原始曲线)$/,'');
 function filtered(kind){
  return (catalog?.resources||[]).filter(r=>r.kind===kind).filter(r=>{
    const m=r.metadata||{};if(FC.profile(r)!==task)return false;
   return kind==='model'?(!el('sdModelType').value||m.model_name===el('sdModelType').value):
    (!el('sdDatasetGroup').value||(m.dataset_name||m.dataset)===el('sdDatasetGroup').value)&&
    (!value('sdTemp')||m.temperature===value('sdTemp'))&&(!value('sdCondition')||m.condition===value('sdCondition'))&&r.input_kind===value('sdKind','normalized');
  });
 }
 function options(id,kind,previous=''){
  const select=el(id);select.replaceChildren(new Option('不加载',''));
  for(const item of filtered(kind)){
   const role=kind==='dataset'?(item.input_kind==='raw'?' · 原始':' · 处理'):'';
   select.add(new Option(cleanName(item.name)+role,item.id));
  }
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(!select.value&&select.options.length===2&&!omitted.has(kind))select.selectedIndex=1;
 }
 function choices(id,values,caption='全部'){
  const select=el(id);if(!select)return;const previous=select.value;
  select.replaceChildren(new Option(caption,''));
  for(const value of [...new Set(values.filter(Boolean))])select.add(new Option(value+(id==='sdTemp'?' °C':''),value));
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(id==='sdModelType'&&!select.value&&select.options.length===2)select.selectedIndex=1;
 }
 function selectionReady(){return !!(mounted&&catalog&&(el('sdData').value||el('sdModel').value));}
 function updateSelection(){
  el('sdLoad').disabled=busy||!selectionReady();
  for(const id of ['sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel'])if(el(id))el(id).title=el(id).selectedOptions[0]?.textContent||'';
  const model=catalog?.resources.find(r=>r.id===el('sdModel').value),data=catalog?.resources.find(r=>r.id===el('sdData').value);
  el('sdResourceDetails').hidden=!model&&!data;
  el('sdSelectedDataName').textContent=data?'测试序列：'+data.name:'';
  el('sdSelectedModelName').textContent=model?'模型权重：'+model.name:'';
  if(model)el('sdModel').title=[model.metadata?.model_name,cleanName(model.name),bytesLabel(model.bytes)].filter(Boolean).join(' · ');
  if(data)el('sdData').title=cleanName(data.name)+' · '+bytesLabel(data.bytes);
 }
 function pairSelection(origin='data'){
  const message=el('sdPairStatus');message.textContent='';
  if(el('sdIndependent').checked)return;
  const reverse=origin==='model',source=catalog?.resources.find(r=>r.id===el(reverse?'sdModel':'sdData').value);
  if(!source)return; // Clearing one role explicitly preserves loading only the other role.
  if(omitted.has(reverse?'dataset':'model')){el(reverse?'sdData':'sdModel').value='';return;}
  const candidates=reverse?scoped(catalog.resources).filter(r=>r.kind==='dataset'&&r.input_kind===value('sdKind','normalized')):filtered('model');
  const matches=candidates.filter(r=>reverse?FC.pairBasis(r,source):FC.pairBasis(source,r));
  const target=el(reverse?'sdData':'sdModel');
  const choice=matches.find(r=>r.id===target.value)||(matches.length===1?matches[0]:null);
  if(reverse&&choice){
   const m=choice.metadata||{};
   el('sdDatasetGroup').value=m.dataset_name||m.dataset||'';
   if(el('sdTemp'))el('sdTemp').value='';
   if(el('sdCondition'))el('sdCondition').value='';
   renderFilters(1,false);
   if(el('sdTemp'))el('sdTemp').value=m.temperature??'';
   renderFilters(2,false);
   if(el('sdCondition'))el('sdCondition').value=m.condition??'';
   renderFilters(3,false);
  }
  target.value=choice?.id||'';
  const role=reverse?'测试序列':'权重';
  message.textContent=choice?'已选择对应'+role+'。':matches.length?'找到 '+matches.length+' 个对应'+role+'，请选择。':'未找到明确对应的'+role+'；可启用独立选择。';
 }
 function renderFilters(level=0,pair=true){
  const oldData=el('sdData').value,oldModel=el('sdModel').value,items=scoped(catalog?.resources||[]),data=items.filter(r=>r.kind==='dataset');
  if(level===0){choices('sdModelType',items.filter(r=>r.kind==='model').map(r=>r.metadata?.model_name),'全部模型');choices('sdDatasetGroup',data.map(r=>r.metadata?.dataset_name||r.metadata?.dataset),'全部数据集');}
  const ds=data.filter(r=>!el('sdDatasetGroup').value||(r.metadata?.dataset_name||r.metadata?.dataset)===el('sdDatasetGroup').value);
  if(level<=1)choices('sdTemp',ds.map(r=>r.metadata?.temperature),'全部温度');
  if(level<=2)choices('sdCondition',ds.filter(r=>!value('sdTemp')||r.metadata?.temperature===value('sdTemp')).map(r=>r.metadata?.condition),'全部工况');
  if(el('sdKind')&&!data.some(r=>r.input_kind===value('sdKind'))&&data.length)el('sdKind').value=data[0].input_kind;
  options('sdData','dataset',oldData);options('sdModel','model',oldModel);
  if(pair){
   if(level>0&&!el('sdData').value&&!el('sdIndependent').checked){
    el('sdModel').value='';el('sdPairStatus').textContent='当前筛选没有测试序列；可调整筛选或启用独立选择。';
   }else pairSelection(el('sdData').value?'data':'model');
  }
  updateSelection();
 }
 async function readGroup(signal){
  const previousData=el('sdData').value,previousModel=el('sdModel').value;
  catalog=null;options('sdData','dataset');options('sdModel','model');
  if(!index.catalogs){catalog=index;renderFilters();return;}
  const pages=index.catalogs.filter(p=>(!p.task_profile||p.task_profile===task)&&(p.kind==='dataset'||p.group===el('sdCollection').value)),items=new Map();
  for(const [i,p] of pages.entries()){
   status('正在读取实验目录（'+(i+1)+'/'+pages.length+'）…');
   const page=pageCache.get(p.id)||await transport.catalog(signal,p.id);pageCache.set(p.id,page);
   for(const r of page.resources){
    if(items.has(r.id)&&JSON.stringify({...items.get(r.id),_catalog:undefined})!==JSON.stringify({...r,_catalog:undefined}))throw Error('不同实验目录中的资源标识重复');
    items.set(r.id,{...r,_catalog:p.id});
   }
  }
  catalog={resources:[...items.values()]};renderFilters(0,false);options('sdData','dataset',previousData);options('sdModel','model',previousModel);pairSelection(el('sdData').value?'data':'model');updateSelection();
 }
 async function operation(fn){
  if(busy)return;controller=new AbortController();const signal=controller.signal;setBusy(true);el('sdProgress').removeAttribute('value');el('sdSaved').textContent='';
   try{await waitForIdle(signal);await fn(signal);}
  catch(e){
   if(['SD_EJECTED','SD_NOT_MOUNTED','SD_UNAVAILABLE','SD_READ'].includes(e.code))connection({mounted:false,ejected:e.code==='SD_EJECTED'});
    if(e.name==='AbortError'){
     const check=new AbortController(),timer=setTimeout(()=>check.abort(),1500);
     try{const state=await transport.state(check.signal);connection(state);status(mode==='save'?'页面操作已取消，保存状态未确认，请检查结果后再重试。':state.busy?'页面加载已取消；设备仍在结束读取，完成后可刷新目录或弹出。':'操作已取消。');}
     catch{status('页面操作已取消；暂时无法确认设备状态，请恢复连接后刷新目录。');}
     finally{clearTimeout(timer);}
    }else status(e.message,true);
  }
  finally{setBusy(false);controller=null;}
 }
  async function waitForIdle(signal){
   const started=performance.now();
   for(;;){
    signal.throwIfAborted();const state=await transport.state(signal);connection(state);
    if(!state.busy)return;
    status('设备正在结束当前读写，请稍候…');
    if(performance.now()-started>=5000)throw Error('设备当前读写尚未结束。可先关闭窗口，稍后刷新目录或弹出。');
    await new Promise((resolve,reject)=>{
     const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort);resolve();},abort=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort);reject(signal.reason||new DOMException('已取消','AbortError'));},timer=setTimeout(done,250);
     signal.addEventListener('abort',abort,{once:true});if(signal.aborted)abort();
    });
   }
  }
 async function refresh(signal){
  if(!mounted){status(ejected?'SD 卡已弹出。':'SD 卡尚未识别。');return;}
  status('正在读取 SD 卡目录…');index=await transport.catalog(signal);pageCache.clear();
  // Old cards lack task tags on page headers. Inspect metadata only, never the data/weights.
   const legacy=(index.catalogs||[]).filter(p=>p.kind==='model'&&!p.task_profile);
   for(const [i,p] of legacy.entries()){
    status('正在识别旧版实验目录（'+(i+1)+'/'+legacy.length+'）…');
   const page=await transport.catalog(signal,p.id);pageCache.set(p.id,page);
   const profiles=[...new Set(page.resources.filter(r=>r.kind==='model').map(r=>FC.profile(r)))];
   if(profiles.length===1)p.task_profile=profiles[0];
  }
  const previous=el('sdCollection').value;
  el('sdCollection').replaceChildren();
  const groups=[...new Set((index.catalogs||[]).filter(p=>p.kind==='model'&&(!p.task_profile||p.task_profile===task)).map(p=>p.group))];
  for(const group of groups)el('sdCollection').add(new Option(group,group));
  if(groups.includes(previous))el('sdCollection').value=previous;
  if(!groups.length)el('sdCollection').add(new Option('当前目录',''));
  await readGroup(signal);status('');
 }
 function connection(value){
  mounted=value.mounted===true;ejected=value.ejected===true;
  if(!mounted){catalog=null;index=null;options('sdData','dataset');options('sdModel','model');el('sdPairStatus').textContent='';el('sdResourceDetails').hidden=true;el('sdSelectedDataName').textContent=el('sdSelectedModelName').textContent='';}
 }
 async function connectOnOpen(signal){
  connection(await transport.state(signal));
  if(!mounted&&!ejected){status('正在识别 SD 卡…');await transport.action('remount',signal);connection(await transport.state(signal));}
  if(!mounted){status(ejected?'SD 卡已弹出。':'SD 卡尚未识别。');return false;}
  return true;
 }
 function show(nextMode='resources'){
  mode=nextMode;lastFocus=document.activeElement;
  const saving=mode==='save';
  el('sdTitle').textContent=saving?'保存结果到 SD 卡':'SD 卡资源 · '+FC.label(task);
  el('sdResourceFields').hidden=saving;
  for(const id of ['sdLoad','sdRefresh'])el(id).hidden=saving;
  el('sdSaveAgain').hidden=!saving;el('sdSaveAgain').textContent='保存结果';
  if(!dialog.open)dialog.showModal();
 }
 open.onclick=()=>{show();operation(async signal=>{if(await connectOnOpen(signal))await refresh(signal);});};
 el('sdClose').onclick=()=>{if(!busy){dialog.close();lastFocus?.focus();}};
 dialog.addEventListener('cancel',e=>{if(busy){e.preventDefault();controller?.abort();status('正在取消…');}});
 el('sdCancel').onclick=()=>{controller?.abort();status('正在取消…');};
 el('sdRefresh').onclick=()=>operation(refresh);
 el('sdCollection').onchange=()=>operation(async signal=>{omitted.clear();for(const p of index?.catalogs||[])if(p.kind==='model'&&p.group===el('sdCollection').value)pageCache.delete(p.id);await readGroup(signal);status('');});
 const changeFilter=level=>{omitted.clear();renderFilters(level);};
 el('sdModelType').onchange=()=>changeFilter(3);
 el('sdDatasetGroup').onchange=()=>changeFilter(1);
 if(el('sdTemp'))el('sdTemp').onchange=()=>changeFilter(2);
 for(const id of ['sdCondition','sdKind'])if(el(id))el(id).onchange=()=>changeFilter(3);
 el('sdData').onchange=()=>{if(el('sdData').value)omitted.clear();else omitted.add('dataset');pairSelection('data');updateSelection();};
 el('sdModel').onchange=()=>{if(el('sdModel').value)omitted.clear();else omitted.add('model');pairSelection('model');updateSelection();};
 el('sdIndependent').onchange=()=>{omitted.clear();pairSelection(el('sdData').value?'data':'model');updateSelection();};
 el('sdRemount').onclick=()=>operation(async signal=>{status('正在重新识别 SD 卡…');await transport.action('remount',signal);connection(await transport.state(signal));if(!mounted)throw Error('SD 卡尚未识别。');if(mode==='resources')await refresh(signal);else status('SD 卡已识别。');});
 el('sdEject').onclick=()=>operation(async signal=>{
  status('正在释放 SD 卡…');await transport.action('eject',signal);connection({mounted:false,ejected:true});status('SD 卡已弹出，可以取卡。');
 });
 el('sdLoad').onclick=()=>operation(async signal=>{
  if(S.active||S.importing)throw Error('请先结束当前推理或资源导入');
  connection(await transport.state(signal));
  if(!mounted)throw Error(ejected?'SD 卡已弹出。':'SD 卡尚未识别。');
  if(!catalog)throw Error('请先刷新 SD 卡目录');
  const find=id=>catalog.resources.find(r=>r.id===id);
  const data=find(el('sdData').value),model=find(el('sdModel').value),scaler=model?.scaler_id?find(model.scaler_id):null;
  if(!data&&!model)throw Error('请选择数据或模型');
  const entries=[data,model,scaler].filter(Boolean),total=entries.reduce((n,r)=>n+r.bytes,0);
  if(total>48*1024**2)throw Error('所选资源合计超过 48MiB，请分批加载');
  S.importing=true;let loaded=0;const bundle={signal};
  try{
   for(const [role,meta] of [['data',data],['model',model],['scaler',scaler]]){
    if(!meta)continue;
    status('正在加载：'+cleanName(meta.name));
    let blob=await FluxSDBridge.cachedResource(meta);
    if(blob&&await FluxSD.hashBlob(blob,signal)!==meta.sha256)blob=null;
    if(!blob){
     const current=await transport.catalog(signal,meta._catalog||'');
     const checked=current.resources.find(r=>r.id===meta.id);
     if(!checked||checked.sha256!==meta.sha256||checked.bytes!==meta.bytes||checked.path!==meta.path)throw Error('SD 卡资源已变化，请刷新目录后重试。');
     blob=await transport.download(meta,current.generation,signal,(n)=>{el('sdProgress').value=(loaded+n)/total*100;status('正在加载：'+cleanName(meta.name)+'（'+Math.round((loaded+n)/total*100)+'%）');});
    }
    bundle[role]={meta,blob};loaded+=meta.bytes;el('sdProgress').value=loaded/total*100;
   }
   signal.throwIfAborted();status('正在检查资源并保存到浏览器…');el('sdProgress').removeAttribute('value');
   const result=await FluxSDBridge.importResources(bundle);
    S.catalog=await api('/api/catalog');
    if(S.taskController){await S.taskController.imported([{d:result.dataset,result}],result.model?'model':'data');renderLibrary();dialog.close();showTab('studio');toast('SD 资源已加载');return;}
    if(result.dataset){setDataView(result.dataset.kind);refreshDatasetGroups(result.dataset.dataset);renderDatasets(result.dataset.id);}
   if(result.model)syncSelection('resource',{model:result.model.id,collection:result.weight.collection,weight:result.weight.id});
   renderLibrary();saveWorkspace();status('资源已加载。请检查列映射，然后开始推理。');
   dialog.close();showTab(result.dataset?.kind==='raw'?'raw':'studio');toast('SD 资源已加载');
  }finally{S.importing=false;}
 });
 async function saveCurrent(signal){
   if(!S.run)throw Error('当前没有可保存的预测结果');
   status('正在准备结果并计算校验值…');
   const blob=await FluxSDBridge.exportResult(S.run);
   let polling=true,pollBusy=false;const pollAbort=new AbortController();
   const timer=setInterval(async()=>{
    if(pollBusy||!polling)return;pollBusy=true;
    try{const state=await transport.state(pollAbort.signal);if(polling&&[3,4].includes(state.phase)&&state.total>0){
      el('sdProgress').value=state.bytes/state.total*100;status((state.phase===4?'正在校验写入结果':'正在写入 SD 卡')+'（'+Math.round(state.bytes/state.total*100)+'%）');
    }}catch{}finally{pollBusy=false;}
   },1000);
   let result;
   try{result=await transport.save(blob,signal,(n,total)=>{
    el('sdProgress').value=n/total*100;status(n===total?'传输完成，正在等待 SD 卡写入校验…':'正在保存结果（'+Math.round(n/total*100)+'%）');
   });
   }finally{polling=false;clearInterval(timer);pollAbort.abort();}
   el('sdSaved').textContent='已保存：'+result.path;el('sdSaveAgain').textContent='再次保存';
   status('结果已写入并通过校验。取卡前请点击“弹出 SD 卡”。');
 }
 save.onclick=()=>{show('save');operation(async signal=>{if(await connectOnOpen(signal))await saveCurrent(signal);});};
 el('sdSaveAgain').onclick=()=>operation(saveCurrent);
  document.dispatchEvent(new Event('fluxscope-sd-ready'));
};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
