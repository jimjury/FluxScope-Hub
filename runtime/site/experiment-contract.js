/* Shared data contract: complete domain, original inference samples, immutable keys. */
'use strict';
globalThis.FluxExperiment=(()=>{
 const finite=x=>typeof x==='number'&&Number.isFinite(x);
 function validate(c){
  if(c?.format!=='fluxscope.experiment.v1'||c.task_profile?.id!=='soh'||c.task_profile.group_column!=='segment'||c.task_profile.key_column!=='Cycle'||c.task_profile.display_column!=='display_index')throw Error('实验声明无效');
  if(!Array.isArray(c.features)||!c.features.length||c.features.length>128||c.features.some(f=>typeof f!=='string'||!f.trim())||new Set(c.features).size!==c.features.length)throw Error('实验输入声明无效');
  if(!Array.isArray(c.display_groups)||!c.display_groups.length||c.display_groups.length>200||!Array.isArray(c.data)||!c.data.length||c.data.length>250000)throw Error('实验规模无效');
  const groups=new Map();let total=0;
  for(const g of c.display_groups){
   if(typeof g.id!=='string'||!/^[A-Za-z0-9_-]{1,64}$/.test(g.id)||groups.has(g.id)||!Array.isArray(g.rows)||!g.rows.length)throw Error('片段为空或重复');
   const keys=new Set();for(const r of g.rows){if(!finite(r.key)||keys.has(r.key)||!Array.isArray(r.features)||r.features.length!==c.features.length||!r.features.every(finite)||r.truth!=null&&!finite(r.truth))throw Error('完整展示数据无效');keys.add(r.key)}
   total+=g.rows.length;if(total>1000000)throw Error('完整展示超过一百万点');groups.set(g.id,g);
  }
   const seen=new Set();for(const r of c.data){const g=groups.get(r.segment),key=JSON.stringify([r.segment,r.Cycle]);if(!g||!Number.isInteger(r.display_index)||r.display_index<0||r.display_index>=g.rows.length||!finite(r.Cycle)||g.rows[r.display_index].key!==r.Cycle||seen.has(key)||!c.features.every((f,i)=>finite(r[f])&&r[f]===g.rows[r.display_index].features[i])||r.SOH!=null&&!finite(r.SOH))throw Error('推理样本与完整展示位置不匹配');seen.add(key)}
  return c;
 }
 function select(c,ids){const known=new Set(c.display_groups.map(g=>g.id));if(!Array.isArray(ids)||!ids.length||new Set(ids).size!==ids.length||ids.some(x=>typeof x!=='string'||!known.has(x)))throw Error('请选择有效且不重复的片段');const set=new Set(ids),rows=c.data.filter(r=>set.has(r.segment));if(new Set(rows.map(r=>r.segment)).size!==set.size)throw Error('所选片段没有原始推理样本');return {rows};}
 return {validate,select};
})();
