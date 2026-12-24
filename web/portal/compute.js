/* Shared icon fallback: begin */
if(typeof setActionIcon!=='function')window.setActionIcon=function(e,k,l,v=''){if(!e)return e;e.textContent=v||({search:'搜索',files:'查看文件',download:'下载',refresh:'刷新',next:'下一页'}[k]||l);e.setAttribute('aria-label',l);return e};
/* Shared icon fallback: end */
for(const [id,kind,label] of [['save-local','download','下载本地完整结果'],['save','download','保存当前轨迹预览 JSON']])setActionIcon(document.getElementById(id),kind,label,label);
async function setupNodes(status){
 if(Cloud.direct||!Number.isInteger(status?.server_count)||status.server_count<1)return;
 try{
  const r=await fetch('/api/device/servers',{cache:'no-store',signal:AbortSignal.timeout(5000)});if(!r.ok)return;
  const d=await r.json();nodes=(d.items||[]).filter(n=>typeof n.url==='string'&&n.url.startsWith('https://'));
  if(!nodes.length)return;
  const select=$('node-select');select.replaceChildren(...nodes.map(n=>{const o=document.createElement('option');o.value=n.url;o.textContent=n.name+' · '+n.url;return o}));
  const original=job&&bindings()[job]?.node;
  if(original&&nodes.some(n=>n.url===original))serverKey=original;
  if(!nodes.some(n=>n.url===serverKey))serverKey=nodes.find(n=>n.active)?.url||nodes[0].url;
  authReady=!!nodes.find(n=>n.url===serverKey)?.has_token;
  select.value=serverKey; $('node-panel').hidden=false;
  select.onchange=async()=>{if(busy||polling||transferringFull){select.value=serverKey;return}serverKey=select.value;result=null;partial=null;syncTrace();ready=false;$('compute-token').value='';computeOnly=false;authReady=!!nodes.find(n=>n.url===serverKey)?.has_token;lock(false);$('node-status').textContent='已切换节点，请重新输入其推理令牌并加载资源';saveAuth();if(authReady)await load(true)};
  async function probe(node){
    const token=$('compute-token').value.trim();if(!token)throw Error('请先输入该节点的推理令牌');
    return Cloud.safe('jobs',{expectedServer:node.url,body:{action:'node_info',job:'00000000000000000000000000000000',compute_token:token,compute_only:true},timeout:8000,attempts:0,budget:8500})
  }
  $('node-probe').onclick=async()=>{if(busy||polling)return;lock(true);try{const n=nodes.find(x=>x.url===serverKey);const r=await probe(n);$('node-status').textContent='在线 · 运行 '+r.running+' · 排队 '+r.queued+' · CPU '+(r.cpu_percent??'未知')+'% · RAM '+(r.ram_percent??'未知')+'%'}catch(e){$('node-status').textContent=String(e)}finally{lock(false)}};
  $('node-auto').onclick=async()=>{if(busy||polling||transferringFull)return;if(!confirm('仅为下一项新任务选择节点。允许使用当前推理令牌探测已保存节点？已有任务仍绑定原节点。'))return;lock(true);try{const available=[];for(const node of nodes){try{const info=await probe(node);available.push({node,info})}catch(_){}}available.sort((a,b)=>(a.info.running+a.info.queued)-(b.info.running+b.info.queued));if(!available.length)throw Error('没有使用当前令牌可访问的节点');serverKey=available[0].node.url;select.value=serverKey;computeOnly=true;result=null;partial=null;syncTrace();$('node-status').textContent='已选择 '+available[0].node.name+'，请重新选择该节点资源';ready=false;saveAuth();}catch(e){$('node-status').textContent=String(e)}finally{lock(false)}await load(true)};
 }catch(_){}
}
const $=id=>document.getElementById(id);let models=[],weights=[],data=[],busy=false,job=null,result=null,polling=false,ready=false,transferringFull=false,partial=null,pollGeneration=0,computeOnly=false,serverKey=Cloud.direct?location.origin:'',authReady=false,initializing=true;
let allModels=[];const sohTask=()=>$('task-profile').value==='soh';
 const jobStorage='fluxscope-job-binding-v2';let nodes=[];
