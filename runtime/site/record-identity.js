/* Data identity only. Exact exported archive bytes retain their independent SHA256. */
(()=>{'use strict';
 const format='fluxscope.record-content.v1',execution=['model_id','weight_id','dataset_id','mapping','targets','target_column','target_factor','input_kind','time_column','axis_column','sample_interval','warmup','max_points','group_selection','format','capture_only'];
 const modelFields=['id','name','architecture','adapter','features','outputs','output_factor','output_name','output_unit','task_profile','feature_units','options'];
 const choose=(v,keys)=>Object.fromEntries(keys.filter(k=>Object.hasOwn(v,k)).map(k=>[k,v[k]]));
 function projection(record){const primary=(record.request?.model?.outputs||[{id:'prediction'}])[0].id,single=(record.request?.model?.outputs||[primary]).length===1;const points=record.points.map(p=>{const o=p.outputs;if(single&&o&&Object.keys(o).length===1&&o[primary]&&Object.entries(o[primary]).every(([k,v])=>Object.hasOwn(p,k)&&FluxWorkflow.stable(v)===FluxWorkflow.stable(p[k]))){const value={...p};delete value.outputs;return value;}return p;});return {format,id:record.id,status:record.status,request:choose(record.request||{},execution),model:choose(record.request?.model||{},modelFields),resources:(record.manifest?.resources||[]).map(r=>choose(r,['role','id','name','sha256','declaration','metadata'])),points};}
 const compare=(a,b)=>{const x=[...a].map(c=>c.codePointAt(0)),y=[...b].map(c=>c.codePointAt(0));for(let i=0;i<Math.min(x.length,y.length);i++)if(x[i]!==y[i])return x[i]-y[i];return x.length-y.length;};
 async function digest(record,{signal,onProgress=()=>{}}={}){
  const h=new FluxSD.SHA256(),encoder=new TextEncoder(),buffer=new Uint8Array(65536);let used=0;
  function put(bytes){for(let at=0;at<bytes.length;){const n=Math.min(bytes.length-at,buffer.length-used);buffer.set(bytes.subarray(at,at+n),used);used+=n;at+=n;if(used===buffer.length){h.update(buffer);used=0;}}}
  const tag=v=>put(Uint8Array.of(v.charCodeAt(0))),size=n=>{const bytes=new Uint8Array(4);new DataView(bytes.buffer).setUint32(0,n,true);put(bytes);};
  function value(v,depth=0){
   if(depth>40)throw Error('记录结构层级过深');signal?.throwIfAborted();
   if(v===null)tag('N');else if(typeof v==='boolean')tag(v?'T':'F');else if(typeof v==='number'){if(!Number.isFinite(v))throw Error('记录数值无效');tag('D');const bytes=new Uint8Array(8);new DataView(bytes.buffer).setFloat64(0,v===0?0:v,true);put(bytes);}
   else if(typeof v==='string'){for(const c of v){const p=c.codePointAt(0);if(p>=0xd800&&p<=0xdfff)throw Error('记录字符无效');}const bytes=encoder.encode(v);tag('S');size(bytes.length);put(bytes);}
   else if(Array.isArray(v)){tag('A');size(v.length);for(const item of v)value(item,depth+1);}
   else if(v&&typeof v==='object'){const keys=Object.keys(v).sort(compare);tag('O');size(keys.length);for(const key of keys){value(key,depth+1);value(v[key],depth+1);}}
   else throw Error('记录内容类型无效');
  }
  put(encoder.encode(format+'\n'));const data=projection(record),keys=Object.keys(data).sort(compare);tag('O');size(keys.length);
  for(const key of keys){value(key,1);if(key!=='points')value(data[key],1);else{tag('A');size(data.points.length);for(const [i,p] of data.points.entries()){value(p,2);if(i%512===511){onProgress({done:i+1,total:data.points.length});await new Promise(resolve=>setTimeout(resolve,0));}}}}
  if(used)h.update(buffer.subarray(0,used));return h.hex();
 }
 window.FluxRecordIdentity={format,projection,digest};
})();
