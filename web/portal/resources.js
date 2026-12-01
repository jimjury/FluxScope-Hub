const $=id=>document.getElementById(id);let page=1,busy=false,rows=[],current=null,query='',pages=1;
const labels={config:'模型配置',scaler:'归一化参数',plugin_path:'模型代码',parquet:'Parquet 数据'};
const pageSize=12;
function fmt(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'}
function lock(v){busy=v;for(const id of ['group','search','find','load','auth-load'])$(id).disabled=v;$('prev').disabled=v||page<=1;$('next').disabled=v||page>=pages}
function render(){
 const filtered=rows.filter(x=>!query||[x.name,x.original_id,x.collection,x.temperature,x.condition,x.kind].join(' ').toLowerCase().includes(query));
 pages=Math.max(1,Math.ceil(filtered.length/pageSize));page=Math.max(1,Math.min(page,pages));const list=$('list');list.replaceChildren();
 for(const x of filtered.slice((page-1)*pageSize,page*pageSize)){
   const row=document.createElement('article');row.className='resource-row';const desc=document.createElement('div');desc.className='resource-desc';
   const title=document.createElement('strong');title.textContent=x.name||x.original_id;desc.append(title);
   const meta=document.createElement('small');meta.textContent=[x.collection,x.temperature,x.condition,x.kind==='raw'?'原始数据':x.kind==='normalized'?'处理数据':x.kind,x.original_id,x.transport_reason?.startsWith('PARQUET_')?'CSV 回退 · '+x.transport_reason:''].filter(v=>v!==undefined&&v!==null&&v!=='').join(' · ');desc.append(meta);row.append(desc);
   const actions=document.createElement('div');actions.className='resource-files';
   for(const [role,file] of Object.entries(x.files||{})){
     const a=document.createElement('a');a.className='resource-download';a.href=Cloud.direct?'#':'/api/hub/blob?sha='+encodeURIComponent(file.sha256);a.download=file.name;a.title=file.name;
     const label=role==='path'?(current.group==='weights'?'权重':x.kind==='normalized'?'处理数据':'原始数据'):(labels[role]||role);
     a.textContent=label+' · '+file.name.split('.').pop().toUpperCase()+' · '+fmt(file.size);
     a.onclick=async e=>{
       if(busy){e.preventDefault();return}
       if(Cloud.direct){e.preventDefault();lock(true);const t=performance.now();$('message').textContent='直连下载并校验 '+file.name;
         try{await Cloud.download(file);$('message').textContent='下载校验通过 · '+fmt(file.size)+' · '+((performance.now()-t)/1000).toFixed(2)+' 秒'}
         catch(err){$('message').textContent=String(err)}finally{lock(false)}
       }else{if(!confirm('通过 ESP32 下载 '+label+'（'+fmt(file.size)+'）？')){e.preventDefault();return}lock(true);$('message').textContent='USB 转发下载中';watch()}
     };actions.append(a)
   }
   if(!actions.children.length){const n=document.createElement('small');n.textContent='内置模型定义';actions.append(n)}
   row.append(actions);list.append(row);
 }
 $('page').textContent=page+' / '+pages+' · '+filtered.length+' 项';lock(false)
}
async function watch(){let seen=false;for(let i=0;i<300;i++){await new Promise(r=>setTimeout(r,1000));try{const s=await (await fetch('/api/device/status',{cache:'no-store'})).json();seen=seen||s.busy;if(!s.busy&&(seen||i>=3))break}catch(e){}}$('message').textContent='查看浏览器下载记录；如未完成请重试或使用电脑直连。';lock(false)}
async function load(force=false){if(busy)return;lock(true);const t=performance.now();$('message').textContent='读取整组目录（首次需要联网）…';
 try{current=await Cloud.group($('group').value,force);rows=current.items;page=1;query=$('search').value.trim().toLowerCase();render();$('message').textContent='数据 '+current.counts.datasets+' · 模型 '+current.counts.models+' · 权重 '+current.counts.weights+' · 目录 '+((performance.now()-t)/1000).toFixed(2)+' 秒'}
 catch(e){rows=[];current=null;$('list').replaceChildren();$('page').textContent='—';page=pages=1;$('message').textContent=String(e)}finally{lock(false)}
}
$('group').onchange=()=>load();$('load').onclick=()=>load(true);$('find').onclick=()=>{if(!busy&&current){query=$('search').value.trim().toLowerCase();page=1;render()}};$('search').onkeydown=e=>{if(e.key==='Enter')$('find').click()};
$('prev').onclick=()=>{if(!busy&&current){page--;render()}};$('next').onclick=()=>{if(!busy&&current){page++;render()}};
if(Cloud.direct){$('mode').textContent='电脑 HTTPS 直连 · 不经过 ESP32';$('home').href='/workspace.html'}
lock(false);Cloud.setup(()=>load(true));
