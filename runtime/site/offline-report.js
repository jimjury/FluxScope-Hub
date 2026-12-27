/* Standalone reports reuse the production checksum and saved samples. */
(()=>{'use strict';
 function main(){
  const get=id=>document.getElementById(id);
  try{
   const packet=JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(get('fluxscope-data').textContent),c=>c.charCodeAt(0))));
   if(packet.format!=='fluxscope.result.v2'||typeof packet.record_json!=='string'||new SHA256().update(new TextEncoder().encode(packet.record_json)).hex()!==packet.sha256)throw Error('报告摘要不符，请重新导出');
   const r=JSON.parse(packet.record_json),m=r.request.model,points=r.points,targets=m.outputs||[{id:'prediction',label:m.output_name||'预测值',unit:m.output_unit||''}],inputs=m.features||[],context=r.experiment_context,groups=context?.display_groups?.filter(g=>!r.request.group_selection||r.request.group_selection.includes(g.id))||[...new Set(points.map(p=>p.group).filter(Boolean))].map(id=>({id,label:id}));
   get('name').textContent=m.name||'运行结果';get('scope').textContent=({completed:'已完成',stopped:'已停止',failed:'失败',interrupted:'中断'}[r.status]||r.status)+' · '+points.length+' 个保存样本'+(r.display_sample?' · 抽样结果':' · 完整保存结果');
   for(const t of targets)if(points.some(p=>Number.isFinite((p.outputs?.[t.id]||(t.id===targets[0].id?p:{})).prediction)))get('target').add(new Option(t.label||t.id,'out:'+t.id));
   for(const [i,name] of inputs.entries())get('target').add(new Option(name,'input:'+i));
   for(const g of groups)get('group').add(new Option(g.label||g.id,g.id));get('groupLabel').hidden=!groups.length;
   function values(){
    const [kind,id]=get('target').value.split(':'),spec=targets.find(t=>t.id===id),group=get('group').value,byKey=new Map(points.filter(p=>!group||p.group===group).map(p=>[String(p.sample_key??p.row),p]));
    const display=context?.display_groups?.find(g=>g.id===group);
    if(display)return display.rows.map(p=>{const actual=byKey.get(String(p.key)),out=actual?.outputs?.[id]||(id===targets[0].id?actual:{});return {x:Number(p.key),prediction:kind==='input'?p.features?.[Number(id)]:out?.prediction,truth:kind==='input'?null:p.truth==null?null:p.truth*(r.request.targets?.[id]?.factor??100)};});
    return points.filter(p=>!group||p.group===group).map(p=>{const out=p.outputs?.[id]||(id===targets[0].id?p:{});return {x:Number.isFinite(p.axis_x)?p.axis_x:p.row,prediction:kind==='input'?p.features[Number(id)]:out.prediction,truth:kind==='input'?null:out.truth};});
   }
   function draw(){
    const canvas=get('chart'),ctx=canvas.getContext('2d'),rows=values();ctx.clearRect(0,0,canvas.width,canvas.height);let xmin=Infinity,xmax=-Infinity,lo=Infinity,hi=-Infinity;
    for(const p of rows){if(!Number.isFinite(p.x))continue;xmin=Math.min(xmin,p.x);xmax=Math.max(xmax,p.x);for(const v of [p.prediction,p.truth])if(Number.isFinite(v)){lo=Math.min(lo,v);hi=Math.max(hi,v);}}
    if(!Number.isFinite(lo)){get('plotStatus').textContent='没有可绘制的保存数值';return;}get('plotStatus').textContent=rows.length+' 个原始坐标 · '+(context?'保留完整展示域与原测试位置':'保存样本行号');
    const x=v=>58+(v-xmin)/(xmax-xmin||1)*(canvas.width-82),y=v=>canvas.height-38-(v-lo)/(hi-lo||1)*(canvas.height-68);ctx.font='15px system-ui';ctx.fillStyle='#38584e';ctx.fillText(String(xmin),58,canvas.height-12);ctx.fillText(String(xmax),canvas.width-78,canvas.height-12);ctx.fillText(Number(hi.toPrecision(5)),4,28);ctx.fillText(Number(lo.toPrecision(5)),4,canvas.height-38);
    for(const [field,color,dash] of [['truth','#ac702c',[6,4]],['prediction','#17694d',[]]]){ctx.strokeStyle=color;ctx.lineWidth=2;ctx.setLineDash(dash);ctx.beginPath();let open=false;for(const p of rows){if(!Number.isFinite(p[field])||!Number.isFinite(p.x)){open=false;continue;}if(open)ctx.lineTo(x(p.x),y(p[field]));else ctx.moveTo(x(p.x),y(p[field]));open=true;}ctx.stroke();ctx.setLineDash([]);for(const p of rows)if(Number.isFinite(p[field])&&Number.isFinite(p.x)){ctx.beginPath();ctx.arc(x(p.x),y(p[field]),2,0,2*Math.PI);ctx.fillStyle=color;ctx.fill();}}
   }
   get('target').onchange=draw;get('group').onchange=draw;draw();get('details').textContent=JSON.stringify({manifest:r.manifest,summary:r.summary,request:r.request},null,2);
   get('download').onclick=()=>{const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(packet)],{type:'application/json'}));a.href=url;a.download='FluxScope-result.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  }catch(error){get('scope').textContent=error.message;get('download').disabled=true;get('chart').hidden=true;}
 }
 window.FluxOfflineReport=packet=>{
  const bytes=new TextEncoder().encode(JSON.stringify(packet));let encoded='';for(let i=0;i<bytes.length;i+=8192)encoded+=String.fromCharCode(...bytes.subarray(i,i+8192));
  const html=['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'nonce-flux-view\'; style-src \'unsafe-inline\'"><title>运行结果</title><style>body{font:16px system-ui;color:#173d35;background:#f5f7f4;max-width:1000px;margin:20px auto;padding:16px}*{box-sizing:border-box}h1{font-size:24px;overflow-wrap:anywhere}canvas{width:100%;background:white;border:1px solid #dce4df;border-radius:12px}button,select{font:inherit;min-height:48px;max-width:100%;padding:8px}label{display:grid;gap:8px;min-width:0}#controls{display:flex;gap:16px;flex-wrap:wrap;align-items:end;margin:16px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{min-height:44px;padding:12px 0}[hidden]{display:none!important}</style><h1 id="name">运行结果</h1><p id="scope"></p><div id="controls"><label>曲线<select id="target"></select></label><label id="groupLabel">片段<select id="group"></select></label><button id="download">下载结果 JSON</button></div><canvas id="chart" width="1000" height="400" aria-label="保存的预测与输入曲线"></canvas><p>绿色：预测或输入 · 棕色虚线：真实值</p><p id="plotStatus"></p><details><summary>来源与统计</summary><pre id="details"></pre></details><script id="fluxscope-data" type="application/octet-stream">',btoa(encoded),'</script><script nonce="flux-view">',FluxSD.hashSource(),';(',main.toString(),')();</script></html>'];
  const blob=new Blob(html,{type:'text/html;charset=utf-8'});if(blob.size>32*1024**2)throw Error('离线报告超过32MiB，请使用CSV导出');return blob;
 };
})();