function bindings(){try{return JSON.parse(localStorage.getItem(jobStorage)||'{}')||{}}catch(_){return {}}}
function persistJob(id){try{const all=bindings();all[id]={node:serverKey,at:Date.now()};const ordered=Object.entries(all).sort((a,b)=>b[1].at-a[1].at).slice(0,128);localStorage.setItem(jobStorage,JSON.stringify(Object.fromEntries(ordered)));localStorage.setItem('fluxscope-remote-job',id);const url=new URL(location.href);url.searchParams.set('job',id);history.replaceState(null,'',url.pathname+url.search+url.hash)}catch(_){}}
try{const saved=new URLSearchParams(location.search).get('job')||localStorage.getItem('fluxscope-remote-job')||sessionStorage.getItem('fluxscope-remote-job');if(/^[a-f0-9]{32}$/.test(saved||'')){job=saved;$('job-id').value=job}}catch(e){}
const terminal=['completed','stopped','failed','interrupted'];
const traceVisibility={pred:true,truth:true,warm:true};
function syncTrace(){for(const k of Object.keys(traceVisibility))$('show-'+k)?.setAttribute('aria-pressed',String(traceVisibility[k]));if($('show-warm'))$('show-warm').disabled=!result||!Number.isInteger(result.warmup)||result.warmup<=0||!traceVisibility.pred;}
for(const k of Object.keys(traceVisibility))$('show-'+k).onclick=()=>{traceVisibility[k]=!traceVisibility[k];syncTrace();if(result)show(result)};
function optionList(id,list){const node=$(id),old=node.value;node.replaceChildren();for(const x of list){const o=document.createElement('option');o.value=x.id;o.textContent=[x.name||x.original_id,x.collection,x.temperature,x.condition].filter(v=>v!==undefined&&v!==null&&v!=='').join(' · ');node.append(o)}if(list.some(x=>x.id===old))node.value=old}
function selection(){
 const m=models.find(x=>x.id===$('model').value),w=weights.find(x=>x.id===$('weight').value);
 const ds=data.filter(x=>(x.task_profile?.id||'soc')===$('task-profile').value&&m?.features?.every(f=>x.columns?.includes(f)));
 optionList('data',ds);
 if(w){const match=ds.find(x=>x.dataset===w.dataset&&String(x.temperature)===String(w.temperature)&&x.condition===w.condition);if(match)$('data').value=match.id}
 renderGroups();describe();
}
function uploadSelected(){return !sohTask()&&$('use-upload')?.checked}
function describe(){if(sohTask()){const d=data.find(x=>x.id===$('data').value);$('selection').textContent=d?'按所选独立片段计算原实验测试点；完成后在观测台查看完整曲线。':'请选择匹配的实验资源';lock(busy);return}const m=models.find(x=>x.id===$('model').value),w=weights.find(x=>x.id===$('weight').value),d=data.find(x=>x.id===$('data').value);$('selection').textContent=uploadSelected()?'本地上传 · 按模型特征列匹配 · 不重新归一化':m&&w&&d?'输入：'+m.features.join(' / ')+' · '+d.rows+' 点 · 真值：'+(d.target||'未绑定')+' · 暖启动 '+(w.warmup??d.warmup??0)+' 点 · CPU 全速 · 完整序列':'请选择匹配的资源';lock(busy)}
function modelChange(){const m=models.find(x=>x.id===$('model').value);optionList('weight',weights.filter(w=>m&&w.model_id===m.original_id&&w.model_signature===m.signature));selection()}
function lock(v){busy=v;const pending=initializing||v||polling;$('task-profile').disabled=pending;document.querySelectorAll('#soh-scope input').forEach(n=>n.disabled=pending);for(const id of ['model','weight','data','compute-token','reload','auth-load','use-upload','upload-file','upload-target','upload-factor','upload-time','upload-interval','upload-confirm','connect-compute','forget-compute','remember-compute','display-stride','open-local','save-local','node-select','node-probe','node-auto'])if($(id))$(id).disabled=pending;$('open-sample').disabled=pending||!result?.sample_available;$('start').disabled=pending||!ready||!$('weight').value||(!uploadSelected()&&!$('data').value)||(uploadSelected()&&(!$('upload-file').files.length||!$('upload-confirm').checked));if(sohTask()&&!document.querySelector('#soh-scope input:checked'))$('start').disabled=true;$('job-id').disabled=pending;$('resume').disabled=pending||!(/^[a-f0-9]{32}$/.test($('job-id').value.trim()));$('cancel').disabled=initializing||v||!job||!polling;$('save').disabled=!result||transferringFull;$('open-full').disabled=!result?.full_available||initializing||v||transferringFull}
async function load(force=false){if(busy||polling)return;lock(true);ready=false;$('message').textContent='加载模型、权重和处理数据目录…';
 try{const get=g=>computeOnly?call('catalog',{group:g}):Cloud.group(g,force,serverKey);const m=await get('models'),w=await get('weights'),d=await get('datasets');
 allModels=m.items.filter(x=>(x.adapter||'builtin')==='builtin'&&!x.files?.plugin_path);models=allModels.filter(x=>(x.task_profile?.id||'soc')===$('task-profile').value);weights=w.items;data=d.items.filter(x=>x.kind==='normalized');optionList('model',models);ready=true;modelChange();$('message').textContent=computeOnly?'推理服务已授权，资源就绪。':'资源就绪。请输入独立推理令牌。'}
 catch(e){$('message').textContent=String(e)}finally{lock(false)}
}
function saveAuth(){try{if(serverKey&&$('remember-compute').checked&&$('compute-token').value.trim())sessionStorage.setItem('fluxscope-compute-auth',JSON.stringify({server:serverKey,token:$('compute-token').value.trim(),only:computeOnly}));else sessionStorage.removeItem('fluxscope-compute-auth')}catch(_){}}
async function call(action,extra={}){const token=$('compute-token').value.trim();if(!token)throw Error('请输入独立推理令牌');const readOnly=['status','result','full','upload','sample','catalog','node_info','context'].includes(action);return (readOnly?Cloud.safe:Cloud.call)('jobs',{expectedServer:serverKey,body:{action,job,compute_token:token,...(computeOnly?{compute_only:true}:{}),...extra},timeout:action==='full'?(Cloud.direct?25000:65000):65000,...(action==='full'?{attempts:1,budget:100000}:{})})}
$('compute-token').addEventListener('change',saveAuth);$('remember-compute').onchange=saveAuth;
$('forget-compute').onclick=()=>{if(busy||polling)return;try{sessionStorage.removeItem('fluxscope-compute-auth')}catch(_){}$('compute-token').value='';computeOnly=false;ready=false;lock(false);$('message').textContent='已清除推理授权'};
$('connect-compute').onclick=async()=>{if(initializing||busy||polling)return;if(!$('compute-token').value.trim()){$('message').textContent='请输入推理令牌';return}computeOnly=true;await load(true);if(ready)saveAuth();else{try{sessionStorage.removeItem('fluxscope-compute-auth')}catch(_){}}};
function newId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
async function poll(){if(polling)return;const generation=++pollGeneration;polling=true;lock(false);
 try{while(polling&&generation===pollGeneration){await new Promise(r=>setTimeout(r,Cloud.direct?2500:5000));if(!polling||generation!==pollGeneration)break;lock(true);let info;try{info=await call('status');$('message').textContent='任务 '+job.slice(0,8)+' · '+info.status+(info.total?' · '+(info.processed??'计算中')+' / '+info.total:'');
 if(terminal.includes(info.status)){if(['completed','stopped'].includes(info.status)){result=await call('result');show(result);if(result.full_available){if(result.sample_available){$('full-progress').textContent='计算完成，可选择快速展示或接收全量。';const saved=await readSaved();if(validSaved(saved))$('full-progress').textContent='完整结果已经保存在本地，可直接打开。'}else await openFull()}}else $('message').textContent=info.error||info.status;break}
 }finally{lock(false)}}}catch(e){$('message').textContent=String(e)+' · 可点击查询 / 恢复结果（不会重启任务）'}finally{if(generation===pollGeneration){polling=false;lock(false)}}
}
for(const id of ['use-upload','upload-file','upload-confirm'])$(id).onchange=describe;
$('model').onchange=modelChange;$('weight').onchange=selection;$('data').onchange=()=>{renderGroups();describe()};$('reload').onclick=()=>load(true);
$('start').onclick=async()=>{if(initializing||busy||polling||!ready)return;if(!confirm('使用所选模型和权重在虚拟机执行完整推理？'))return;job=newId();$('job-id').value=job;persistJob(job);result=null;partial=null;$('full-progress').textContent='';syncTrace();$('charts').replaceChildren();lock(true);let accepted=false;
 try{const task={model:$('model').value,weight:$('weight').value,data:$('data').value};if(sohTask())task.group_selection=[...document.querySelectorAll('#soh-scope input:checked')].map(n=>n.value);if(uploadSelected()){await sendUpload();Object.assign(task,{data:'upload',normalized:true,upload_target:$('upload-target').value.trim(),upload_time:$('upload-time').value.trim(),upload_factor:Number($('upload-factor').value),upload_interval:Number($('upload-interval').value)})}await call('start',task);accepted=true;$('message').textContent='任务已提交'}
 catch(e){$('message').textContent=String(e)+' · 若请求中断，请先查询 / 恢复结果，避免重复任务'}finally{lock(false)}if(accepted)poll()};
