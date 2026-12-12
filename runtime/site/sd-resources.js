/* SD UI integrates with existing resource selectors and result display. */
(()=>{
'use strict';
const start=()=>{
 if(!window.FluxSDBridge||!window.FluxSD||!location.pathname.startsWith('/fluxscope/'))return;
 const transport=FluxSD.createTransport(window.fetch.bind(window)); // absolute URL bypasses bridge's /api mock
 const dialog=document.createElement('dialog');dialog.id='sdDialog';dialog.setAttribute('aria-labelledby','sdTitle');
 dialog.innerHTML='<div class="sd-heading"><h2 id="sdTitle">SD 卡资源</h2><button type="button" class="secondary" id="sdClose">关闭</button></div>'+
  '<p>选择资源并加载到当前浏览器，再使用原观测台开始推理。原始数据用于查看曲线。</p>'+
  '<label for="sdData">数据<select id="sdData"></select></label><label for="sdModel">模型与权重<select id="sdModel"></select></label>'+
  '<progress id="sdProgress" hidden max="100"></progress><p id="sdStatus" role="status" aria-live="polite"></p>'+
  '<div class="sd-actions"><button type="button" class="secondary" id="sdRefresh">刷新目录</button><button type="button" class="secondary" id="sdRemount">重新识别</button>'+
  '<button type="button" class="secondary" id="sdEject">弹出 SD 卡</button><button type="button" class="primary" id="sdLoad">加载所选资源</button><button type="button" class="secondary" id="sdCancel" hidden>取消</button></div>'+
  '<p id="sdSaved"></p>';
 document.body.append(dialog);
 const el=id=>document.getElementById(id);
 const open=document.createElement('button');open.id='sdOpen';open.type='button';open.className='secondary file-shortcut';open.textContent='SD 卡资源';
 el('chooseLocalData').after(open);
 const save=document.createElement('button');save.id='sdSaveResult';save.type='button';save.className='secondary';save.textContent='保存结果到 SD 卡';
 el('downloadSummary').after(save);
 let catalog=null,controller=null,busy=false,lastFocus=null;
 function status(text,error=false){el('sdStatus').textContent=text;el('sdStatus').classList.toggle('sd-error',error);}
 function setBusy(value){
  busy=value;
  for(const id of ['sdData','sdModel','sdRefresh','sdRemount','sdEject','sdLoad'])el(id).disabled=value;
  el('sdClose').disabled=value;el('sdCancel').hidden=!value;
  el('sdProgress').hidden=!value;
  open.disabled=value;save.disabled=value;
 }
 function options(id,kind,previous=''){
  const select=el(id);select.replaceChildren(new Option('不加载',''));
  for(const item of catalog?.resources.filter(r=>r.kind===kind)||[]){
   const role=kind==='dataset'?(item.input_kind==='raw'?' · 原始':' · 处理'):'';
   select.add(new Option(item.name+role+' · '+(item.bytes/1024/1024).toFixed(2)+'MiB',item.id));
  }
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(!select.value&&select.options.length===2)select.selectedIndex=1;
 }
 async function operation(fn){
  if(busy)return;controller=new AbortController();const signal=controller.signal;setBusy(true);el('sdProgress').removeAttribute('value');el('sdSaved').textContent='';
  try{await fn(signal);}
  catch(e){status(e.name==='AbortError'?'操作已取消。':e.message,true);}
  finally{setBusy(false);controller=null;}
 }
 async function refresh(signal){
  const d=el('sdData').value,m=el('sdModel').value;
  status('正在读取 SD 卡目录…');catalog=await transport.catalog(signal);
  options('sdData','dataset',d);options('sdModel','model',m);status('请选择需要加载的数据和模型。');
 }
 function show(){lastFocus=document.activeElement;if(!dialog.open)dialog.showModal();}
 open.onclick=()=>{show();operation(refresh);};
 el('sdClose').onclick=()=>{if(!busy){dialog.close();lastFocus?.focus();}};
 dialog.addEventListener('cancel',e=>{if(busy){e.preventDefault();controller?.abort();status('正在取消…');}});
 el('sdCancel').onclick=()=>{controller?.abort();status('正在取消…');};
 el('sdRefresh').onclick=()=>operation(refresh);
 el('sdRemount').onclick=()=>operation(async signal=>{status('正在重新识别 SD 卡…');await transport.action('remount',signal);await refresh(signal);});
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
    status('正在加载：'+meta.name);
    let blob=await FluxSDBridge.cachedResource(meta);
    if(blob&&await FluxSD.hashBlob(blob,signal)!==meta.sha256)blob=null;
    blob??=await transport.download(meta,catalog.generation,signal,(n)=>{el('sdProgress').value=(loaded+n)/total*100;status('正在加载：'+meta.name+'（'+Math.round((loaded+n)/total*100)+'%）');});
    bundle[role]={meta,blob};loaded+=meta.bytes;el('sdProgress').value=loaded/total*100;
   }
   signal.throwIfAborted();status('正在检查资源并保存到浏览器…');el('sdProgress').removeAttribute('value');
   const result=await FluxSDBridge.importResources(bundle);signal.throwIfAborted();
   S.catalog=await api('/api/catalog');
   if(result.model){renderModels(result.model.id);renderCollections('SD 卡');renderWeights(result.weight.id);}
   if(result.dataset){setDataView(result.dataset.kind);refreshDatasetGroups('custom');renderDatasets(result.dataset.id);}
   renderLibrary();saveWorkspace();status('资源已加载。请检查列映射，然后开始推理。');
   dialog.close();showTab(result.dataset?.kind==='raw'?'raw':'studio');toast('SD 资源已加载');
  }finally{S.importing=false;}
 });
 save.onclick=()=>{
  show();operation(async signal=>{
   if(!S.run)throw Error('当前没有可保存的预测结果');
   status('正在准备结果并计算校验值…');
   const blob=await FluxSDBridge.exportResult(S.run);
   const result=await transport.save(blob,signal,(n,total)=>{
    el('sdProgress').value=n/total*100;status(n===total?'传输完成，正在等待 SD 卡写入校验…':'正在保存结果（'+Math.round(n/total*100)+'%）');
   });
   el('sdSaved').textContent='已保存：'+result.path;
   status('结果已写入并通过校验。取卡前请点击“弹出 SD 卡”。');
  });
 };
};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
