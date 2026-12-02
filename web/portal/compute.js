const $=id=>document.getElementById(id);let models=[],weights=[],data=[],busy=false,job=null,result=null,polling=false,ready=false,transferringFull=false;
try{const saved=sessionStorage.getItem('fluxscope-remote-job');if(/^[a-f0-9]{32}$/.test(saved||'')){job=saved;$('job-id').value=job}}catch(e){}
const terminal=['completed','stopped','failed','interrupted'];
const traceVisibility={pred:true,truth:true,warm:true};
function syncTrace(){for(const k of Object.keys(traceVisibility))$('show-'+k).setAttribute('aria-pressed',String(traceVisibility[k]));$('show-warm').disabled=!result||!Number.isInteger(result.warmup)||result.warmup<=0||!traceVisibility.pred;}
for(const k of Object.keys(traceVisibility))$('show-'+k).onclick=()=>{traceVisibility[k]=!traceVisibility[k];syncTrace();if(result)show(result)};
function optionList(id,list){const node=$(id),old=node.value;node.replaceChildren();for(const x of list){const o=document.createElement('option');o.value=x.id;o.textContent=[x.name||x.original_id,x.collection,x.temperature,x.condition].filter(v=>v!==undefined&&v!==null&&v!=='').join(' · ');node.append(o)}if(list.some(x=>x.id===old))node.value=old}
function selection(){
 const m=models.find(x=>x.id===$('model').value),w=weights.find(x=>x.id===$('weight').value);
 const ds=data.filter(x=>m?.features?.every(f=>x.columns?.includes(f)));
 optionList('data',ds);
 if(w){const match=ds.find(x=>x.dataset===w.dataset&&String(x.temperature)===String(w.temperature)&&x.condition===w.condition);if(match)$('data').value=match.id}
 describe();
}
function describe(){const m=models.find(x=>x.id===$('model').value),w=weights.find(x=>x.id===$('weight').value),d=data.find(x=>x.id===$('data').value);$('selection').textContent=m&&w&&d?'输入：'+m.features.join(' / ')+' · '+d.rows+' 点 · 真值：'+(d.target||'未绑定')+' · 暖启动 '+(w.warmup??d.warmup??0)+' 点 · CPU 全速 · 完整序列':'请选择匹配的资源';lock(busy)}
function modelChange(){const m=models.find(x=>x.id===$('model').value);optionList('weight',weights.filter(w=>m&&w.model_id===m.original_id&&w.model_signature===m.signature));selection()}
function lock(v){busy=v;for(const id of ['model','weight','data','compute-token','reload','auth-load'])$(id).disabled=v||polling;$('start').disabled=v||polling||!ready||!$('weight').value||!$('data').value;$('job-id').disabled=v||polling;$('resume').disabled=v||polling||!(/^[a-f0-9]{32}$/.test($('job-id').value.trim()));$('cancel').disabled=v||!job||!polling;$('save').disabled=!result||transferringFull;$('open-full').disabled=!result?.full_available||v||transferringFull}
async function load(force=false){if(busy||polling)return;lock(true);ready=false;$('message').textContent='加载模型、权重和处理数据目录…';
 try{const m=await Cloud.group('models',force),w=await Cloud.group('weights',force),d=await Cloud.group('datasets',force);
 models=m.items.filter(x=>(x.adapter||'builtin')==='builtin'&&!x.files?.plugin_path);weights=w.items;data=d.items.filter(x=>x.kind==='normalized');optionList('model',models);ready=true;modelChange();$('message').textContent='资源就绪。请输入独立推理令牌。'}
 catch(e){$('message').textContent=String(e)}finally{lock(false)}
}
async function call(action,extra={}){const token=$('compute-token').value.trim();if(!token)throw Error('请输入独立推理令牌');return Cloud.call('jobs',{body:{action,job,compute_token:token,...extra},timeout:45000})}
function newId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
async function poll(){if(polling)return;polling=true;lock(false);
 try{while(polling){await new Promise(r=>setTimeout(r,Cloud.direct?2500:5000));if(!polling)break;lock(true);let info;try{info=await call('status');$('message').textContent='任务 '+job.slice(0,8)+' · '+info.status+(info.total?' · '+(info.processed??'计算中')+' / '+info.total:'');
 if(terminal.includes(info.status)){if(['completed','stopped'].includes(info.status)){result=await call('result');show(result);if(result.full_available)await openFull()}else $('message').textContent=info.error||info.status;break}
 }finally{lock(false)}}}catch(e){$('message').textContent=String(e)+' · 可点击查询 / 恢复结果（不会重启任务）'}finally{polling=false;lock(false)}
}
$('model').onchange=modelChange;$('weight').onchange=selection;$('data').onchange=describe;$('reload').onclick=()=>load(true);
$('start').onclick=async()=>{if(busy||polling||!ready)return;if(!confirm('使用所选模型和权重在虚拟机执行完整推理？'))return;job=newId();$('job-id').value=job;try{sessionStorage.setItem('fluxscope-remote-job',job)}catch(e){}result=null;$('full-progress').textContent='';syncTrace();$('charts').replaceChildren();lock(true);let accepted=false;
 try{await call('start',{model:$('model').value,weight:$('weight').value,data:$('data').value});accepted=true;$('message').textContent='任务已提交'}
 catch(e){$('message').textContent=String(e)+' · 若请求中断，请先查询 / 恢复结果，避免重复任务'}finally{lock(false)}if(accepted)poll()};
