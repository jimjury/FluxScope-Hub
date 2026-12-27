/* Browser project transfer reuses the original import validators and one IDB transaction. */
(() => {
 'use strict';
 const C=globalThis.FluxProjectsCore;
 const metadataKeys=['model_id','dataset_id','dataset','temperature','condition','kind','columns','rows','target','time','warmup','target_factor','sample_interval','format','column_units','experiment_id','task_profile','features'];
 const clone=v=>JSON.parse(JSON.stringify(v));
 const modelDeclaration=m=>Object.fromEntries(C.modelFields.filter(k=>m[k]!==undefined).map(k=>[k,clone(m[k])]));
 const metadata=row=>Object.fromEntries(metadataKeys.filter(k=>row[k]!==undefined).map(k=>[k,clone(row[k])]));
 const extension=path=>/\.flux\.json$/i.test(path)?'.flux.json':(/\.[A-Za-z0-9]{1,12}$/.exec(path)||['.bin'])[0].toLowerCase();
 const apiCall=async(path,body)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Flux-Token':S.token},body:JSON.stringify(body)}),value=await r.json();if(!r.ok)throw Error(value.error||'资源操作失败');return value;};
 async function selection(body){
  const check=FluxWorkflow.check(body,S.catalog);if(!check.compatible)throw Error(check.issues.map(i=>i.message).join('；'));
  const m=check.resources.model,w=check.resources.weight,d=check.resources.dataset;
  if(m.plugin_path||m.adapter&&m.adapter!=='builtin')throw Error('此模型需要专用适配器，请在电脑专业版保留其环境');
  const assets=[];
  for(const [role,row] of [['weight',w],['dataset',d]]){const blob=await FluxBrowserWorkflow.assetBlob(row.path),digest=await FluxSD.hashBlob(blob);if(row.sha256&&row.sha256!==digest)throw Error('资源已变化，请重新选择：'+row.name);assets.push({role,id:row.id,name:row.name,sha256:digest,bytes:blob.size,metadata:metadata(row),extension:role==='weight'?'.flux.json':extension(row.path)});}
  if(w.scaler){const blob=await FluxBrowserWorkflow.assetBlob(w.scaler),digest=await FluxSD.hashBlob(blob),id='scaler-'+digest;assets.push({role:'scaler',id,name:'原训练scaler.json',sha256:digest,bytes:blob.size,metadata:{},extension:'.json'});assets[0].metadata.scaler_id=id;}
  return {model:modelDeclaration(m),assets,bindings:FluxWorkflow.bindings(S.catalog,body)};
 }
 async function exportProject(project,options={}){
   const latest=await FluxBrowserWorkflow.projectStorage('get',project.id);
   if(latest.revision!==project.revision)throw Error('项目已被其他页面修改，请重新读取后导出');
   const assets=new Map(),manifest={format:'fluxscope.project.v1',name:project.name,source_revision:project.revision,admission_required:!!project.admission_required,models:clone(project.models||[]),plans:clone(project.plans||[]),assets:clone(project.assets||[]),configurations:clone(latest.documents||{})};
  for(const a of manifest.assets){
   options.signal?.throwIfAborted();let path;
   if(a.role==='scaler'){
    const owner=manifest.assets.find(w=>w.role==='weight'&&w.metadata?.scaler_id===a.id),weight=S.catalog.weights.find(w=>w.id===owner?.id);path=weight?.scaler;
   }else{
    const row=S.catalog[a.role==='weight'?'weights':'datasets'].find(v=>v.id===a.id);path=row?.path;
    if(a.role==='weight'){
     const actual=S.catalog.models.find(m=>m.id===row?.model_id),decl=manifest.models.find(m=>m.id===row?.model_id);
     if(!actual||!decl||FluxWorkflow.stable(modelDeclaration(actual))!==FluxWorkflow.stable(decl))throw Error('项目的原模型声明已变化，请核对后重新加入资源');
    }
   }
   if(!path)throw Error('原资源不可用：'+a.name);
   const blob=await FluxBrowserWorkflow.assetBlob(path);if(blob.size!==a.bytes||await FluxSD.hashBlob(blob,options.signal)!==a.sha256)throw Error('原资源摘要不符：'+a.name);assets.set(a.id,blob);
  }
  return C.capsule(manifest,assets,options);
 }
 function remapPlan(plan,ids,models){
  const p=clone(plan),b=p.body||p.request||{};
  if(b.model_id)b.model_id=models.get(b.model_id)||b.model_id;
  for(const k of ['weight_id','dataset_id'])if(b[k])b[k]=ids.get(b[k])||b[k];
  for(const k of ['weights','datasets'])if(p[k])p[k]=p[k].map(id=>ids.get(id)||id);
  for(const k of ['resources','bindings'])if(p[k])p[k]=p[k].map(r=>({...r,id:models.get(r.id)||ids.get(r.id)||r.id}));
  return p;
 }
 async function restore(packet,{signal,onProgress=()=>{}}={}){
  if(!globalThis.FluxBrowserWorkflow)throw Error('请在电脑服务入口恢复此项目');
  C.validateProject(packet.manifest);if(!/^[a-f0-9]{64}$/.test(packet.sha256))throw Error('请先检查项目包');
  const manifest=packet.manifest,ticket=FluxBrowserWorkflow.beginProjectImport(),staged=[],records=[],paths=new Map(),ids=new Map(),models=new Map();
  try{
   for(const [i,a] of manifest.assets.entries()){
    signal?.throwIfAborted();const blob=packet.assets.get(a.id);if(!blob||blob.size!==a.bytes||await FluxSD.hashBlob(blob,signal)!==a.sha256)throw Error('项目资源校验失败：'+a.name);
    let ext=a.extension||extension(a.name);if(ext!=='.flux.json'&&!/^\.[a-z0-9]{1,12}$/.test(ext))ext='.bin';
    if(a.role==='weight'&&!['.json','.flux.json'].includes(ext))throw Error('请在电脑专业版恢复此权重：'+a.name);
    const response=await fetch('/api/upload?name='+encodeURIComponent('asset-'+a.sha256+ext),{method:'POST',body:blob,headers:{'X-Flux-Token':S.token}}),uploaded=await response.json();if(!response.ok)throw Error(uploaded.error||'资源暂存失败');paths.set(a.id,uploaded.path);staged.push(uploaded.path);ids.set(a.id,'project/'+packet.sha256.slice(0,16)+'/'+i);onProgress({stage:'stage',asset:i+1,assets:manifest.assets.length});
   }
   for(const [i,m] of (manifest.models||[]).entries())models.set(m.id,'project/'+packet.sha256.slice(0,16)+'/model/'+i);
   const blobs=path=>{const asset=manifest.assets.find(a=>paths.get(a.id)===path);if(!asset)throw Error('项目资源依赖缺失');return {name:asset.name,blob:packet.assets.get(asset.id)};};
   for(const a of manifest.assets.filter(a=>a.role==='weight')){
    signal?.throwIfAborted();const original=(manifest.models||[]).find(m=>m.id===a.metadata.model_id);let value;
    try{value=JSON.parse((await packet.assets.get(a.id).text()).replace(/^\uFEFF/,''));}catch{throw Error('请在电脑专业版恢复此权重：'+a.name);}
    if(!['fluxscope.gru.fp32.v1','fluxscope.sohuda.fp32.v1'].includes(value.format))throw Error('项目包含需要电脑专业版的权重：'+a.name);
    await FluxBrowserWorkflow.validatePortableModel(value,signal);
    const specs=m=>m.outputs||[{id:'prediction',factor:m.output_factor??1,unit:m.output_unit||'',label:m.output_name||'预测值'}];
    if(FluxWorkflow.stable(value.features)!==FluxWorkflow.stable(original.features)||FluxWorkflow.stable(specs(value))!==FluxWorkflow.stable(specs(original)))throw Error('权重和原模型声明不符：'+a.name);
    const scalerPath=a.metadata?.scaler_id?paths.get(a.metadata.scaler_id):null;
    const checked=await apiCall('/api/import-model',{weight_path:paths.get(a.id),scaler_path:scalerPath,name:original.name,adapter:'builtin',architecture:value.format==='fluxscope.sohuda.fp32.v1'?'SOHUDA':'GRU',_sd_stage:true});
    const m={...checked.model,...clone(original),id:models.get(original.id),imported:true},w={...checked.weight,...clone(a.metadata),id:ids.get(a.id),model_id:m.id,name:a.name,path:paths.get(a.id),sha256:a.sha256,imported:true};
    delete w.scaler_id;
    const filePaths=[w.path,w.scaler].filter(Boolean);
    const files=[];for(const path of filePaths){let file;try{file=blobs(path)}catch{file={name:'原训练scaler.json',blob:await FluxBrowserWorkflow.assetBlob(path)}}files.push([path,file]);}
    records.push({id:w.id,model:m,weight:w,assets:files});
   }
   for(const a of manifest.assets.filter(a=>a.role==='dataset')){
    signal?.throwIfAborted();const path=paths.get(a.id),blob=packet.assets.get(a.id);let preview;
    if(/\.json$/i.test(path)){
     const value=JSON.parse((await blob.text()).replace(/^\uFEFF/,''));if(value.format==='fluxscope.experiment.v1'){FluxExperiment.validate(value);preview={columns:a.metadata.columns||[],rows:a.metadata.rows,numeric:{}};}
    }
    preview??=await apiCall('/api/preview',{data_path:path,format:a.metadata?.format||{}});
    const actualColumns=preview.columns;
    if(a.metadata?.columns&&FluxWorkflow.stable(a.metadata.columns)!==FluxWorkflow.stable(actualColumns))throw Error('项目数据列与原声明不符：'+a.name);
    const checked=await apiCall('/api/import-data',{path,name:a.name,kind:a.metadata?.kind||'raw',...preview,_sd_stage:true});
    const d={...checked.dataset,...clone(a.metadata),id:ids.get(a.id),name:a.name,path,sha256:a.sha256,imported:true};records.push({id:d.id,dataset:d,assets:[[path,{name:a.name,blob}]]});
   }
   const assets=manifest.assets.map(a=>{const metadata=clone(a.metadata||{});if(metadata.model_id)metadata.model_id=models.get(metadata.model_id);if(metadata.dataset_id)metadata.dataset_id=ids.get(metadata.dataset_id)||metadata.dataset_id;if(metadata.scaler_id)metadata.scaler_id=ids.get(metadata.scaler_id);return {...clone(a),id:ids.get(a.id),metadata};});
   const project={...clone(manifest),id:'PRJ_'+packet.sha256.slice(0,32),assets,models:(manifest.models||[]).map(m=>({...clone(m),id:models.get(m.id)})),plans:(manifest.plans||[]).map(p=>remapPlan(p,ids,models)),documents:Object.fromEntries(Object.entries(manifest.configurations||{}).map(([kind,items])=>[kind,items.map(item=>({...clone(item),revision:1,document:{...clone(item.document),...(kind==='admission'?{status:'pending',imported_validation:true}:{}),...(kind==='alias'?{weight_id:ids.get(item.document.weight_id)||item.document.weight_id}:{})}}))])),revision:1,created_at:Date.now()/1000,import_sha256:packet.sha256};
   return await FluxBrowserWorkflow.commitProject(ticket,records,project,signal);
  }finally{FluxBrowserWorkflow.endProjectImport(ticket,staged);}
 }
 globalThis.FluxProjectBrowser={selection,exportProject,restore,remapPlan,modelDeclaration,metadata};
})();
