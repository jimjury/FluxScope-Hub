/* Shared resource semantics. Transport, scoring and task execution stay independent. */
(()=>{
 'use strict';
 const builtins={soc:{id:'soc',label:'SOC 估计',axisOrigin:1,resourceFilters:['dataset','temperature','condition','kind']},soh:{id:'soh',label:'SOH 估计',axisOrigin:0,connectSparsePrediction:true,resourceFilters:['dataset']}};
 const text=value=>typeof value==='string'?value:'';
 function profile(value){
  const raw=typeof value==='string'?value:value&&Object.hasOwn(value,'task_profile')?value.task_profile:value?.metadata?.task_profile;
  if(raw===undefined||raw===null)return 'soc'; // Only an absent legacy declaration uses the old default.
  const id=typeof raw==='string'?raw:raw?.id;
  return typeof id==='string'&&/^[a-z][a-z0-9_-]{0,47}$/.test(id)?id:'unclassified';
 }
 function label(id,value){return builtins[id]?.label||text(value?.task_label)||text(value?.task_profile?.label)|| (id==='unclassified'?'未分类':id);}
 function clean(value){return text(value).replace(/\s*\[[a-f0-9]{6,64}\](?=(?:\.flux)?\.json$|$)/i,'').replace(/(?:\.flux)?\.json$/i,'');}
 function options(rows,key,accept=()=>true){return [...new Set(rows.filter(accept).map(key).filter(Boolean))].sort((a,b)=>String(a).localeCompare(String(b),'zh-CN',{numeric:true}));}
 function matches(row,{task='',category='',collection='',query=''}={}){
  return (!task||profile(row)===task)&&(!category||row.category===category)&&(!collection||row.collection===collection)&&
   query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean).every(q=>[row.name,row.original_id,row.collection,row.dataset_name,row.temperature,row.condition,row.kind,row.model_name,label(profile(row),row)].join(' ').toLocaleLowerCase().includes(q));
 }
 window.FluxCatalog=Object.freeze({profile,label,clean,options,matches,profiles:Object.freeze(builtins)});
})();
