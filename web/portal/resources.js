const $=id=>document.getElementById(id);let page=1,busy=false,current=null,query='',pages=1;
const labels={config:'模型配置',scaler:'归一化参数',plugin_path:'模型代码',parquet:'Parquet 数据',browser_model:'浏览器模型'};
const pageSize=12;
function fmt(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'}
function lock(v){busy=v;for(const id of ['group','search','find','load','auth-load'])$(id).disabled=v;$('prev').disabled=v||page<=1;$('next').disabled=v||page>=pages}
function render(){
 const list=$('list');list.replaceChildren();
 const offset=((page-1)%2)*pageSize;
 for(const x of current.items.slice(offset,offset+pageSize)){
   const row=document.createElement('article');row.className='resource-row';const desc=document.createElement('div');desc.className='resource-desc';
   const title=document.createElement('strong');title.textContent=x.name||x.original_id;desc.append(title);
   const meta=document.createElement('small');meta.textContent=[x.collection,x.temperature,x.condition,x.kind==='raw'?'原始数据':x.kind==='normalized'?'处理数据':x.kind,x.original_id,x.browser_status==='BROWSER_NOT_PREPARED'?'浏览器模型未准备':x.browser_status==='BROWSER_UNSUPPORTED'?'使用云端推理':null,x.transport_reason?.startsWith('PARQUET_')?'CSV 回退 · '+x.transport_reason:''].filter(v=>v!==undefined&&v!==null&&v!=='').join(' · ');desc.append(meta);row.append(desc);
   const actions=document.createElement('div');actions.className='resource-files';
   for(const [role,file] of Object.entries(x.files||{})){
     const a=document.createElement('a');a.className='resource-download';a.href=Cloud.direct?'#':'/api/hub/blob?sha='+encodeURIComponent(file.sha256);a.download=file.name;a.title=file.name;
     const label=role==='path'?(current.group==='weights'?'权重':x.kind==='normalized'?'处理数据':'原始数据'):(labels[role]||role);
     a.textContent=label+' · '+(role==='browser_model'?'FLUX.JSON':file.name.split('.').pop().toUpperCase())+' · '+fmt(file.size);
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
 $('page').textContent=page+' / '+pages+' · '+current.total+' 项';if(!list.children.length)list.textContent='没有匹配资源';
}
async function watch(){let seen=false;for(let i=0;i<300;i++){await new Promise(r=>setTimeout(r,1000));try{const s=await (await fetch('/api/device/status',{cache:'no-store'})).json();seen=seen||s.busy;if(!s.busy&&(seen||i>=3))break}catch(e){}}$('message').textContent='查看浏览器下载记录；如未完成请重试或使用电脑直连。';lock(false)}
async function load(target=1,force=false,term=query){
 if(busy)return;lock(true);const t=performance.now(),name=$('group').value;
 $('message').textContent='读取'+({datasets:'数据',models:'模型',weights:'权重'}[name])+'目录…';
 try{
   const next=await Cloud.page(name,Math.ceil(target/2),term,force);
   current=next;query=term;pages=Math.max(1,Math.ceil(next.total/pageSize));page=Math.min(Math.max((next.page-1)*2+1,target),pages);
   render();$('message').textContent='数据 '+next.counts.datasets+' · 模型 '+next.counts.models+' · 权重 '+next.counts.weights+' · 目录 '+((performance.now()-t)/1000).toFixed(2)+' 秒';
 }catch(e){
   // Do not erase a usable page on a failed navigation or refresh.
   if(!current||current.group!==name){current=null;page=pages=1;$('list').replaceChildren();$('page').textContent='—'}
   $('message').textContent=String(e)+' · 可刷新重试，或在电脑有网时使用直连';
 }finally{lock(false)}
}
$('group').onchange=()=>load(1,false,$('search').value.trim().toLowerCase());
$('load').onclick=()=>load(current&&current.group===$('group').value?page:1,true,$('search').value.trim().toLowerCase());
$('find').onclick=()=>load(1,false,$('search').value.trim().toLowerCase());
$('search').onkeydown=e=>{if(e.key==='Enter')$('find').click()};
$('prev').onclick=()=>{if(!busy&&current&&page>1)load(page-1)};
$('next').onclick=()=>{if(!busy&&current&&page<pages)load(page+1)};
if(Cloud.direct){$('mode').textContent='电脑 HTTPS 直连 · 不经过 ESP32';$('home').href='/pc.html';$('home').textContent='工作台'}
lock(false);Cloud.setup(()=>load(1,true,''));