$('job-id').oninput=()=>lock(busy);$('resume').onclick=async()=>{if(initializing||busy||polling)return;const value=$('job-id').value.trim();if(!/^[a-f0-9]{32}$/.test(value))return;const saved=bindings()[value];if(saved&&saved.node!==serverKey){$('message').textContent='此任务属于 '+saved.node+'，请切换原节点';return}if(job!==value){result=null;partial=null;syncTrace();$('charts').replaceChildren();$('metrics').replaceChildren();$('full-progress').textContent=''}job=value;persistJob(job);lock(true);try{const info=await call('status');if(info.status==='interrupted'){if(!confirm('任务中断。校验原始输入、模型和已保存轨迹后尝试恢复？'))return;await call('recover')}poll()}catch(e){$('message').textContent=String(e)}finally{lock(false)}};
$('cancel').onclick=async()=>{if(busy||!job)return;if(!confirm('停止该远端任务？'))return;polling=false;++pollGeneration;lock(true);try{await call('cancel');$('message').textContent='已请求停止；点击查询 / 恢复结果查看停止后的轨迹'}catch(e){$('message').textContent=String(e)}finally{lock(false)}};
async function sendUpload(){
 const file=$('upload-file').files[0],ext=file?.name.split('.').pop().toLowerCase();
 if(!file||!['csv','parquet'].includes(ext)||file.size<1||file.size>8*1024*1024||!$('upload-confirm').checked)throw Error('请选择已处理的 CSV/Parquet（最大 8 MiB）并确认');
 for(let offset=0;offset<file.size;){
  const bytes=new Uint8Array(await file.slice(offset,offset+49152).arrayBuffer());let binary='';for(const b of bytes)binary+=String.fromCharCode(b);
  const reply=await call('upload',{format:ext,total:file.size,offset,chunk:btoa(binary)});
  if(reply.job!==job||reply.next_offset!==offset+bytes.length||reply.total!==file.size)throw Error('JOB_UPLOAD_INTEGRITY');
  offset=reply.next_offset;$('message').textContent='上传本地数据：'+offset+' / '+file.size+' 字节';
 }
}
function runsDb(){return new Promise((resolve,reject)=>{const request=indexedDB.open('FluxScope-browser',2);request.onupgradeneeded=e=>{if(e.oldVersion<1)request.result.createObjectStore('runs',{keyPath:'id'});if(e.oldVersion<2)request.result.createObjectStore('resources',{keyPath:'id'})};request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);request.onblocked=()=>reject(Error('请关闭其他旧版观测台后重试'))})}
async function readSaved(id=job){if(!/^[a-f0-9]{32}$/.test(id||''))return null;let db;try{db=await runsDb();return await new Promise((resolve,reject)=>{const req=db.transaction('runs','readonly').objectStore('runs').get('RUN_remote_'+id);req.onsuccess=()=>resolve(req.result||null);req.onerror=()=>reject(req.error)})}catch(_){return null}finally{db?.close()}}
function validSaved(r){return !!r&&r.id==='RUN_remote_'+job&&r.server_key===serverKey&&r.result_version===result?.result_version&&r.points?.length===result?.full_rows&&r.summary?.processed===result?.full_rows}
function openRecord(id,record){location.assign('/fluxscope/?run='+encodeURIComponent(id)+(record?.request?.model?.task_profile?.id==='soh'?'&profile=soh':''))}
function saveRecord(r){const url=URL.createObjectURL(new Blob([JSON.stringify(r)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download=r.id+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
async function localRecord(download){if(busy||polling)return;lock(true);try{const r=await readSaved($('job-id').value.trim());if(r?.points?.length===r?.summary?.processed&&r?.points&&(!r.server_key||r.server_key===serverKey)){if(download)saveRecord(r);else openRecord(r.id,r)}else $('full-progress').textContent='本地没有该任务的完整结果，可在运行档案查看其他记录。'}finally{lock(false)}}
$('open-local').onclick=()=>localRecord(false);$('save-local').onclick=()=>localRecord(true);
async function openSample(){
 if(busy||polling||!result?.sample_available)return;lock(true);
 try{
  const wanted=Number($('display-stride').value),r=await call('sample',{stride:wanted});
  if(r.job!==job||r.result_version!==result.result_version||r.total!==result.full_rows||!r.record||r.record.id!=='RUN_remote_'+job||r.record.summary?.processed!==r.total||!Number.isInteger(r.stride)||r.stride<1||!Array.isArray(r.points)||r.points.length>1201||r.points.length!==(r.total?Math.ceil((r.total-1)/r.stride)+1:0)||r.points.some((p,i)=>p.row!==Math.min(i*r.stride,r.total-1)))throw Error('HUB_SAMPLE_INTEGRITY');
  const id=r.record.id+'_sample_'+r.stride;
  await storeFull({...r.record,id,points:r.points,result_version:r.result_version,server_key:serverKey,display_sample:{stride:r.stride,total:r.total}});
  openRecord(id);
 }catch(e){$('full-progress').textContent=String(e)+' · 可直接连接服务器或稍后重试。'}finally{lock(false)}
}
$('open-sample').onclick=openSample;
async function storeFull(record){
 const db=await new Promise((resolve,reject)=>{const request=indexedDB.open('FluxScope-browser',2);
 request.onupgradeneeded=e=>{if(e.oldVersion<1)request.result.createObjectStore('runs',{keyPath:'id'});if(e.oldVersion<2)request.result.createObjectStore('resources',{keyPath:'id'})};
 request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);request.onblocked=()=>reject(Error('请关闭其他旧版观测台后重试'))});
 try{await new Promise((resolve,reject)=>{const tx=db.transaction('runs','readwrite');tx.objectStore('runs').put(record);tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error||Error('保存完整结果失败'))})}finally{db.close()}
}
// Checkpoint each successfully validated block independently. A navigation or USB
// failure does not invalidate the immutable, already received server results.
function checkpointDb(){
 return new Promise((resolve,reject)=>{const req=indexedDB.open('FluxScope-transfer',1);req.onupgradeneeded=()=>req.result.createObjectStore('blocks',{keyPath:['job','offset']});req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);req.onblocked=()=>reject(Error('checkpoint blocked'))})
}
function blockRange(id){return IDBKeyRange.bound([id,0],[id,250000])}
async function checkpoint(action,id,value){
 let db;try{
  db=await checkpointDb();
  return await new Promise((resolve,reject)=>{
   const tx=db.transaction('blocks',action==='read'?'readonly':'readwrite'),store=tx.objectStore('blocks');
   let req;if(action==='read')req=store.getAll(blockRange(id));else if(action==='clear')req=store.delete(blockRange(id));else req=store.put(value);
   tx.oncomplete=()=>resolve(req.result);tx.onerror=tx.onabort=()=>reject(tx.error||Error('checkpoint error'))
  })
 }catch(_){return null}finally{db?.close()}
}
function checkBlock(page,offset,total,record){
 if((result.result_version&&page.result_version!==result.result_version)||page.job!==job||page.offset!==offset||!Number.isInteger(page.total)||page.total<0||page.total>250000||!Array.isArray(page.points)||page.points.length>2048||page.next_offset!==offset+page.points.length||page.next_offset>page.total||(offset<page.total&&!page.points.length)||page.points.some((p,i)=>p.row!==offset+i))throw Error('HUB_FULL_INTEGRITY · 全量结果不连续');
 if(offset===0){record=page.record;total=page.total;if(!record||record.id!=='RUN_remote_'+job||record.summary?.processed!==total||!record.request?.model||!record.runtime)throw Error('HUB_FULL_METADATA · 结果声明不完整')}
 if(page.total!==total||page.status!==record.status)throw Error('HUB_FULL_CHANGED · 结果已变化');
 return {record,total}
}
async function openFull(){
 if(transferringFull||!result?.full_available)return;
 transferringFull=true;lock(true);const progress=$('full-progress');
 try{
   const savedFull=await readSaved();if(validSaved(savedFull)){openRecord(savedFull.id,savedFull);return}
   if(!partial||partial.job!==job||partial.version!==result.result_version){partial={job,version:result.result_version,offset:0,record:null,points:[],total:null};const saved=await checkpoint('read',job);if(saved?.length){try{for(const block of saved){const p=partial;if(block.offset!==p.offset||block.total!==result.full_rows)throw Error('stale checkpoint');const meta=checkBlock(block,p.offset,p.total,p.record);p.points.push(...block.points);Object.assign(p,meta,{offset:block.next_offset})}}catch(_){await checkpoint('clear',job);partial={job,version:result.result_version,offset:0,record:null,points:[],total:null}}}}
   let {offset,record,points,total}=partial;let size=Cloud.direct?2048:512;
   while(total===null||offset<total){
     progress.textContent='接收全量结果：'+offset+' / '+(total??result.full_rows)+' 点（每批 '+size+' 点）';
     let page;try{page=await call('full',{offset,...(result.compact_full?{page_size:size,encoding:'rows-v1'}:{})})}catch(e){if(result.compact_full&&size>128&&(e.timeout||e instanceof TypeError||[429,502,503,504].includes(e.status)||String(e).includes('HUB_BUSY'))){size/=2;continue}throw e}
     if(page.encoding==='rows-v1'){const keys=page.keys;if(!Array.isArray(keys)||keys.length>24||keys.some(k=>!['row','time','axis_x','prediction','truth','error','is_scored','rmse','mae','scored','inference_ms','memory_MiB','memory_peak_MiB','features','outputs','group','sample_key','display_row'].includes(k))||!Array.isArray(page.rows))throw Error('HUB_FULL_ENCODING');page.points=page.rows.map(row=>{if(!Array.isArray(row)||row.length!==keys.length+1||!Number.isInteger(row[0]))throw Error('HUB_FULL_ENCODING');return Object.fromEntries(keys.flatMap((k,i)=>row[0]&(1<<i)?[[k,row[i+1]]]:[]))})}
     ({record,total}=checkBlock(page,offset,total,record));
     points.push(...page.points);offset=page.next_offset;Object.assign(partial,{offset,record,points,total});
     await checkpoint('write',job,{job,result_version:page.result_version,offset:page.offset,next_offset:page.next_offset,total,status:page.status,points:page.points,...(page.offset===0?{record}:{} )});
   }
   if(total!==result.full_rows||points.length!==total)throw Error('HUB_FULL_INTEGRITY · 样本数量不符');
   progress.textContent='保存 '+total+' 个完整观测点…';
   if(record.request.model.task_profile?.id==='soh')record.experiment_context=await receiveExperiment(result.result_version);
    await storeFull({...record,points,result_version:result.result_version,server_key:serverKey});await checkpoint('clear',job);partial=null;progress.textContent='完整结果已保存，正在打开观测台';
   openRecord(record.id,record);
 }catch(e){progress.textContent=String(e)+' · 服务器原结果仍保留，可重新打开完整观测台从已成功接收的位置继续；不需要重新推理。'}
 finally{transferringFull=false;lock(false)}
}
$('open-full').onclick=()=>{if(!busy&&!polling)openFull()};
if(!Cloud.direct){fetch('/api/device/status',{cache:'no-store'}).then(r=>r.json()).then(st=>{if(/^https:\/\/[a-zA-Z0-9.-]+(?::[0-9]+)?$/.test(st.cloud_url||'')){const link=$('direct-link');link.hidden=false;const set=()=>{link.href=(job&&bindings()[job]?.node||serverKey||st.cloud_url)+'/compute.html'+(job?'?job='+encodeURIComponent(job):'')};set();link.addEventListener('click',set)}}).catch(()=>{})}
$('save').onclick=()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='FluxScope-remote-preview-'+job.slice(0,8)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)};
function show(r){if(r.task_profile?.id==='soh'){const metrics=$('metrics');metrics.replaceChildren();for(const key of ['RMSE','MAE','MAPE']){const d=document.createElement('div');d.textContent=key+'：'+(Number.isFinite(r.metrics?.[key])?r.metrics[key].toFixed(3)+' %':'—');metrics.append(d)}$('charts').replaceChildren();$('chart-note').textContent='分段结果已保存，请打开完整观测台查看各段曲线与误差。';syncTrace();lock(busy);return}const metrics=$('metrics');metrics.replaceChildren();for(const [label,value] of Object.entries({RMSE:r.metrics?.RMSE,MAE:r.metrics?.MAE,全量样本:r.full_rows,耗时秒:r.metrics?.total_wall_seconds})){const div=document.createElement('div');div.textContent=label+'：'+(Number.isFinite(value)?Number(value.toFixed(5)):'—');metrics.append(div)}$('chart-note').textContent='全量 '+r.full_rows+' 点；预览 '+r.points.length+' 点，抽样间隔 '+r.chart_stride+'。指标由全量序列计算，完整结果保存在虚拟机运行档案。';
 const charts=$('charts');charts.replaceChildren();r.outputs.forEach((o,i)=>{const series=[];if(traceVisibility.pred)series.push({col:2+i*2,label:'预测',color:'#17694d',dash:false,warm:traceVisibility.warm?0:r.warmup||0});if(traceVisibility.truth)series.push({col:3+i*2,label:'真值',color:'#b17b39',dash:true,warm:0});chart(charts,o.label+' '+(o.unit||''),r.points,series)});r.features.forEach((name,i)=>chart(charts,name+'（模型输入）',r.points,[{col:2+2*r.outputs.length+i,label:'输入',color:'#17694d',dash:false,warm:0}]));syncTrace();lock(busy)}
