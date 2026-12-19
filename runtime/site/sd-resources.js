/* SD UI integrates with existing resource selectors and result display. */
(()=>{
'use strict';
const start=()=>{
 if(!window.FluxSDBridge||!window.FluxSD||!location.pathname.startsWith('/fluxscope/'))return;
 const transport=FluxSD.createTransport(window.fetch.bind(window)); // absolute URL bypasses bridge's /api mock
 const dialog=document.createElement('dialog');dialog.id='sdDialog';dialog.setAttribute('aria-labelledby','sdTitle');
 dialog.innerHTML='<div class="sd-heading"><h2 id="sdTitle">SD 卡资源</h2><button type="button" class="secondary" id="sdClose">关闭</button></div>'+
  '<p id="sdHint">选择资源并加载到当前浏览器，再使用原观测台开始推理。原始数据用于查看曲线。</p>'+
  '<div id="sdResourceFields"><div class="sd-filters">'+
  '<label for="sdCollection">实验组<select id="sdCollection"></select></label><label for="sdModelType">模型 / 输入组合<select id="sdModelType"></select></label>'+
  '<label for="sdDatasetGroup">数据集<select id="sdDatasetGroup"></select></label><label for="sdTemp">数据温度<select id="sdTemp"></select></label>'+
  '<label for="sdCondition">数据工况<select id="sdCondition"></select></label><label for="sdKind">数据类型<select id="sdKind"><option value="normalized">处理数据</option><option value="raw">原始曲线</option></select></label></div>'+
  '<label for="sdData">测试序列<select id="sdData"></select></label><label for="sdModel">模型权重<select id="sdModel"></select></label>'+
  '<p id="sdSelection" role="status"></p><p id="sdAvailability"></p></div>'+
  '<progress id="sdProgress" hidden max="100"></progress><p id="sdStatus" role="status" aria-live="polite"></p>'+
  '<div class="sd-actions"><button type="button" class="secondary" id="sdRefresh">刷新目录</button><button type="button" class="secondary" id="sdRemount">重新识别</button>'+
  '<button type="button" class="secondary" id="sdEject">弹出 SD 卡</button><button type="button" class="primary" id="sdLoad">加载所选资源</button><button type="button" class="primary" id="sdSaveAgain" hidden>保存结果</button><button type="button" class="secondary" id="sdCancel" hidden>取消</button></div>'+
  '<p id="sdSaved"></p>';
 document.body.append(dialog);
 const el=id=>document.getElementById(id);
 const open=document.createElement('button');open.id='sdOpen';open.type='button';open.className='secondary file-shortcut';open.textContent='SD 卡资源';
 el('chooseLocalData').after(open);
 const save=document.createElement('button');save.id='sdSaveResult';save.type='button';save.className='secondary';save.textContent='保存结果到 SD 卡';
 el('downloadSummary').after(save);
 let catalog=null,index=null,controller=null,busy=false,lastFocus=null,mode='resources';
 function status(text,error=false){el('sdStatus').textContent=text;el('sdStatus').classList.toggle('sd-error',error);}
 function setBusy(value){
  busy=value;
  for(const id of ['sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel','sdRefresh','sdRemount','sdEject','sdLoad','sdSaveAgain'])el(id).disabled=value;
  el('sdClose').disabled=value;el('sdCancel').hidden=!value;
  el('sdProgress').hidden=!value;
  open.disabled=value;save.disabled=value;
 }
 function bytesLabel(n){return n<1024?n+' 字节':n<1024*1024?(n/1024).toFixed(1)+' KiB':(n/1024/1024).toFixed(2)+' MiB';}
 const cleanName=s=>String(s||'').replace(/\s*\[[a-f0-9]{6,64}\](?=(?:\.flux)?\.json$|$)/i,'').replace(/(?:\.flux)?\.json$/i,'').replace(/\s*\|\s*(?:处理数据|原始曲线)$/,'');
 function filtered(kind){
  return (catalog?.resources||[]).filter(r=>r.kind===kind).filter(r=>{
   const m=r.metadata||{};
   return kind==='model'?(!el('sdModelType').value||m.model_name===el('sdModelType').value):
    (!el('sdDatasetGroup').value||(m.dataset_name||m.dataset)===el('sdDatasetGroup').value)&&
    (!el('sdTemp').value||m.temperature===el('sdTemp').value)&&(!el('sdCondition').value||m.condition===el('sdCondition').value)&&r.input_kind===el('sdKind').value;
  });
 }
 function options(id,kind,previous=''){
  const select=el(id);select.replaceChildren(new Option('不加载',''));
  for(const item of filtered(kind)){
   const role=kind==='dataset'?(item.input_kind==='raw'?' · 原始':' · 处理'):'';
   select.add(new Option(cleanName(item.name)+role,item.id));
  }
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(!select.value&&select.options.length===2)select.selectedIndex=1;
 }
 function choices(id,values,caption='全部'){
  const select=el(id),previous=select.value;
  select.replaceChildren(new Option(caption,''));
  for(const value of [...new Set(values.filter(Boolean))])select.add(new Option(value+(id==='sdTemp'?' °C':''),value));
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(id==='sdModelType'&&!select.value&&select.options.length===2)select.selectedIndex=1;
 }
 function updateSelection(){
  for(const id of ['sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel'])el(id).title=el(id).selectedOptions[0]?.textContent||'';
  const model=catalog?.resources.find(r=>r.id===el('sdModel').value),data=catalog?.resources.find(r=>r.id===el('sdData').value);
  el('sdSelection').textContent=model?(model.metadata?.model_name||'GRU')+' · '+cleanName(model.name)+' · '+bytesLabel(model.bytes):'请选择模型权重；也可以单独加载数据。';
  if(data)el('sdSelection').textContent+='；数据：'+cleanName(data.name);
 }
 function renderFilters(level=0){
  const oldData=el('sdData').value,oldModel=el('sdModel').value,items=catalog?.resources||[],data=items.filter(r=>r.kind==='dataset');
  if(level===0){choices('sdModelType',items.filter(r=>r.kind==='model').map(r=>r.metadata?.model_name),'全部模型');choices('sdDatasetGroup',data.map(r=>r.metadata?.dataset_name||r.metadata?.dataset),'全部数据集');}
  const ds=data.filter(r=>!el('sdDatasetGroup').value||(r.metadata?.dataset_name||r.metadata?.dataset)===el('sdDatasetGroup').value);
  if(level<=1)choices('sdTemp',ds.map(r=>r.metadata?.temperature),'全部温度');
  if(level<=2)choices('sdCondition',ds.filter(r=>!el('sdTemp').value||r.metadata?.temperature===el('sdTemp').value).map(r=>r.metadata?.condition),'全部工况');
  if(!data.some(r=>r.input_kind===el('sdKind').value)&&data.length)el('sdKind').value=data[0].input_kind;
  options('sdData','dataset',oldData);options('sdModel','model',oldModel);updateSelection();
 }
 async function readGroup(signal){
  const previousData=el('sdData').value,previousModel=el('sdModel').value;
  catalog=null;options('sdData','dataset');options('sdModel','model');
  if(!index.catalogs){catalog=index;renderFilters();return;}
  const pages=index.catalogs.filter(p=>p.kind==='dataset'||p.group===el('sdCollection').value),items=new Map();
  for(const [i,p] of pages.entries()){
   status('正在读取实验目录（'+(i+1)+'/'+pages.length+'）…');
   const page=await transport.catalog(signal,p.id);
   for(const r of page.resources){
    if(items.has(r.id)&&JSON.stringify({...items.get(r.id),_catalog:undefined})!==JSON.stringify({...r,_catalog:undefined}))throw Error('不同实验目录中的资源标识重复');
    items.set(r.id,{...r,_catalog:p.id});
   }
  }
  catalog={resources:[...items.values()]};renderFilters();options('sdData','dataset',previousData);options('sdModel','model',previousModel);updateSelection();
 }
 async function operation(fn){
  if(busy)return;controller=new AbortController();const signal=controller.signal;setBusy(true);el('sdProgress').removeAttribute('value');el('sdSaved').textContent='';
  try{await fn(signal);}
  catch(e){status(e.name==='AbortError'?'操作已取消。':e.message,true);}
  finally{setBusy(false);controller=null;}
 }
 async function refresh(signal){
  status('正在读取 SD 卡目录…');index=await transport.catalog(signal);
  const previous=el('sdCollection').value;
  el('sdCollection').replaceChildren();
  const groups=[...new Set((index.catalogs||[]).filter(p=>p.kind==='model').map(p=>p.group))];
  for(const group of groups)el('sdCollection').add(new Option(group,group));
  if(groups.includes(previous))el('sdCollection').value=previous;
  if(!groups.length)el('sdCollection').add(new Option('当前目录',''));
  el('sdAvailability').textContent=index.browser_note||(!index.catalogs?'此卡使用单目录清单；其他实验组需使用新版完整目录资源包，或按旧包说明切换清单。':'');
  await readGroup(signal);status('请选择需要加载的数据和模型。');
 }
 function show(nextMode='resources'){
  mode=nextMode;lastFocus=document.activeElement;
  const saving=mode==='save';
  el('sdTitle').textContent=saving?'保存结果到 SD 卡':'SD 卡资源';
  el('sdHint').textContent=saving?'将本次预测 CSV、统计和来源信息保存为 ZIP。原始资源不会覆盖。':'选择资源并加载到当前浏览器，再使用原观测台开始推理。原始数据用于查看曲线。';
  el('sdResourceFields').hidden=saving;
  for(const id of ['sdLoad','sdRefresh'])el(id).hidden=saving;
  el('sdSaveAgain').hidden=!saving;el('sdSaveAgain').textContent='保存结果';
  if(!dialog.open)dialog.showModal();
 }
 open.onclick=()=>{show();operation(refresh);};
 el('sdClose').onclick=()=>{if(!busy){dialog.close();lastFocus?.focus();}};
 dialog.addEventListener('cancel',e=>{if(busy){e.preventDefault();controller?.abort();status('正在取消…');}});
 el('sdCancel').onclick=()=>{controller?.abort();status('正在取消…');};
 el('sdRefresh').onclick=()=>operation(refresh);
 el('sdCollection').onchange=()=>operation(async signal=>{await readGroup(signal);status('请选择需要加载的数据和模型。');});
 el('sdModelType').onchange=()=>renderFilters(3);
 el('sdDatasetGroup').onchange=()=>renderFilters(1);
 el('sdTemp').onchange=()=>renderFilters(2);
 el('sdCondition').onchange=el('sdKind').onchange=()=>renderFilters(3);
 el('sdData').onchange=el('sdModel').onchange=updateSelection;
 el('sdRemount').onclick=()=>operation(async signal=>{status('正在重新识别 SD 卡…');await transport.action('remount',signal);if(mode==='resources')await refresh(signal);else status('SD 卡已识别，可以保存结果。');});
 el('sdEject').onclick=()=>operation(async signal=>{
  status('正在释放 SD 卡…');await transport.action('eject',signal);catalog=null;options('sdData','dataset');options('sdModel','model');status('SD 卡已释放，可以取卡。再次使用时点击重新识别。');
 });
 el('sdLoad').onclick=()=>operation(async signal=>{
  if(S.active||S.importing)throw Error('请先结束当前推理或资源导入');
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
 save.onclick=()=>{show('save');operation(saveCurrent);};
 el('sdSaveAgain').onclick=()=>operation(saveCurrent);
};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
