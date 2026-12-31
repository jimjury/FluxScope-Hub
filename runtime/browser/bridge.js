/* Static Pages adapter: real computation runs in a Web Worker on this device. */
(()=>{
 'use strict';
 const nativeFetch=window.fetch.bind(window),base=new URL('.',location.href);
 const uploads=new Map(),jobs=new Map();let catalog,active=null,creating=false;

 function parseJSON(text){return JSON.parse(text.replace(/^\uFEFF/,''));}
 async function storedResource(record){
   const assets=await Promise.all(record.assets.map(async([path,stored])=>{
     if(!stored.blob)return [path,stored];
     return [path,{name:stored.name,type:stored.blob.type||'',bytes:await stored.blob.arrayBuffer()}];
   }));
   return {...record,assets};
 }

 const token='browser-session',id=()=>new Date().toISOString().replace(/[-:.TZ]/g,'')+'_'+Math.random().toString(36).slice(2,8);
 const json=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json; charset=utf-8'}});
 const db=new Promise((resolve,reject)=>{
   const req=indexedDB.open('FluxScope-browser',3);
   req.onupgradeneeded=event=>{
     if(!req.result.objectStoreNames.contains('runs'))req.result.createObjectStore('runs',{keyPath:'id'});
     if(!req.result.objectStoreNames.contains('resources'))req.result.createObjectStore('resources',{keyPath:'id'});
      if(!req.result.objectStoreNames.contains('projects'))req.result.createObjectStore('projects',{keyPath:'id'});
   };
   req.onsuccess=()=>{req.result.onversionchange=()=>req.result.close();resolve(req.result);};
   req.onerror=()=>reject(req.error);
   req.onblocked=()=>reject(new Error('请关闭其他旧版 FluxScope 标签页，再刷新以启用本机资源保存。'));
 });
 db.catch(()=>{});
 let storageIssue='',initializing;
 async function persisted(action,key,value,space='runs'){
   if(action==='put'&&space==='resources')value=await storedResource(value);
   const database=await db;return new Promise((resolve,reject)=>{
     const read=action==='get'||action==='all';
     const tx=database.transaction(space,read?'readonly':'readwrite'),store=tx.objectStore(space);
     const req=action==='get'?store.get(key):action==='all'?store.getAll():action==='put'?store.put(value):action==='add'?store.add(value):
       action==='clear'?store.clear():store.delete(key);
     tx.oncomplete=()=>resolve(req.result);
     tx.onabort=tx.onerror=()=>reject(tx.error||req.error||new Error('浏览器存储失败'));
   });
 }
 function restoreResource(record){
   for(const [path,stored] of record.assets)uploads.set(path,stored.bytes instanceof ArrayBuffer?{name:stored.name,blob:new Blob([stored.bytes],{type:stored.type||''})}:stored);
   if(record.dataset&&!catalog.datasets.some(d=>d.id===record.dataset.id))catalog.datasets.push(record.dataset);
   if(record.model&&!catalog.models.some(m=>m.id===record.model.id))catalog.models.push(record.model);
   if(record.weight&&!catalog.weights.some(w=>w.id===record.weight.id))catalog.weights.push(record.weight);
 }
 function resourceRecord(record,paths){
   return {...record,assets:[...new Set(paths.filter(Boolean))].map(path=>{if(!uploads.has(path))throw Error('找不到待登记资源');return [path,uploads.get(path)];})};
 }
 async function saveResource(record,paths){
   record.assets=[...new Set(paths.filter(Boolean))].map(path=>{
     if(!uploads.has(path))throw Error('找不到待登记文件，请重新选择。');
     return [path,uploads.get(path)];
   });
   try{await persisted('put',null,record,'resources');}
   catch(e){throw Error(e?.name==='QuotaExceededError'?'浏览器空间不足，未登记。请释放空间或使用本地版。':
     '浏览器未能保存此资源：'+(e?.message||'请检查站点存储设置'));}
   restoreResource(record);
 }
 function initialize(){
   return initializing??=(async()=>{
     const response=await nativeFetch(new URL('catalog.json',base));if(!response.ok)throw Error('无法加载网页资源目录');
     catalog=await response.json();
     try{for(const r of await persisted('all',null,null,'resources'))restoreResource(r);}
     catch(e){storageIssue=e?.message||'浏览器未启用本机存储';}
     return catalog;
   })();
 }
 async function asset(path){
   if(uploads.has(path)){const file=uploads.get(path);return file.text??await file.blob.text();}
   if(typeof path!=='string'||path.startsWith('library/imported/'))throw Error('找不到浏览器中的此资源，请重新登记。');
   const response=await nativeFetch(new URL(path,base));if(!response.ok)throw Error('资源不存在：'+path);
   return response.text();
 }
  async function assetBlob(path){
    if(uploads.has(path)){const file=uploads.get(path);return file.blob||new Blob([file.text]);}
    if(typeof path!=='string'||path.startsWith('library/imported/'))throw Error('找不到浏览器中的此资源，请重新登记。');
    const response=await nativeFetch(new URL(path,base));if(!response.ok)throw Error('资源不存在：'+path);return response.blob();
  }
 function numericCell(value){
   if(typeof value==='number')return Number.isFinite(value)?value:NaN;
   if(typeof value!=='string'||!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?$/.test(value.trim()))return NaN;
   const n=Number(value);
   return Number.isFinite(n)?n:NaN;
 }
 function parse(text,name='data.csv',limit=Infinity){
   if(/\.jsonl$|\.ndjson$/i.test(name))return text.trim().split(/\r?\n/).filter(Boolean).map(l=>JSON.parse(l));
   if(/\.json$/i.test(name)){
     let v=JSON.parse(text);if(Array.isArray(v?.data))v=v.data;
     if(Array.isArray(v))return v;
     const keys=Object.keys(v??{}), n=v?.[keys[0]]?.length;
     if(!keys.length||keys.some(k=>!Array.isArray(v[k])||v[k].length!==n))throw Error('JSON列必须是等长数组');
     return Array.from({length:n},(_,i)=>Object.fromEntries(keys.map(k=>[k,v[k][i]])));
   }
   const delimiter=/\.tsv$/i.test(name)?'\t':(text.split(/\r?\n/,1)[0].includes(';')?';':',');
   const records=[];let row=[],cell='',quoted=false;
   for(let i=0;i<text.length;i++){
     const c=text[i];
     if(c==='"'){if(quoted&&text[i+1]==='"'){cell+='"';i++;}else quoted=!quoted;}
     else if(c===delimiter&&!quoted){row.push(cell);cell='';}
     else if((c==='\n'||c==='\r')&&!quoted){if(c==='\r'&&text[i+1]==='\n')i++;row.push(cell);if(row.length>1||row.some(v=>v.trim()))records.push(row);if(records.length>limit+1)throw Error('SD 数据超过 100000 行，请按独立序列分文件');row=[];cell='';}
     else cell+=c;
   }
   if(quoted)throw Error('CSV引号未闭合');
   if(cell.trim()||row.length){row.push(cell);records.push(row);if(records.length>limit+1)throw Error('SD 数据超过 100000 行，请按独立序列分文件');}
   const headers=(records.shift()||[]).map(s=>s.replace(/^\uFEFF/,'').trim());
   if(!headers.length||new Set(headers).size!==headers.length)throw Error('表头为空或重复');
   return records.map((r,i)=>{if(r.length!==headers.length)throw Error('第'+(i+2)+'行列数与表头不一致');return Object.fromEntries(headers.map((h,j)=>[h,r[j].trim()]));});
 }
 function parquetRows(blob){
   return new Promise((resolve,reject)=>{
     if(!blob)throw Error('找不到 Parquet 原文件，请重新选择。');
     const worker=new Worker(new URL('parquet-worker.js',base),{type:'module'});
     const done=(error,rows)=>{
       clearTimeout(timer);worker.terminate();
       if(error)reject(Error(error));else resolve(rows);
     };
     const timer=setTimeout(()=>done('读取 Parquet 超时，请分批或使用本地版。'),90000);
     worker.onmessage=({data})=>done(data.error,data.rows);
     worker.onerror=event=>{event.preventDefault();done('无法启动 Parquet 读取器，请刷新后重试。');};
     try{worker.postMessage(blob);}catch(error){done(error.message);}
   });
 }
 async function table(path){
   if(!/\.(csv|tsv|txt|json|jsonl|ndjson|parquet)$/i.test(path))throw Error('在线版支持 CSV、TSV、JSON/JSONL、Parquet；Excel 等请使用本地版。');
   const rows=/\.parquet$/i.test(path)?await parquetRows(uploads.get(path)?.blob):parse(await asset(path),path);
   if(!rows.length)throw Error('数据为空');
   const invalid=rows.findIndex(row=>!row||typeof row!=='object'||Array.isArray(row));
   if(invalid>=0)throw Error('第'+(invalid+1)+'条数据不是有效的数据记录');
   return rows;
 }
 function savedAt(job){const value=job.imported_at||job.manifest?.created_at;return typeof value==='number'?value*1000:Date.parse(value)||0;}
 function trimJobs(){const saved=[...jobs.values()].filter(j=>j.durable&&!j.worker&&['completed','stopped','failed','interrupted'].includes(j.status)).sort((a,b)=>savedAt(a)-savedAt(b));while(jobs.size>8&&saved.length)jobs.delete(saved.shift().id);}
 async function getJob(runId){
   const j=jobs.get(runId)||await persisted('get',runId);
   if(!j)throw Error('运行记录不存在');if(!jobs.has(runId)&&!['completed','stopped','failed','interrupted'].includes(j.status)){j.status='interrupted';j.summary={status:'interrupted',processed:j.points?.length||0,scored:0};await persisted('put',null,j);}return j;
 }
 function csv(job){
   const cols=['row','time','prediction','truth','error','is_scored','inference_ms'].map(k=>[k,p=>p[k]]);
   if(job.request?.model?.task_profile?.id==='soh')for(const k of ['group','sample_key','display_row'])cols.push([k,p=>p[k]]);
   if(job.request?.axis_column)cols.push(['axis_x',p=>p.axis_x]);
   for(const spec of job.request?.model?.outputs||[]){
     for(const field of ['prediction','truth','error','is_scored'])cols.push(['output.'+spec.id+'.'+field,p=>p.outputs?.[spec.id]?.[field]]);
   }
   for(const [i,name] of (job.request?.model?.features||[]).entries())cols.push(['input.'+(i+1)+'.'+name,p=>p.features?.[i]]);
   const cell=v=>{const s=String(v??'');return /[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;};
   if(job.display_sample)cols.push(['display_sample_stride',()=>job.display_sample.stride],['full_rows',()=>job.display_sample.total]);
   return '\uFEFF'+cols.map(([name])=>cell(name)).join(',')+'\n'+job.points.map(p=>cols.map(([,get])=>cell(get(p))).join(',')).join('\n');
 }
 async function route(path,options){
   await initialize();const u=new URL(path,location.href),body=options?.body?JSON.parse(options.body):{};
   const action=u.pathname.slice(u.pathname.indexOf('/api/'));
   if(action==='/api/bootstrap')return json({token,version:catalog.version,catalog,capabilities:{workflow:1},
     envs:[{path:'browser',name:'本机浏览器 · CPU',current:true}],settings:{python:'browser'},storage_warning:storageIssue,root:'GitHub Pages · 浏览器本地计算'});
   if(action==='/api/catalog')return json(catalog);
   if(action==='/api/demo'){
     const demo={raw:'example-raw',processed:'example-processed',model:'example-model',weight:'example-weights'};
     if(!catalog.models.some(m=>m.id===demo.model)){
       const raw='demo/raw.csv',prepared='demo/processed.csv',modelPath='demo/model.flux.json';
       const [observed,input,spec]=await Promise.all([table(raw),table(prepared),asset(modelPath).then(parseJSON)]);
       const sample=(id,name,kind,path,rows)=>({id,name,dataset:'demo',dataset_name:'示例数据',
         kind,path,rows:rows.length,columns:Object.keys(rows[0]),time:'time',temperature:'',condition:'',warmup:0});
       catalog.datasets.push(sample(demo.raw,'示例 · 原始观测','raw',raw,observed),
         sample(demo.processed,'示例 · 处理数据','normalized',prepared,input));
       catalog.models.push({id:demo.model,name:'示例 · 目标预测',architecture:'GRU',adapter:'builtin',
         features:spec.features,outputs:spec.outputs});
       catalog.weights.push({id:demo.weight,model_id:demo.model,name:'示例权重',collection:'示例模型',
         dataset:'demo',condition:'',temperature:'',warmup:0,path:modelPath});
     }
     return json(demo);
   }
   if(action==='/api/demo-close'){
     if(active)throw Error('请先结束当前运行');
     catalog.models=catalog.models.filter(m=>m.id!=='example-model');
     catalog.weights=catalog.weights.filter(w=>w.dataset!=='demo');
     catalog.datasets=catalog.datasets.filter(d=>d.dataset!=='demo');
     return json({ok:true});
   }
   if(action==='/api/clear-resources'){
     if(active)throw Error('请先结束当前运行');
     await persisted('clear',null,null,'resources');
     catalog.datasets=catalog.datasets.filter(d=>!d.imported);
     catalog.models=catalog.models.filter(m=>!m.imported);
     catalog.weights=catalog.weights.filter(w=>!w.imported);
     uploads.clear();
     return json({ok:true});
   }
   if(action==='/api/envs')return json({envs:[{path:'browser',name:'浏览器 CPU',current:true}]});
   if(action==='/api/probe')return json({python:'browser',version:'浏览器模式',cuda:false,packages:{GRU:'内置JavaScript / Web Worker'}});
   if(action==='/api/preview'){
     const rows=await table(body.data_path),keys=new Set(),numeric=Object.create(null);
     for(const row of rows)for(const key of Object.keys(row))keys.add(key);
     const columns=[...keys];
     if(body.chart_preview===true){
       const shown=Math.min(rows.length,2000,Math.max(1,Math.floor(120000/Math.max(1,columns.length))));
       const names=[],values=[];
       for(const c of columns){
         const series=[];let numeric=false;
         for(let i=0;i<rows.length;i++){
           const v=numericCell(Object.hasOwn(rows[i],c)?rows[i][c]:undefined),finite=Number.isFinite(v);
           numeric ||= finite;
           if(i<shown)series.push(finite?v:null);
         }
         if(numeric){names.push(c);values.push(series);}
       }
       return json({rows:rows.length,shown,columns:names,values});
     }
     for(const c of columns){const a=rows.map(r=>r[c]).map(numericCell).filter(Number.isFinite);
       numeric[c]={numeric_rows:a.length,missing_rows:rows.length-a.length,min:a.length?a.reduce((x,y)=>Math.min(x,y),Infinity):null,max:a.length?a.reduce((x,y)=>Math.max(x,y),-Infinity):null};}
     return json({rows:rows.length,columns,sample:rows.slice(0,6),numeric});
   }
   if(action==='/api/import-data'){
      if(creating&&!body._sd_stage)throw Error('请先完成当前资源操作');
     const d={id:'custom/'+id(),name:body.name,dataset:'custom',temperature:'',condition:'',kind:body.kind,path:body.path,
       columns:body.columns,rows:body.rows,numeric:body.numeric||{},target:'',target_factor:1,
       time:body.columns.includes('Step_Runtime_sec')?'Step_Runtime_sec':'',imported:true,warmup:0};
      if(/\.json$/i.test(d.path)){
        const packet=parseJSON(await asset(d.path));
        if(packet?.format==='fluxscope.experiment.v1'){
          d.task_profile=packet.task_profile;d.experiment_id=packet.experiment_id;d.target='SOH';d.target_factor=100;d.time='';d.warmup=0;
        }
      }
      if(body._sd_stage)return json({dataset:d,paths:[d.path]});
     await saveResource({id:d.id,dataset:d},[d.path]);return json(d);
   }
    if(action==='/api/data-quality'){
      const d=catalog.datasets.find(d=>d.id===body.dataset_id),m=catalog.models.find(m=>m.id===body.model_id);
      if(!d||!m)throw Error('请选择已登记的数据和模型');
      let rows=await table(d.path);if(m.task_profile?.id==='soh'){const packet=parseJSON(await asset(d.path));FluxExperiment.validate(packet);rows=FluxExperiment.select(packet,body.group_selection).rows}
      const columns={};let issues=0;
      for(const feature of m.features){const name=body.mapping?.[feature]||feature;let count=0,min=Infinity,max=-Infinity;for(const row of rows){const v=numericCell(row[name]);if(Number.isFinite(v)){count++;min=Math.min(min,v);max=Math.max(max,v)}}const invalid=rows.length-count;columns[name]={numeric:count,invalid,min:count?min:null,max:count?max:null};if(invalid)issues++}
      let time_disorder=0;if(body.time_column){let previous=null,bad=false;for(const row of rows){const v=numericCell(row[body.time_column]);if(!Number.isFinite(v)){bad=true;continue}if(previous!==null&&v<previous)time_disorder++;previous=v}if(bad||time_disorder)issues++}
      const unit_mismatches=[];for(const [feature,unit] of Object.entries(m.feature_units||{})){const column=body.mapping?.[feature]||feature,actual=d.column_units?.[column];if(actual!=null&&String(actual).trim()!==String(unit).trim())unit_mismatches.push({feature,expected:unit,actual})}
      return json({rows:rows.length,columns,issues:issues+unit_mismatches.length,time_disorder,unit_mismatches});
    }
   if(action==='/api/import-model'){
      if(creating&&!body._sd_stage)throw Error('请先完成当前资源操作');
      if(body.adapter!=='builtin'||!['GRU','SOHUDA'].includes(body.architecture))throw Error('请选择已支持的浏览器模型；其他模型请使用兼容执行端');
     const value=parseJSON(await asset(body.weight_path));
      const sohuda=value.format==='fluxscope.sohuda.fp32.v1';
      if(!['fluxscope.gru.fp32.v1','fluxscope.sohuda.fp32.v1'].includes(value.format))throw Error('请选择兼容的.flux.json文件，不能直接运行.pt文件');
     const features=value.features;
      if(!Array.isArray(features)||!features.length||features.some(f=>typeof f!=='string'||!f.trim())||new Set(features).size!==features.length||(!sohuda&&value.tensors?.['proj.0.weight']?.shape?.[1]!==features.length))
       throw Error('权重声明的输入特征与模型维度不一致');
      const width=value.tensors?.[sohuda?'regressor.3.bias':'head.3.bias']?.shape?.[0],explicit=Object.hasOwn(value,'outputs');
      if(width!==(explicit?value.outputs?.length:1)||value.tensors?.[sohuda?'regressor.3.weight':'head.3.weight']?.shape?.[0]!==width||!Number.isInteger(width)||width<1)
       throw Error('输出维度与模型声明不一致');
     if(explicit){
       const ids=new Set();
       if(!Array.isArray(value.outputs)||value.outputs.some(o=>{
         if(typeof o?.id!=='string'||!/^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$/.test(o.id)||ids.has(o.id))return true;
         ids.add(o.id);
         return (o.label!=null&&(typeof o.label!=='string'||!o.label.trim()))||(o.unit!=null&&typeof o.unit!=='string')||!Number.isFinite(numericCell(o.factor??1))||numericCell(o.factor??1)===0;
       }))throw Error('输出声明格式无效');
     }
     const fileName=uploads.get(body.weight_path)?.name||'导入模型';
      const m={id:'custom_'+id(),name:body.name||fileName.replace(/(?:\.flux)?\.json$/i,''),architecture:sohuda?'SOHUDA':'GRU',adapter:'builtin',
       features,output_name:value.output_name,output_factor:value.output_factor,output_unit:value.output_unit,
        ...(explicit?{outputs:value.outputs}:{}),...(value.task_profile?{task_profile:value.task_profile}:{}),imported:true};
     const scalerPath='library/imported/'+id()+'/scaler.json';
     if(value.scaler&&!body.scaler_path)uploads.set(scalerPath,{text:JSON.stringify(value.scaler)});
     const w={id:'weight_'+id(),model_id:m.id,name:fileName,collection:'用户导入',path:body.weight_path,dataset:'custom',
        temperature:'',condition:'',warmup:value.warmup||0,scaler:body.scaler_path||(value.scaler?scalerPath:null),imported:true,
        ...(value.experiment_id?{experiment_id:value.experiment_id}:{})};
     if(body._sd_stage)return json({model:m,weight:w,paths:[w.path,w.scaler]});
     await saveResource({id:w.id,model:m,weight:w},[w.path,w.scaler]);return json({model:m,weight:w});
   }
   if(action==='/api/archive-weight'){
     if(active)throw Error('请先结束当前运行');
     const record=await persisted('get',body.id,null,'resources');
     if(!record?.weight?.imported)throw Error('只能移除自己的模型和权重');
     await persisted('delete',body.id,null,'resources');
     catalog.weights=catalog.weights.filter(w=>w.id!==body.id);
     catalog.models=catalog.models.filter(m=>m.id!==record.model.id||catalog.weights.some(w=>w.model_id===m.id));
     return json({files_preserved:false});
   }
    if(action==='/api/experiment-context'){
      if(body.run_id){const job=await getJob(body.run_id);if(job.experiment_context)return json(job.experiment_context);}
      const d=catalog.datasets.find(d=>d.id===body.dataset_id);
      if(!d)throw Error('请选择已登记的实验数据');
      const packet=parseJSON(await asset(d.path));
      FluxExperiment.validate(packet);return json(packet);
    }
    if(action==='/api/workflow/check'){
      const checked=FluxWorkflow.check(body,catalog);if(!checked.compatible)throw Error(checked.issues.map(i=>i.message).join('；'));
      const resources=FluxWorkflow.bindings(catalog,body);
      for(const [role,resource] of Object.entries(checked.resources)){
       if(resource?.path){const blob=await assetBlob(resource.path);resources.find(r=>r.role===role).sha256=await FluxSD.hashBlob(blob);}
      }return json({compatible:true,resources});
    }
    if(action==='/api/workflow/import-result'){
      const job=FluxWorkflow.publicRecord(FluxWorkflow.validateRecord(body.record)),existing=jobs.get(job.id)||await persisted('get',job.id);if(existing){if(JSON.stringify(FluxWorkflow.publicRecord(existing))===JSON.stringify(FluxWorkflow.publicRecord(job)))return json({id:job.id});throw Error('此运行档案已存在且内容不同');}job.request.imported_result=true;
      job.status=['completed','stopped','failed','interrupted'].includes(job.status)?job.status:'interrupted';
      job.imported_at=new Date().toISOString();await persisted('put',null,job);job.durable=true;jobs.set(job.id,job);trimJobs();return json({id:job.id});
    }
    if(action==='/api/submission'){
      const sid=u.searchParams.get('id');if(!/^[a-f0-9]{32}$/.test(sid||''))throw Error('提交编号无效');
      const job=jobs.get('RUN_submission_'+sid)||await persisted('get','RUN_submission_'+sid);return json(job?{found:true,id:job.id,status:job.status}:{found:false});
    }
    if(action==='/api/start'){
      if(body.submission_id){if(!/^[a-f0-9]{32}$/.test(body.submission_id))throw Error('提交编号无效');const existing=jobs.get('RUN_submission_'+body.submission_id)||await persisted('get','RUN_submission_'+body.submission_id);if(existing){if(existing.workflow_intent!==FluxWorkflow.stable(FluxWorkflow.request(body)))throw Error('提交编号对应其他配置');return json({id:existing.id,status:existing.status});}}

     if(body.project_ref&&window.FluxProjectUI)Object.assign(body,await FluxProjectUI.validateRun(body));
     if(active||creating)throw Error('请先结束当前运行');if([...jobs.values()].some(j=>j.storage_warning&&!j.durable))throw Error('请先导出未保存的运行结果，释放浏览器空间后刷新页面');creating=true;try{
     const m=catalog.models.find(m=>m.id===body.model_id),w=catalog.weights.find(w=>w.id===body.weight_id),d=catalog.datasets.find(d=>d.id===body.dataset_id);
     if(!m||!w||!d||m.id!==w.model_id)throw Error('模型、权重和数据不兼容');
     if((m.imported||w.imported)&&!body.trusted_model)throw Error('请确认信任导入模型');
      const model=JSON.parse(await asset(w.path));let data=await table(d.path),experiment=null,experimentContext=null;
      if(m.task_profile?.id==='soh'){
         if(!w.experiment_id||w.experiment_id!==d.experiment_id)throw Error('请选择同一实验的数据与权重');
        const packet=parseJSON(await asset(d.path));FluxExperiment.validate(packet);
        const selected=FluxExperiment.select(packet,body.group_selection);data=selected.rows;experiment=packet.task_profile;experimentContext=packet;
         if(JSON.stringify(m.features)!==JSON.stringify(packet.features)||body.mapping&&Object.keys(body.mapping).length||body.time_column||body.scaler_path||body.warmup!==0||body.input_kind!=='normalized'||body.max_points!=null&&body.max_points<data.length)throw Error('请保留原实验输入、归一化和完整测试点');
      }
     const scaler=body.input_kind==='raw'&&body.scaler_path?JSON.parse(await asset(body.scaler_path)):null;
     const runId=body.submission_id?'RUN_submission_'+body.submission_id:'RUN_'+id(),job={id:runId,status:'loading',points:[],runtime:{},summary:null,request:{...body,model:m,source:{dataset:d.source||null,weight:w.source||null}},control:{speed:body.speed,paused:false,stop:false}};
     if(experimentContext)job.experiment_context=experimentContext;
      job.workflow_intent=FluxWorkflow.stable(FluxWorkflow.request(body));job.manifest={format:'fluxscope.run.v1',run_id:runId,submission_id:body.submission_id,plan:body.plan_ref,batch:body.batch_ref,resources:body.resource_bindings||FluxWorkflow.bindings(catalog,body),execution:FluxWorkflow.request(body),created_at:new Date().toISOString(),engine:await FluxWorkflowUI.engineIdentity(),project:body.project_ref,alias:body.weight_alias_ref,validation:body.admission_ref,purpose:body.validation_only?'reference_validation':'prediction'};
       if(body.resource_bindings){const current=(await route('/api/workflow/check',{body:JSON.stringify(body)}));const checked=await current.json();FluxWorkflow.verifyBindings(body.resource_bindings,checked.resources);}
       if(body.project_ref&&window.FluxProjectUI)await FluxProjectUI.validateRun(body);
        try{await persisted('add',null,{...job,status:'interrupted'});}catch(error){if(error?.name==='ConstraintError'&&body.submission_id){const other=await persisted('get',runId);if(other?.workflow_intent===job.workflow_intent)return json({id:other.id,status:other.status});}throw error;}jobs.set(runId,job);active=runId;
     const worker=new Worker(new URL('gru-worker.js',base));job.worker=worker;
     worker.onmessage=e=>{
       const msg=e.data;
       if(msg.type==='runtime'){job.runtime=msg.runtime;job.status=job.control.stop?'stopping':job.control.paused?'paused':'running';}
       if(msg.type==='points'){job.points.push(...msg.points);if(job.points.length%512<msg.points.length&&!job.saving){job.saving=true;const saved={...job,status:'interrupted'};delete saved.worker;delete saved.saving;persisted('put',null,saved).catch(()=>{job.storage_warning='浏览器未能保存中间结果，请在关闭前导出';}).finally(()=>job.saving=false);}}
       if(msg.type==='summary'){job.summary=msg.summary;finish(msg.summary.status);}
       if(msg.type==='error'){job.failure={error:msg.error};finish('failed');}
     };
     worker.onerror=e=>{job.failure={error:e.message||'浏览器推理线程失败'};finish('failed');};
     async function finish(status){
       worker.terminate();delete job.worker;job.status='finalizing';
       if(m.id!=='example-model'){
         try{await persisted('put',null,{...job,status});job.durable=true;}
         catch(error){job.storage_warning='浏览器未能保存运行档案。请在关闭页面前导出结果。';}
       }
       job.status=status;active=null;trimJobs();
     }
      worker.postMessage({type:'start',request:{...body,data,model,scaler,experiment}});
     return json({id:runId,status:'loading'});
     }finally{creating=false;}
   }
   if(action==='/api/events'){
     const j=await getJob(u.searchParams.get('id')),offset=Number(u.searchParams.get('offset')||0),points=j.points.slice(offset,offset+2048);
     return json({points,offset:offset+points.length,more:offset+points.length<j.points.length,status:j.status,
       runtime:j.runtime,summary:j.summary,failure:j.failure,storage_warning:j.storage_warning});
   }
   if(action==='/api/control'){
     const j=await getJob(body.id);
     if(active!==body.id||!j.worker||j.control.stop)throw Error('此运行已结束，不能继续。');
     const control={...j.control};
     if(body.speed!=null)control.speed=body.speed;
     if(body.paused!=null)control.paused=!!body.paused;
     if(body.stop){control.stop=true;control.paused=false;}
     j.control=control;j.worker.postMessage({type:'control',control});
     j.status=control.stop?'stopping':control.paused?'paused':'running';
     return json(control);
   }
   if(action==='/api/run')return json(await getJob(u.searchParams.get('id')));
   if(action==='/api/history'){
     const saved=await persisted('all').catch(()=>[]);const combined=new Map(saved.map(j=>[j.id,j]));for(const [k,j] of jobs)combined.set(k,j);
     return json([...combined.values()].filter(j=>j.id.startsWith('RUN_')&&j.request.model.id!=='example-model').sort((a,b)=>savedAt(b)-savedAt(a)||b.id.localeCompare(a.id)).map(j=>({id:j.id,status:j.status,summary:j.summary,model:j.request.model.name,dataset_id:j.request.dataset_id,remote_source:j.remote_source||null,display_sample:j.display_sample||null,task_profile:j.request.model.task_profile})));
   }
   if(action==='/api/delete-run'){
     if(active===body.id)throw Error('请先结束推理');
     const job=await getJob(body.id);
     if(job.remote_source){await persisted('delete',body.id);jobs.delete(body.id);return json({deleted:body.id,recoverable:false,scope:'local browser only'});}
     const trash=await persisted('get','trash')||{id:'trash',records:[]};
     trash.records.push(job);await persisted('put',null,trash);jobs.delete(body.id);await persisted('delete',body.id);
     return json({deleted:body.id,recoverable:true,archive:'浏览器IndexedDB回收记录'});
   }
   if(action==='/api/download'){
     const p=u.searchParams.get('path'),runId=p.split('/')[1],j=await getJob(runId),name=p.split('/').pop();
     if(name==='predictions.csv')return new Response(csv(j),{headers:{'Content-Type':'text/csv'}});
     if(name==='summary.json')return json(j.summary);
     return new Response('<!doctype html><meta charset="utf-8"><title>FluxScope browser report</title><h1>FluxScope · '+(j.remote_source?'云端推理':'浏览器推理')+'</h1><pre>'+JSON.stringify(j.summary,null,2).replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</pre>',{headers:{'Content-Type':'text/html; charset=utf-8'}});
   }
   if(action==='/api/package')throw Error('在线版无需打包；请从GitHub Releases下载本地版');
   return json({error:'在线版不支持此本地接口'},400);
 }

 // SD imports validate in isolation, then commit all selected resources in one IndexedDB transaction.
 // These methods remain local browser APIs; device I/O uses absolute URLs and nativeFetch.
 let projectImportTicket=null;
 async function projectStorage(action,key,value){
  const database=await db,read=['list','get'].includes(action);
  return new Promise((resolve,reject)=>{
   const tx=database.transaction('projects',read?'readonly':'readwrite'),store=tx.objectStore('projects');let result,failure;
   const rejectWith=message=>{failure=Error(message);tx.abort();};
   const request=action==='list'?store.getAll():store.get(key);
   request.onsuccess=()=>{
    const old=request.result;
    if(action==='list'){result=old.sort((a,b)=>b.created_at-a.created_at);return;}
    if(action==='get'){if(!old)rejectWith('项目不存在');else result=old;return;}
    if(action==='create'){
     if(old){rejectWith('项目身份已存在');return;}
     const count=store.count();count.onsuccess=()=>{if(count.result>=200){rejectWith('最多保存200个项目');return;}const doc={format:'fluxscope.project.v1',id:key,name:value.name,assets:[],models:[],plans:[],documents:{},revision:1,created_at:Date.now()/1000};try{FluxProjectsCore.validateProject(doc,false);store.add(doc);result=doc}catch(e){rejectWith(e.message)}};return;
    }
    if(!old){rejectWith('项目不存在');return;}
    if(action==='update'){
     if(old.revision!==value.revision){rejectWith('项目已被其他页面修改，请重新读取');return;}
     try{FluxProjectsCore.validateProject(value.document,false);result={...value.document,id:key,revision:old.revision+1,created_at:old.created_at,documents:old.documents||{}};store.put(result);}catch(e){rejectWith(e.message)}return;
    }
    rejectWith('不支持此项目操作');
   };
   tx.oncomplete=()=>resolve(result);tx.onabort=tx.onerror=()=>reject(failure||tx.error||request.error||Error('浏览器未保存项目'));
  });
 }
 async function projectDocuments(project,kind,value){
  if(!['label','layout','health','instrument','admission','alias'].includes(kind))throw Error('项目配置类型无效');
  const database=await db;
  return new Promise((resolve,reject)=>{
   const tx=database.transaction('projects',value?'readwrite':'readonly'),store=tx.objectStore('projects'),req=store.get(project);let result,failure;
   const abort=message=>{failure=Error(message);tx.abort();};
   req.onsuccess=()=>{const row=req.result;if(!row){abort('项目不存在');return;}const docs=row.documents||{},items=docs[kind]||[];
    if(!value){result=items;return;}
    const at=items.findIndex(v=>v.id===value.id),old=items[at];if((old?.revision||0)!==value.revision){abort('此配置已被其他页面修改，请重新读取');return;}
    if(at<0&&Object.values(docs).reduce((n,a)=>n+a.length,0)>=5000){abort('项目配置已达5000项，请导出后另建项目');return;}
    try{FluxProjectsCore.dataOnly(value.document);if(kind==='label')FluxProjectsCore.validateLabel(value.document);}catch(e){abort(e.message);return;}
    result={id:value.id,revision:value.revision+1,document:structuredClone(value.document)};if(at<0)items.push(result);else items[at]=result;docs[kind]=items;store.put({...row,documents:docs});
   };
   tx.oncomplete=()=>resolve(result);tx.onabort=tx.onerror=()=>reject(failure||tx.error||req.error||Error('浏览器未保存项目配置'));
  });
 }
 function beginProjectImport(){if(active||creating||projectImportTicket)throw Error('请先结束当前任务或资源操作');creating=true;projectImportTicket={};return projectImportTicket;}
 function endProjectImport(ticket,paths=[]){if(ticket!==projectImportTicket)return;const retained=new Set([...catalog.datasets.map(d=>d.path),...catalog.weights.flatMap(w=>[w.path,w.scaler])]);for(const path of paths)if(!retained.has(path))uploads.delete(path);projectImportTicket=null;creating=false;}
 async function commitProject(ticket,records,project,signal){
  if(ticket!==projectImportTicket||!creating||active)throw Error('项目导入上下文已变化');
  FluxProjectsCore.validateProject(project,false);signal?.throwIfAborted();
  const prepared=await Promise.all(records.map(storedResource));signal?.throwIfAborted();const database=await db;
  let result=project,existing=false;
  await new Promise((resolve,reject)=>{
   const tx=database.transaction(['resources','projects'],'readwrite'),resources=tx.objectStore('resources'),projects=tx.objectStore('projects'),read=projects.get(project.id);let failure;
   const abort=()=>{failure=signal?.reason||new DOMException('已取消','AbortError');try{tx.abort()}catch{}};
   signal?.addEventListener('abort',abort,{once:true});
   read.onsuccess=()=>{try{const previous=read.result;if(previous){if(previous.import_sha256!==project.import_sha256)throw Error('项目身份冲突');result=previous;existing=true;return;}for(const record of prepared)resources.put(record);projects.add(project);}catch(e){failure=e;tx.abort();}};
   tx.oncomplete=()=>{signal?.removeEventListener('abort',abort);resolve()};tx.onabort=tx.onerror=()=>{signal?.removeEventListener('abort',abort);reject(failure||tx.error||read.error||Error('项目资源未保存'))};
   if(signal?.aborted)abort();
  });
  if(!existing)for(const record of records)restoreResource(record);
  return {project:result,catalog};
 }
 async function validatePortableModel(value,signal){
  signal?.throwIfAborted();
  await new Promise((resolve,reject)=>{
   const worker=new Worker(new URL('gru-worker.js',base)),timer=setTimeout(()=>done(Error('模型检查超时')),30000);
   const abort=()=>done(signal.reason||new DOMException('已取消','AbortError'));
   function done(error){clearTimeout(timer);signal?.removeEventListener('abort',abort);worker.terminate();error?reject(error):resolve();}
   signal?.addEventListener('abort',abort,{once:true});worker.onmessage=({data})=>{if(data.type==='validated')done();else if(data.type==='error')done(Error(data.error))};worker.onerror=()=>done(Error('无法检查模型，请刷新后重试'));worker.postMessage({type:'validate',model:value});if(signal?.aborted)abort();
  });
 }
 window.FluxBrowserWorkflow={asset,assetBlob,projectStorage,projectDocuments,beginProjectImport,endProjectImport,commitProject,validatePortableModel};
 window.FluxSDBridge={
   async cachedResource(meta){await initialize();return uploads.get('library/imported/sd/'+meta.sha256+'/'+meta.path.split('/').pop())?.blob||null;},
   async importResources(bundle){
     await initialize();if(active)throw Error('请先结束当前推理');
     const added=[],records=[];let selected={};
     const call=async(action,body)=>{const r=await route(action,{method:'POST',body:JSON.stringify(body)});const v=await r.json();if(!r.ok)throw Error(v.error||'资源校验失败');return v;};
     const put=entry=>{
       const path='library/imported/sd/'+entry.meta.sha256+'/'+entry.meta.path.split('/').pop();
       if(!uploads.has(path)){uploads.set(path,{blob:entry.blob,name:entry.meta.name});added.push(path);}
       return path;
     };
     const provenance=e=>({kind:'sd',sha256:e.meta.sha256,resource_id:e.meta.id,manifest_format:'fluxscope.sd.v1'});
     try{
       let scalerPath=bundle.scaler?put(bundle.scaler):null;
       if(bundle.model){
         const path=put(bundle.model);
         // Use the same worker initializer as real inference, including all tensor shapes and values.
         const value=parseJSON(await bundle.model.blob.text());
         if(value.scaler&&!scalerPath){
           scalerPath='library/imported/sd/'+bundle.model.meta.sha256+'/embedded-scaler.json';
           if(!uploads.has(scalerPath)){uploads.set(scalerPath,{text:JSON.stringify(value.scaler)});added.push(scalerPath);}
         }
         await new Promise((resolve,reject)=>{
           const worker=new Worker(new URL('gru-worker.js',base));
           const timer=setTimeout(()=>done(Error('模型检查超时')),30000);
           function done(error){clearTimeout(timer);worker.terminate();error?reject(error):resolve();}
           worker.onmessage=({data})=>{if(data.type==='validated')done();else if(data.type==='error')done(Error(data.error));};
           worker.onerror=()=>done(Error('无法检查模型，请刷新后重试'));
           worker.postMessage({type:'validate',model:value});
         });
         const v=await call('/api/import-model',{weight_path:path,scaler_path:scalerPath,name:bundle.model.meta.name,adapter:'builtin',architecture:'GRU',_sd_stage:true});
         v.record=resourceRecord({id:v.weight.id,model:v.model,weight:v.weight},v.paths);
         const meta=bundle.model.meta.metadata||{};
         const signature=await window.FluxSD.hashBlob(new Blob([JSON.stringify([value.architecture||'GRU',value.task_profile||null,value.features,value.outputs||null,value.output_factor??100,value.output_unit??'%'])]),bundle.signal);
         v.model.id='sd-model-'+signature;
         v.model.name=meta.model_name||((value.architecture||'GRU')+' · '+value.features.join('/'));
         v.weight.id='sd-weight-'+bundle.model.meta.id+'-'+bundle.model.meta.sha256+(bundle.scaler?'-'+bundle.scaler.meta.sha256:'');
         const previous=catalog.weights.find(w=>w.source?.kind==='sd'&&w.source.resource_id===bundle.model.meta.id&&w.source.sha256===bundle.model.meta.sha256&&
           (w.source.scaler?.sha256||null)===(bundle.scaler?.meta.sha256||null));
         if(previous)v.weight.id=previous.id;
         v.weight.name=meta.weight_name||bundle.model.meta.name.replace(/\s*\[[a-f0-9]{6,64}\](?=(?:\.flux)?\.json$|$)/i,'').replace(/(?:\.flux)?\.json$/i,'');
         for(const key of ['collection','dataset','temperature','condition','epoch','method'])if(typeof meta[key]==='string')v.weight[key]=meta[key];
         v.weight.model_id=v.model.id;v.weight.collection=meta.collection||'SD 卡';v.weight.source={...provenance(bundle.model),scaler:bundle.scaler?provenance(bundle.scaler):null};
         v.record.id=v.weight.id;v.record.model=v.model;v.record.weight=v.weight;
         if(bundle.scaler){
           const scaler=parseJSON(await bundle.scaler.blob.text());
           for(const feature of value.features){
             const a=numericCell(scaler.offset?.[feature]),b=numericCell(scaler.scale?.[feature]);
             if(!Number.isFinite(a)||!Number.isFinite(b)||b===0)throw Error('归一化参数无效：'+feature);
           }
         }
         records.push(v.record);selected={model:v.model,weight:v.weight};
       }
       if(bundle.data){
         const path=put(bundle.data);
         // The SD path deliberately caps CSV/TSV rows before constructing all row objects.
         const rows=parse(await bundle.data.blob.text(),path,100000);
         if(!rows.length)throw Error('数据为空');
         const columns=Object.keys(rows[0]),numeric={};
         if(columns.length>512||rows.length*columns.length>1000000)throw Error('SD 数据展开后过大，请按独立序列分文件');
         for(const c of columns){
           let min=Infinity,max=-Infinity,count=0;
           for(const row of rows){const n=numericCell(row[c]);if(Number.isFinite(n)){min=Math.min(min,n);max=Math.max(max,n);count++;}}
           numeric[c]={numeric_rows:count,missing_rows:rows.length-count,min:count?min:null,max:count?max:null};
         }
         const v=await call('/api/import-data',{path,name:bundle.data.meta.name,kind:bundle.data.meta.input_kind,columns,rows:rows.length,numeric,_sd_stage:true});
         v.record=resourceRecord({id:v.dataset.id,dataset:v.dataset},v.paths);
         v.dataset.id='sd-data-'+bundle.data.meta.id+'-'+bundle.data.meta.sha256+'-'+v.dataset.kind;v.dataset.source=provenance(bundle.data);
         const previous=catalog.datasets.find(d=>d.source?.kind==='sd'&&d.source.resource_id===bundle.data.meta.id&&d.source.sha256===bundle.data.meta.sha256&&d.kind===v.dataset.kind);
         if(previous)v.dataset.id=previous.id;
         const meta=bundle.data.meta.metadata||{};
         for(const key of ['dataset','dataset_name','temperature','condition','target','time'])if(typeof meta[key]==='string')v.dataset[key]=meta[key];
         for(const key of ['warmup','target_factor'])if(Number.isFinite(meta[key]))v.dataset[key]=meta[key];
         if(v.dataset.time&&!columns.includes(v.dataset.time))throw Error('声明的时间列不在数据中');
         if(v.dataset.target&&!columns.includes(v.dataset.target))throw Error('声明的真值列不在数据中');
         v.record.id=v.dataset.id;v.record.dataset=v.dataset;records.push(v.record);selected.dataset=v.dataset;
       }
        if(selected.model?.task_profile?.id==='soh'&&selected.dataset){
          if(!selected.weight.experiment_id||selected.weight.experiment_id!==selected.dataset.experiment_id)throw Error('所选数据和权重属于不同实验');
          selected.weight.dataset_id=selected.dataset.id;
        }
        if(!records.length)throw Error('请选择数据或模型');
       bundle.signal?.throwIfAborted();if(active)throw Error('当前已有推理，资源尚未登记');
       const storedRecords=await Promise.all(records.map(storedResource));
       bundle.signal?.throwIfAborted();
       const database=await db;
       await new Promise((resolve,reject)=>{
         const tx=database.transaction('resources','readwrite'),store=tx.objectStore('resources');
         const requests=[];
         try{for(const record of storedRecords)requests.push(store.put(record));}
         catch(error){try{tx.abort();}catch{}reject(error);return;}
         const abort=()=>{try{tx.abort();}catch{}};
         bundle.signal?.addEventListener('abort',abort,{once:true});
         const clean=()=>bundle.signal?.removeEventListener('abort',abort);
         tx.oncomplete=()=>{clean();resolve();};
         tx.onabort=tx.onerror=()=>{clean();const error=tx.error||requests.find(r=>r.readyState==='done'&&r.error)?.error;reject(bundle.signal?.aborted?new DOMException('已取消加载','AbortError'):error||Error('浏览器未能保存资源，请检查站点存储设置。'));};
       });
       for(const record of records){
         // Refresh existing metadata on re-import as well as after a browser restart.
         if(record.dataset)catalog.datasets=catalog.datasets.filter(d=>d.id!==record.dataset.id);
         if(record.weight)catalog.weights=catalog.weights.filter(w=>w.id!==record.weight.id);
         if(record.model)catalog.models=catalog.models.filter(m=>m.id!==record.model.id);
         restoreResource(record);
       }
       catalog.models=catalog.models.filter(m=>!m.id.startsWith('sd-model-')||catalog.weights.some(w=>w.model_id===m.id));
       return selected;
     }catch(error){for(const path of added)uploads.delete(path);if(error?.name==='QuotaExceededError')throw Error('浏览器空间不足，资源未登记。请释放空间后重试。');throw error;}
   },
   async exportResult(runId){
     if(active)throw Error('请先结束当前推理');
     const job=await getJob(runId);
     if(!['completed','stopped','failed'].includes(job.status)||!job.points?.length)throw Error('当前没有可保存的预测结果');
     if(job.display_sample)throw Error('当前为抽样结果，请先获取完整结果后保存');
      const metadata={format:'fluxscope.result.v1',id:job.id,status:job.status,created_at:job.manifest?.ended_at||job.manifest?.created_at||null,
       request:Object.fromEntries(['model_id','weight_id','dataset_id','mapping','targets','input_kind','time_column','axis_column','warmup','max_points','sample_interval','source','group_selection'].filter(k=>Object.hasOwn(job.request||{},k)).map(k=>[k,job.request[k]])),
       model:job.request?.model?{id:job.request.model.id,name:job.request.model.name,architecture:job.request.model.architecture,features:job.request.model.features,outputs:job.request.model.outputs,task_profile:job.request.model.task_profile}:null,
        runtime:job.runtime,...(job.experiment_context?{experiment_context:job.experiment_context}: {}),annotations:window.FluxExperimentTools?.notesForRun(job.id)||[]};
     const record=FluxWorkflow.publicRecord({...job,manifest:job.manifest});const record_json=JSON.stringify(record),packet={format:'fluxscope.result.v2',record_json,sha256:await FluxSD.hashBlob(new Blob([record_json]))};
      return window.FluxSD.zipBundle([{name:'record.json',blob:new Blob([JSON.stringify(packet)],{type:'application/json'})},{name:'predictions.csv',blob:new Blob([csv(job)],{type:'text/csv'})},{name:'summary.json',blob:new Blob([JSON.stringify(job.summary,null,2)])},{name:'metadata.json',blob:new Blob([JSON.stringify(metadata,null,2)])}]);
   }
 };

 window.fetch=async(input,options={})=>{
   const url=typeof input==='string'?input:input.url;
       if(url.startsWith('/api/live/'))return nativeFetch(input,options);
    if(url.startsWith('/api/')){
     try{
       if(url.startsWith('/api/upload')){await initialize();const name=new URL(url,location.href).searchParams.get('name');const key='library/imported/'+id()+'/'+name;
         uploads.set(key,{blob:options.body,name});return json({path:key,name});}
       return await route(url,options);
     }catch(error){return json({error:error.message},400);}
   }
   return nativeFetch(input,options);
 };
 function prepareBrowserUI(){
   const badge=document.querySelector('.connection');badge.innerHTML='<i></i> 浏览器推理';badge.title='模型在当前浏览器计算，无Python后台';
   const download=document.getElementById('exportPackage');download.textContent='下载本地版';
   download.onclick=()=>window.open('https://github.com/jimjury/FluxScope-Hub/archive/refs/heads/main.zip','_blank','noopener');
   document.body.classList.add('browser-edition');
   document.getElementById('importWeightFile').accept='.json';
   document.getElementById('importDataFile').accept='.csv,.tsv,.txt,.json,.jsonl,.ndjson,.parquet';
   for(const id of ['importPluginFile','pythonPath','deviceSelect','threads']){document.getElementById(id).disabled=true;document.getElementById(id).parentElement.hidden=true;}
   document.getElementById('scanEnvs').hidden=true;
   document.getElementById('probeBtn').hidden=true;
   document.getElementById('envSelect').parentElement.firstChild.textContent='运行位置';
   document.getElementById('inputKind').title='切换预览原始曲线或使用处理数据预测';
   document.getElementById('assetIntro').textContent='导入的资源保存在当前浏览器。下次可继续使用。';
   document.getElementById('dataImportHelp').textContent='支持 CSV、TSV、JSON / JSONL、Parquet。';
   document.getElementById('modelImportHelp').textContent='支持兼容的 GRU、SOHUDA 浏览器模型（.flux.json）。其他结构请用本地版。';
   document.getElementById('modelFileCaption').textContent='浏览器模型（.flux.json）';
   for(const id of ['importSheet','arrayKey','arrayColumns'])document.getElementById(id).parentElement.hidden=true;
   initialize().then(c=>{
     if(!c.weights.length){
       document.getElementById('chartEmpty').querySelector('b').textContent='导入数据和模型后开始';
       document.getElementById('chartEmpty').querySelector('span').textContent='可用上方示例，或从左侧导入自己的文件';
     }
   });
 }
 if(document.readyState==='interactive'||document.readyState==='complete')prepareBrowserUI();
 else document.addEventListener('DOMContentLoaded',prepareBrowserUI,{once:true});
})();