function chart(parent,title,rows,series){const value=(r,s)=>r[0]<s.warm?null:r[s.col];const card=document.createElement('article');card.className='compute-chart';const h=document.createElement('h3');h.textContent=title;card.append(h);const caption=document.createElement('small');caption.textContent=series.map(s=>s.label).join(' / ')||'曲线已隐藏';card.append(caption);const canvas=document.createElement('canvas');canvas.width=1000;canvas.height=230;card.append(canvas);parent.append(card);const ctx=canvas.getContext('2d'),vals=rows.flatMap(r=>series.map(s=>value(r,s))).filter(Number.isFinite);if(!vals.length){ctx.fillStyle='#40594d';ctx.font='15px sans-serif';ctx.textAlign='center';ctx.fillText('当前没有可见曲线',500,115);return;}let lo=Math.min(...vals),hi=Math.max(...vals);if(lo===hi){lo-=1;hi+=1}let x0=rows[0][1],x1=rows[rows.length-1][1];if(x0===x1)x1=x0+1;const W=canvas.width,H=canvas.height;ctx.strokeStyle='#c9d6ce';ctx.beginPath();ctx.moveTo(60,12);ctx.lineTo(60,H-32);ctx.lineTo(W-15,H-32);ctx.stroke();ctx.fillStyle='#40594d';ctx.font='13px sans-serif';ctx.fillText(hi.toPrecision(5),4,20);ctx.fillText(lo.toPrecision(5),4,H-32);ctx.fillText(x0.toFixed(1)+' s',60,H-8);ctx.fillText(x1.toFixed(1)+' s',W-90,H-8);
 series.forEach(s=>{ctx.beginPath();ctx.strokeStyle=s.color;ctx.lineWidth=2;ctx.setLineDash(s.dash?[6,4]:[]);let fresh=true;for(const r of rows){const v=value(r,s);if(!Number.isFinite(v)){fresh=true;continue}const x=60+(r[1]-x0)/(x1-x0)*(W-75),y=12+(hi-v)/(hi-lo)*(H-44);if(fresh){ctx.moveTo(x,y);fresh=false}else ctx.lineTo(x,y)}ctx.stroke();ctx.setLineDash([])})}