$('job-id').oninput=()=>lock(busy);$('resume').onclick=()=>{if(!busy&&!polling){const value=$('job-id').value.trim();if(/^[a-f0-9]{32}$/.test(value)){job=value;poll()}}};
$('cancel').onclick=async()=>{if(busy||!job)return;if(!confirm('停止该远端任务？'))return;polling=false;lock(true);try{await call('cancel');$('message').textContent='已请求停止；点击查询 / 恢复结果查看停止后的轨迹'}catch(e){$('message').textContent=String(e)}finally{lock(false)}};
async function storeFull(record){
 const db=await new Promise((resolve,reject)=>{const request=indexedDB.open('FluxScope-browser',2);
 request.onupgradeneeded=e=>{if(e.oldVersion<1)request.result.createObjectStore('runs',{keyPath:'id'});if(e.oldVersion<2)request.result.createObjectStore('resources',{keyPath:'id'})};
 request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);request.onblocked=()=>reject(Error('请关闭其他旧版观测台后重试'))});
 try{await new Promise((resolve,reject)=>{const tx=db.transaction('runs','readwrite');tx.objectStore('runs').put(record);tx.oncomplete=resolve;tx.onabort=tx.onerror=()=>reject(tx.error||Error('保存完整结果失败'))})}finally{db.close()}
}
async function openFull(){
 if(transferringFull||!result?.full_available)return;
 transferringFull=true;lock(true);const progress=$('full-progress');
 try{
   let offset=0,record=null,points=[],total=null;
   do{
     progress.textContent='接收全量结果：'+offset+' / '+(total??result.full_rows)+' 点';
     const page=await call('full',{offset});
     if(page.job!==job||page.offset!==offset||!Number.isInteger(page.total)||page.total<0||page.total>250000||!Array.isArray(page.points)||page.points.length>2048||page.next_offset!==offset+page.points.length||page.next_offset>page.total||(offset<page.total&&!page.points.length)||page.points.some((p,i)=>p.row!==offset+i))throw Error('HUB_FULL_INTEGRITY · 全量结果不连续');
     if(offset===0){record=page.record;total=page.total;if(!record||record.id!=='RUN_remote_'+job||record.summary?.processed!==total||!record.request?.model||!record.runtime)throw Error('HUB_FULL_METADATA · 结果声明不完整')}
     if(page.total!==total||page.status!==record.status)throw Error('HUB_FULL_CHANGED · 结果已变化');
     points.push(...page.points);offset=page.next_offset;
   }while(offset<total);
   if(total!==result.full_rows||points.length!==total)throw Error('HUB_FULL_INTEGRITY · 样本数量不符');
   progress.textContent='保存 '+total+' 个完整观测点…';
   await storeFull({...record,points});progress.textContent='完整结果已保存，正在打开观测台';
   location.assign('/fluxscope/?run='+encodeURIComponent(record.id));
 }catch(e){progress.textContent=String(e)+' · 服务器原结果仍保留，可重新打开完整观测台；不需要重新推理。'}
 finally{transferringFull=false;lock(false)}
}
$('open-full').onclick=()=>{if(!busy&&!polling)openFull()};
$('save').onclick=()=>{if(!result)return;const url=URL.createObjectURL(new Blob([JSON.stringify(result)],{type:'application/json'})),a=document.createElement('a');a.href=url;a.download='FluxScope-remote-preview-'+job.slice(0,8)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)};
function show(r){const metrics=$('metrics');metrics.replaceChildren();for(const [label,value] of Object.entries({RMSE:r.metrics?.RMSE,MAE:r.metrics?.MAE,全量样本:r.full_rows,耗时秒:r.metrics?.total_wall_seconds})){const div=document.createElement('div');div.textContent=label+'：'+(Number.isFinite(value)?Number(value.toFixed(5)):'—');metrics.append(div)}$('chart-note').textContent='全量 '+r.full_rows+' 点；预览 '+r.points.length+' 点，抽样间隔 '+r.chart_stride+'。指标由全量序列计算，完整结果保存在虚拟机运行档案。';
 const charts=$('charts');charts.replaceChildren();r.outputs.forEach((o,i)=>{const series=[];if(traceVisibility.pred)series.push({col:2+i*2,label:'预测',color:'#17694d',dash:false,warm:traceVisibility.warm?0:r.warmup||0});if(traceVisibility.truth)series.push({col:3+i*2,label:'真值',color:'#b17b39',dash:true,warm:0});chart(charts,o.label+' '+(o.unit||''),r.points,series)});r.features.forEach((name,i)=>chart(charts,name+'（模型输入）',r.points,[{col:2+2*r.outputs.length+i,label:'输入',color:'#17694d',dash:false,warm:0}]));syncTrace();lock(false)}
