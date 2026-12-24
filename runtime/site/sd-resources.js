/* SD UI integrates with existing resource selectors and result display. */
(()=>{
'use strict';
const start=()=>{
 if(!window.FluxSDBridge||!window.FluxSD||!location.pathname.startsWith('/fluxscope/'))return;
 const FC=window.FluxCatalog,task=window.FLUX_TASK_PROFILE?.id||'soc';
 const hasFilter=name=>FC.profiles[task]?.resourceFilters.includes(name)===true;
 const transport=FluxSD.createTransport(window.fetch.bind(window)); // absolute URL bypasses bridge's /api mock
 const dialog=document.createElement('dialog');dialog.id='sdDialog';dialog.setAttribute('aria-labelledby','sdTitle');
 dialog.innerHTML='<div class="sd-heading"><h2 id="sdTitle">SD ����Դ</h2><button type="button" class="secondary" id="sdClose">�ر�</button></div>'+
  '<div id="sdResourceFields"><div class="sd-filters">'+
  '<label for="sdCollection">ʵ����<select id="sdCollection"></select></label><label for="sdModelType">ģ�� / �������<select id="sdModelType"></select></label>'+
  '<label for="sdDatasetGroup">���ݼ�<select id="sdDatasetGroup"></select></label>'+
  (hasFilter('temperature')?'<label for="sdTemp">�����¶�<select id="sdTemp"></select></label>':'')+
  (hasFilter('condition')?'<label for="sdCondition">���ݹ���<select id="sdCondition"></select></label>':'')+
  (hasFilter('kind')?'<label for="sdKind">��������<select id="sdKind"><option value="normalized">��������</option><option value="raw">ԭʼ����</option></select></label>':'')+'</div>'+
  '<label for="sdData">��������<select id="sdData"></select></label><label for="sdModel">ģ��Ȩ��<select id="sdModel"></select></label>'+
  '<label class="sd-pair-mode" for="sdIndependent"><input type="checkbox" id="sdIndependent">����ѡ�����ݺ�Ȩ��</label><p id="sdPairStatus" role="status" aria-live="polite"></p>'+
  '<details id="sdSelectionDetails" hidden><summary>��ѡ��Դ����</summary><p id="sdSelectedDataName"></p><p id="sdSelectedModelName"></p></details></div>'+
  '<progress id="sdProgress" hidden max="100"></progress><p id="sdStatus" role="status" aria-live="polite"></p>'+
  '<div class="sd-actions"><button type="button" class="secondary" id="sdRefresh">ˢ��Ŀ¼</button><button type="button" class="secondary" id="sdRemount">����ʶ��</button>'+
  '<button type="button" class="secondary" id="sdEject">���� SD ��</button><button type="button" class="primary" id="sdLoad">������ѡ��Դ</button><button type="button" class="primary" id="sdSaveAgain" hidden>������</button><button type="button" class="secondary" id="sdCancel" hidden>ȡ��</button></div>'+
  '<p id="sdSaved"></p>';
 document.body.append(dialog);
 const el=id=>document.getElementById(id),value=(id,fallback='')=>el(id)?.value||fallback;
 const open=document.createElement('button');open.id='sdOpen';open.type='button';open.className='secondary file-shortcut';open.textContent='SD ����Դ';
 el('chooseLocalData').after(open);
 const save=document.createElement('button');save.id='sdSaveResult';save.type='button';save.className='secondary';save.textContent='�������� SD ��';
 el('downloadSummary').after(save);
 let catalog=null,index=null,controller=null,busy=false,mounted=false,ejected=false,lastFocus=null,mode='resources';
 const pageCache=new Map();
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
 function bytesLabel(n){return n<1024?n+' �ֽ�':n<1024*1024?(n/1024).toFixed(1)+' KiB':(n/1024/1024).toFixed(2)+' MiB';}
 const cleanName=s=>FC.clean(s).replace(/\s*\|\s*(?:��������|ԭʼ����)$/,'');
 function filtered(kind){
  return (catalog?.resources||[]).filter(r=>r.kind===kind).filter(r=>{
    const m=r.metadata||{};if(FC.profile(r)!==task)return false;
   return kind==='model'?(!el('sdModelType').value||m.model_name===el('sdModelType').value):
    (!el('sdDatasetGroup').value||(m.dataset_name||m.dataset)===el('sdDatasetGroup').value)&&
    (!value('sdTemp')||m.temperature===value('sdTemp'))&&(!value('sdCondition')||m.condition===value('sdCondition'))&&r.input_kind===value('sdKind','normalized');
  });
 }
 function options(id,kind,previous=''){
  const select=el(id);select.replaceChildren(new Option('������',''));
  for(const item of filtered(kind)){
   const role=kind==='dataset'?(item.input_kind==='raw'?' �� ԭʼ':' �� ����'):'';
   select.add(new Option(cleanName(item.name)+role,item.id));
  }
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(!select.value&&select.options.length===2)select.selectedIndex=1;
 }
 function choices(id,values,caption='ȫ��'){
  const select=el(id);if(!select)return;const previous=select.value;
  select.replaceChildren(new Option(caption,''));
  for(const value of [...new Set(values.filter(Boolean))])select.add(new Option(value+(id==='sdTemp'?' ��C':''),value));
  if([...select.options].some(o=>o.value===previous))select.value=previous;
  if(id==='sdModelType'&&!select.value&&select.options.length===2)select.selectedIndex=1;
 }
 function selectionReady(){return !!(mounted&&catalog&&(el('sdData').value||el('sdModel').value));}
 function updateSelection(){
  el('sdLoad').disabled=busy||!selectionReady();
  for(const id of ['sdCollection','sdModelType','sdDatasetGroup','sdTemp','sdCondition','sdKind','sdData','sdModel'])if(el(id))el(id).title=el(id).selectedOptions[0]?.textContent||'';
  const model=catalog?.resources.find(r=>r.id===el('sdModel').value),data=catalog?.resources.find(r=>r.id===el('sdData').value);
  el('sdSelectionDetails').hidden=!model&&!data;
  el('sdSelectedDataName').textContent=data?'�������У�'+data.name:'';
  el('sdSelectedModelName').textContent=model?'ģ��Ȩ�أ�'+model.name:'';
  if(model)el('sdModel').title=[model.metadata?.model_name,cleanName(model.name),bytesLabel(model.bytes)].filter(Boolean).join(' �� ');
  if(data)el('sdData').title=cleanName(data.name)+' �� '+bytesLabel(data.bytes);
 }
 function pairSelection(origin='data'){
  const message=el('sdPairStatus');message.textContent='';
  if(el('sdIndependent').checked)return;
  const reverse=origin==='model',source=catalog?.resources.find(r=>r.id===el(reverse?'sdModel':'sdData').value);
  if(!source)return; // Clearing one role explicitly preserves loading only the other role.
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
  const role=reverse?'��������':'Ȩ��';
  message.textContent=choice?'��ѡ���Ӧ'+role+'��':matches.length?'�ҵ� '+matches.length+' ����Ӧ'+role+'����ѡ��':'δ�ҵ���ȷ��Ӧ��'+role+'�������ö���ѡ��';
 }
 function renderFilters(level=0,pair=true){
  const oldData=el('sdData').value,oldModel=el('sdModel').value,items=scoped(catalog?.resources||[]),data=items.filter(r=>r.kind==='dataset');
  if(level===0){choices('sdModelType',items.filter(r=>r.kind==='model').map(r=>r.metadata?.model_name),'ȫ��ģ��');choices('sdDatasetGroup',data.map(r=>r.metadata?.dataset_name||r.metadata?.dataset),'ȫ�����ݼ�');}
  const ds=data.filter(r=>!el('sdDatasetGroup').value||(r.metadata?.dataset_name||r.metadata?.dataset)===el('sdDatasetGroup').value);
  if(level<=1)choices('sdTemp',ds.map(r=>r.metadata?.temperature),'ȫ���¶�');
  if(level<=2)choices('sdCondition',ds.filter(r=>!value('sdTemp')||r.metadata?.temperature===value('sdTemp')).map(r=>r.metadata?.condition),'ȫ������');
  if(el('sdKind')&&!data.some(r=>r.input_kind===value('sdKind'))&&data.length)el('sdKind').value=data[0].input_kind;
  options('sdData','dataset',oldData);options('sdModel','model',oldModel);
  if(pair){
   if(level>0&&!el('sdData').value&&!el('sdIndependent').checked){
    el('sdModel').value='';el('sdPairStatus').textContent='��ǰɸѡû�в������У��ɵ���ɸѡ�����ö���ѡ��';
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
   status('���ڶ�ȡʵ��Ŀ¼��'+(i+1)+'/'+pages.length+'����');
   const page=pageCache.get(p.id)||await transport.catalog(signal,p.id);pageCache.set(p.id,page);
   for(const r of page.resources){
    if(items.has(r.id)&&JSON.stringify({...items.get(r.id),_catalog:undefined})!==JSON.stringify({...r,_catalog:undefined}))throw Error('��ͬʵ��Ŀ¼�е���Դ��ʶ�ظ�');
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
     try{const state=await transport.state(check.signal);connection(state);status(mode==='save'?'ҳ�������ȡ��������״̬δȷ�ϣ��������������ԡ�':state.busy?'ҳ�������ȡ�����豸���ڽ�����ȡ����ɺ��ˢ��Ŀ¼�򵯳���':'������ȡ����');}
     catch{status('ҳ�������ȡ������ʱ�޷�ȷ���豸״̬����ָ����Ӻ�ˢ��Ŀ¼��');}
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
    status('�豸���ڽ�����ǰ��д�����Ժ�');
    if(performance.now()-started>=5000)throw Error('�豸��ǰ��д��δ���������ȹرմ��ڣ��Ժ�ˢ��Ŀ¼�򵯳���');
    await new Promise((resolve,reject)=>{
     const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort);resolve();},abort=()=>{clearTimeout(timer);signal.removeEventListener('abort',abort);reject(signal.reason||new DOMException('��ȡ��','AbortError'));},timer=setTimeout(done,250);
     signal.addEventListener('abort',abort,{once:true});if(signal.aborted)abort();
    });
   }
  }
 async function refresh(signal){
  if(!mounted){status(ejected?'SD ���ѵ�����':'SD ����δʶ��');return;}
  status('���ڶ�ȡ SD ��Ŀ¼��');index=await transport.catalog(signal);pageCache.clear();
  // Old cards lack task tags on page headers. Inspect metadata only, never the data/weights.
   const legacy=(index.catalogs||[]).filter(p=>p.kind==='model'&&!p.task_profile);
   for(const [i,p] of legacy.entries()){
    status('����ʶ��ɰ�ʵ��Ŀ¼��'+(i+1)+'/'+legacy.length+'����');
   const page=await transport.catalog(signal,p.id);pageCache.set(p.id,page);
   const profiles=[...new Set(page.resources.filter(r=>r.kind==='model').map(r=>FC.profile(r)))];
   if(profiles.length===1)p.task_profile=profiles[0];
  }
  const previous=el('sdCollection').value;
  el('sdCollection').replaceChildren();
  const groups=[...new Set((index.catalogs||[]).filter(p=>p.kind==='model'&&(!p.task_profile||p.task_profile===task)).map(p=>p.group))];
  for(const group of groups)el('sdCollection').add(new Option(group,group));
  if(groups.includes(previous))el('sdCollection').value=previous;
  if(!groups.length)el('sdCollection').add(new Option('��ǰĿ¼',''));
  await readGroup(signal);status('');
 }
 function connection(value){
  mounted=value.mounted===true;ejected=value.ejected===true;
  if(!mounted){catalog=null;index=null;options('sdData','dataset');options('sdModel','model');el('sdPairStatus').textContent='';el('sdSelectionDetails').hidden=true;el('sdSelectedDataName').textContent=el('sdSelectedModelName').textContent='';}
 }
 async function connectOnOpen(signal){
  connection(await transport.state(signal));
  if(!mounted&&!ejected){status('����ʶ�� SD ����');await transport.action('remount',signal);connection(await transport.state(signal));}
  if(!mounted){status(ejected?'SD ���ѵ�����':'SD ����δʶ��');return false;}
  return true;
 }
 function show(nextMode='resources'){
  mode=nextMode;lastFocus=document.activeElement;
  const saving=mode==='save';
  el('sdTitle').textContent=saving?'�������� SD ��':'SD ����Դ �� '+FC.label(task);
  el('sdResourceFields').hidden=saving;
  for(const id of ['sdLoad','sdRefresh'])el(id).hidden=saving;
  el('sdSaveAgain').hidden=!saving;el('sdSaveAgain').textContent='������';
  if(!dialog.open)dialog.showModal();
 }
 open.onclick=()=>{show();operation(async signal=>{if(await connectOnOpen(signal))await refresh(signal);});};
 el('sdClose').onclick=()=>{if(!busy){dialog.close();lastFocus?.focus();}};
 dialog.addEventListener('cancel',e=>{if(busy){e.preventDefault();controller?.abort();status('����ȡ����');}});
 el('sdCancel').onclick=()=>{controller?.abort();status('����ȡ����');};
 el('sdRefresh').onclick=()=>operation(refresh);
 el('sdCollection').onchange=()=>operation(async signal=>{for(const p of index?.catalogs||[])if(p.kind==='model'&&p.group===el('sdCollection').value)pageCache.delete(p.id);await readGroup(signal);status('');});
 el('sdModelType').onchange=()=>renderFilters(3);
 el('sdDatasetGroup').onchange=()=>renderFilters(1);
 if(el('sdTemp'))el('sdTemp').onchange=()=>renderFilters(2);
 for(const id of ['sdCondition','sdKind'])if(el(id))el(id).onchange=()=>renderFilters(3);
 el('sdData').onchange=()=>{pairSelection('data');updateSelection();};
 el('sdModel').onchange=()=>{pairSelection('model');updateSelection();};
 el('sdIndependent').onchange=()=>{pairSelection(el('sdData').value?'data':'model');updateSelection();};
 el('sdRemount').onclick=()=>operation(async signal=>{status('��������ʶ�� SD ����');await transport.action('remount',signal);connection(await transport.state(signal));if(!mounted)throw Error('SD ����δʶ��');if(mode==='resources')await refresh(signal);else status('SD ����ʶ��');});
 el('sdEject').onclick=()=>operation(async signal=>{
  status('�����ͷ� SD ����');await transport.action('eject',signal);connection({mounted:false,ejected:true});status('SD ���ѵ���������ȡ����');
 });
 el('sdLoad').onclick=()=>operation(async signal=>{
  if(S.active||S.importing)throw Error('���Ƚ�����ǰ��������Դ����');
  connection(await transport.state(signal));
  if(!mounted)throw Error(ejected?'SD ���ѵ�����':'SD ����δʶ��');
  if(!catalog)throw Error('����ˢ�� SD ��Ŀ¼');
  const find=id=>catalog.resources.find(r=>r.id===id);
  const data=find(el('sdData').value),model=find(el('sdModel').value),scaler=model?.scaler_id?find(model.scaler_id):null;
  if(!data&&!model)throw Error('��ѡ�����ݻ�ģ��');
  const entries=[data,model,scaler].filter(Boolean),total=entries.reduce((n,r)=>n+r.bytes,0);
  if(total>48*1024**2)throw Error('��ѡ��Դ�ϼƳ��� 48MiB�����������');
  S.importing=true;let loaded=0;const bundle={signal};
  try{
   for(const [role,meta] of [['data',data],['model',model],['scaler',scaler]]){
    if(!meta)continue;
    status('���ڼ��أ�'+cleanName(meta.name));
    let blob=await FluxSDBridge.cachedResource(meta);
    if(blob&&await FluxSD.hashBlob(blob,signal)!==meta.sha256)blob=null;
    if(!blob){
     const current=await transport.catalog(signal,meta._catalog||'');
     const checked=current.resources.find(r=>r.id===meta.id);
     if(!checked||checked.sha256!==meta.sha256||checked.bytes!==meta.bytes||checked.path!==meta.path)throw Error('SD ����Դ�ѱ仯����ˢ��Ŀ¼�����ԡ�');
     blob=await transport.download(meta,current.generation,signal,(n)=>{el('sdProgress').value=(loaded+n)/total*100;status('���ڼ��أ�'+cleanName(meta.name)+'��'+Math.round((loaded+n)/total*100)+'%��');});
    }
    bundle[role]={meta,blob};loaded+=meta.bytes;el('sdProgress').value=loaded/total*100;
   }
   signal.throwIfAborted();status('���ڼ����Դ�����浽�������');el('sdProgress').removeAttribute('value');
   const result=await FluxSDBridge.importResources(bundle);
    S.catalog=await api('/api/catalog');
    if(S.taskController){await S.taskController.imported([{d:result.dataset,result}],result.model?'model':'data');renderLibrary();dialog.close();showTab('studio');toast('SD ��Դ�Ѽ���');return;}
    if(result.dataset){setDataView(result.dataset.kind);refreshDatasetGroups(result.dataset.dataset);renderDatasets(result.dataset.id);}
   if(result.model)syncSelection('resource',{model:result.model.id,collection:result.weight.collection,weight:result.weight.id});
   renderLibrary();saveWorkspace();status('��Դ�Ѽ��ء�������ӳ�䣬Ȼ��ʼ������');
   dialog.close();showTab(result.dataset?.kind==='raw'?'raw':'studio');toast('SD ��Դ�Ѽ���');
  }finally{S.importing=false;}
 });
 async function saveCurrent(signal){
   if(!S.run)throw Error('��ǰû�пɱ����Ԥ����');
   status('����׼�����������У��ֵ��');
   const blob=await FluxSDBridge.exportResult(S.run);
   let polling=true,pollBusy=false;const pollAbort=new AbortController();
   const timer=setInterval(async()=>{
    if(pollBusy||!polling)return;pollBusy=true;
    try{const state=await transport.state(pollAbort.signal);if(polling&&[3,4].includes(state.phase)&&state.total>0){
      el('sdProgress').value=state.bytes/state.total*100;status((state.phase===4?'����У��д����':'����д�� SD ��')+'��'+Math.round(state.bytes/state.total*100)+'%��');
    }}catch{}finally{pollBusy=false;}
   },1000);
   let result;
   try{result=await transport.save(blob,signal,(n,total)=>{
    el('sdProgress').value=n/total*100;status(n===total?'������ɣ����ڵȴ� SD ��д��У�顭':'���ڱ�������'+Math.round(n/total*100)+'%��');
   });
   }finally{polling=false;clearInterval(timer);pollAbort.abort();}
   el('sdSaved').textContent='�ѱ��棺'+result.path;el('sdSaveAgain').textContent='�ٴα���';
   status('�����д�벢ͨ��У�顣ȡ��ǰ���������� SD ������');
 }
 save.onclick=()=>{show('save');operation(async signal=>{if(await connectOnOpen(signal))await saveCurrent(signal);});};
 el('sdSaveAgain').onclick=()=>operation(saveCurrent);
};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