if(Cloud.direct){$('home').href='/pc.html';$('home').textContent='工作台'};async function setupAuth(){
 try{
 let st=null;
 if(!Cloud.direct){try{const r=await fetch('/api/device/status',{cache:'no-store',signal:AbortSignal.timeout(5000)});if(!r.ok)throw Error('device status');st=await r.json();serverKey=st.cloud_url||'';authReady=st.cloud===true||st.cloud===undefined}catch(_){}}
 await setupNodes(st);
 try{const a=JSON.parse(sessionStorage.getItem('fluxscope-compute-auth')||'null');if(a&&serverKey&&a.server===serverKey){$('compute-token').value=a.token;computeOnly=!!a.only}}catch(_){}
 Cloud.setup(()=>{if(computeOnly||authReady||Cloud.direct)load(true);else $('message').textContent='请输入推理令牌并连接推理服务。'});
 if(Cloud.direct&&computeOnly&&$('compute-token').value)load(true);
 }finally{initializing=false;lock(busy)}
}

lock(false);syncTrace();setupAuth();

// Task capabilities only change selectors; the authorized execution/transfer is shared.
const uploadPanel=$('upload-panel'),uploadHome=document.createComment('upload position'),warmButton=$('show-warm'),warmHome=document.createComment('initial curve position');uploadPanel.before(uploadHome);warmButton.before(warmHome);
function renderGroups(){
 const box=$('soh-scope');box.replaceChildren();if(!sohTask())return;
 const d=data.find(x=>x.id===$('data').value),groups=d?.groups||[];
 const title=document.createElement('p');title.textContent='推理片段';box.append(title);const choices=document.createElement('div');choices.className='segment-choices';
 for(const [i,g] of groups.entries()){const label=document.createElement('label'),input=document.createElement('input'),text=document.createElement('span');input.type='checkbox';input.value=g.id;input.checked=i===0;input.setAttribute('aria-label',g.label||'片段 '+g.id);input.onchange=()=>lock(busy);text.textContent=g.id;label.append(input,text);choices.append(label)}box.append(choices);
 const actions=document.createElement('div');actions.className='line';for(const [label,value] of [['全选',true],['清空',false]]){const b=document.createElement('button');b.className='secondary';b.type='button';b.textContent=label;b.onclick=()=>{if(busy||polling)return;box.querySelectorAll('input').forEach(n=>n.checked=value);lock(busy)};actions.append(b)}box.append(actions);
}
$('task-profile').onchange=()=>{if(busy||polling)return;models=allModels.filter(x=>(x.task_profile?.id||'soc')===$('task-profile').value);optionList('model',models);if(sohTask()){uploadPanel.remove();warmButton.remove()}else{uploadHome.after(uploadPanel);warmHome.after(warmButton)}modelChange()};
async function receiveExperiment(version){
 let offset=0,total=null,digest=null;const chunks=[];
 for(;;){const p=await call('context',{offset,result_version:version});
  if(p.job!==job||p.result_version!==version||p.offset!==offset||!Number.isInteger(p.total)||p.total<1||p.total>32*1024**2||total!==null&&p.total!==total||digest!==null&&p.sha256!==digest||!/^[a-f0-9]{64}$/.test(p.sha256))throw Error('HUB_CONTEXT_INTEGRITY');
  const bytes=Uint8Array.from(atob(p.chunk),c=>c.charCodeAt(0));if(!bytes.length||bytes.length>32768||p.next_offset!==offset+bytes.length||p.next_offset>p.total)throw Error('HUB_CONTEXT_INTEGRITY');chunks.push(bytes);total=p.total;digest=p.sha256;offset=p.next_offset;if(offset===total)break;
 }
 const blob=new Blob(chunks);if(await FluxSD.hashBlob(blob)!==digest)throw Error('HUB_CONTEXT_CHECKSUM');const value=JSON.parse(await blob.text());FluxExperiment.validate(value);return value;
}