function chart(parent,title,rows,series){const value=(r,s)=>r[0]<s.warm?null:r[s.col];const card=document.createElement('article');card.className='compute-chart';const h=document.createElement('h3');h.textContent=title;card.append(h);const caption=document.createElement('small');caption.textContent=series.map(s=>s.label).join(' / ')||'曲线已隐藏';card.append(caption);const canvas=document.createElement('canvas');canvas.width=1000;canvas.height=230;card.append(canvas);parent.append(card);const ctx=canvas.getContext('2d'),vals=rows.flatMap(r=>series.map(s=>value(r,s))).filter(Number.isFinite);if(!vals.length){ctx.fillStyle='#40594d';ctx.font='15px sans-serif';ctx.textAlign='center';ctx.fillText('当前没有可见曲线',500,115);return;}let lo=Math.min(...vals),hi=Math.max(...vals);if(lo===hi){lo-=1;hi+=1}let x0=rows[0][1],x1=rows[rows.length-1][1];if(x0===x1)x1=x0+1;const W=canvas.width,H=canvas.height;ctx.strokeStyle='#c9d6ce';ctx.beginPath();ctx.moveTo(60,12);ctx.lineTo(60,H-32);ctx.lineTo(W-15,H-32);ctx.stroke();ctx.fillStyle='#40594d';ctx.font='13px sans-serif';ctx.fillText(hi.toPrecision(5),4,20);ctx.fillText(lo.toPrecision(5),4,H-32);ctx.fillText(x0.toFixed(1)+' s',60,H-8);ctx.fillText(x1.toFixed(1)+' s',W-90,H-8);
 series.forEach(s=>{ctx.beginPath();ctx.strokeStyle=s.color;ctx.lineWidth=2;ctx.setLineDash(s.dash?[6,4]:[]);let fresh=true;for(const r of rows){const v=value(r,s);if(!Number.isFinite(v)){fresh=true;continue}const x=60+(r[1]-x0)/(x1-x0)*(W-75),y=12+(hi-v)/(hi-lo)*(H-44);if(fresh){ctx.moveTo(x,y);fresh=false}else ctx.lineTo(x,y)}ctx.stroke();ctx.setLineDash([])})}
if(Cloud.direct){$('home').href='/pc.html';$('home').textContent='工作台'};Cloud.setup(()=>load(true));lock(false);syncTrace();
