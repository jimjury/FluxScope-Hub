/* A browser receipt records only an opaque identity and a digest of the intent. */
(()=>{'use strict';
 const key=()=> 'FluxScope:submission:v1:'+location.pathname+':'+(window.FLUX_TASK_PROFILE?.id||'soc');
 function pending(){const raw=localStorage.getItem(key());if(!raw)return null;const value=JSON.parse(raw);if(!/^[a-f0-9]{32}$/.test(value.id||'')||!/^[a-f0-9]{64}$/.test(value.intent||''))throw Error('提交记录无效，请在运行档案核对后清除');return value;}
 function remember(value){if(value)localStorage.setItem(key(),JSON.stringify(value));else localStorage.removeItem(key());dispatchEvent(new Event('fluxscope-submission-change'));}
 async function lookup(value){return apiRaw('/api/submission?id='+value.id,undefined,10000);}
 async function start(body,send){
  const queued=!!body._queue_submission;delete body._queue_submission;
  const previous=pending();if(queued){if(previous)throw Error('请先在运行档案查询未确认的提交');return send();}
  const intent=await FluxSD.hashBlob(new Blob([FluxWorkflow.stable({...FluxWorkflow.request(body),python:body.python||'',scaler_path:body.scaler_path||'',trusted_model:!!body.trusted_model})]));
  if(previous&&previous.intent!==intent)throw Error('仍有未确认的提交，请先在运行档案查询原任务');
  if(previous){body.submission_id=previous.id;const found=await lookup(previous);if(found.found){remember(null);return {id:found.id,status:found.status,recovered:true};}}
  body.submission_id=previous?.id||body.submission_id||FluxWorkflowUI.newId();const receipt={id:body.submission_id,intent};remember(receipt);
  try{const result=await send();remember(null);return result;}
  catch(error){
   if(Number.isFinite(error.status)&&error.status<500){remember(null);throw error;}
   try{const found=await lookup(receipt);if(found.found){remember(null);return {id:found.id,status:found.status,recovered:true};}}catch{}
   const unresolved=Error('提交结果未确认，请在运行档案查询原任务');unresolved.submission_unknown=true;throw unresolved;
  }
 }
 let controls;
 function render(){
  const bar=document.getElementById('workflowHistoryActions');if(!bar)return;
  let value;try{value=pending();}catch(error){toast(error.message,true);return;}
  if(!value){controls?.remove();controls=null;return;}if(controls)return;
  controls=document.createElement('div');controls.className='tool-actions';controls.id='pendingSubmissionActions';const query=document.createElement('button'),clear=document.createElement('button');query.type=clear.type='button';query.className=clear.className='secondary';query.id='queryPendingSubmission';query.textContent='查询原任务';clear.textContent='清除提交记录';
  query.onclick=async()=>{query.disabled=true;try{const value=pending();if(!value)return;const found=await lookup(value);if(found.found){remember(null);await loadRun(found.id);}else toast('未发现已创建的任务；重新提交原配置会沿用原提交编号');}catch(error){toast(error.message,true);}finally{query.disabled=false;}};
  clear.onclick=()=>{if(confirm('清除此浏览器的未确认提交记录？这不会停止或删除服务器上可能已创建的任务，请先核对运行档案。'))remember(null);};controls.append(query,clear);bar.after(controls);
 }
 function init(){if(typeof S==='undefined'||!S.token||!document.getElementById('workflowHistoryActions')){setTimeout(init,100);return;}render();}
 window.FluxSubmission={start,hasPending:()=>!!pending()};addEventListener('fluxscope-submission-change',render);init();
})();
