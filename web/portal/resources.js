const $=id=>document.getElementById(id);let p=1,pages=1,busy=false,query='',cache=new Map(),last=null;
const labels={path:'数据 / 权重',config:'模型配置',scaler:'归一化参数',plugin_path:'模型代码',parquet:'Parquet 数据'};
function fmt(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'}
function render(r){const list=$('list');list.replaceChildren();
 for(const x of r.items){const row=document.createElement('article');row.className='resource-row';const desc=document.createElement('div');desc.className='resource-desc';
 const name=document.createElement('strong');name.textContent=x.name||x.original_id;name.title=name.textContent;desc.append(name);
 const meta=document.createElement('small');meta.textContent=[x.collection,x.temperature,x.condition,x.kind==='raw'?'原始数据':x.kind==='normalized'?'处理数据':x.kind,x.mode,x.data_kind,x.original_id].filter(v=>v!==undefined&&v!==null&&v!=='').join(' · ');desc.append(meta);row.append(desc);
 const actions=document.createElement('div');actions.className='resource-files';
 const files=Object.entries(x.files||{}).sort((a,b)=>(b[0]==='parquet')-(a[0]==='parquet'));
 for(const [role,file] of files){const a=document.createElement('a');a.className='resource-download';a.href='/api/hub/blob?sha='+encodeURIComponent(file.sha256);a.download=file.name;a.title=file.name;
 const ext=(file.name.split('.').pop()||'').toUpperCase();const label=role==='path'?(r.group==='weights'?'权重':r.group==='datasets'?'原始数据':'文件'):labels[role]||role;
 a.textContent=label+' · '+ext+' · '+fmt(file.size);a.addEventListener('click',e=>{if(busy){e.preventDefault();return;}if(!confirm('下载 '+label+' ('+fmt(file.size)+')？设备一次只传输一个文件。')){e.preventDefault();return;}busy=true;lock();$('message').textContent='下载已交给浏览器；设备正在传输时请勿重复操作。';watchDownload();});actions.append(a)}
 if(!files.length){const n=document.createElement('small');n.textContent='内置模型 · 在本地专业版选择';actions.append(n)}row.append(actions);list.append(row)}
 p=r.page;pages=r.pages;last=r;$('page').textContent=p+' / '+pages+' · '+r.total+' 项';$('message').textContent='数据 '+r.counts.datasets+' · 模型 '+r.counts.models+' · 权重 '+r.counts.weights+(r.total?'':' · 无匹配资源');}
function lock(){for(const id of ['load','group','search','find','prev','next'])$(id).disabled=busy;$('prev').disabled=busy||p<=1;$('next').disabled=busy||p>=pages;}
async function watchDownload(){let attempts=0,started=false;while(attempts++<300){await new Promise(r=>setTimeout(r,1500));try{const r=await fetch('/api/device/status',{cache:'no-store'});const s=await r.json();if(s.busy)started=true;if(!s.busy&&(started||attempts>=4))break;}catch(e){}}busy=false;lock();$('message').textContent='请在浏览器下载记录中检查文件是否完整；下载失败时可查看连接诊断。';}
async function load(page=1,force=false){if(busy)return;const group=$('group').value,key=group+'|'+query+'|'+page;if(!force&&cache.has(key)){render(cache.get(key));lock();return}
 busy=true;lock();$('message').textContent='正在读取第 '+page+' 页…';const start=performance.now();
 const ctrl=new AbortController(),t=setTimeout(()=>ctrl.abort(),35000);
 try{const r=await fetch('/api/hub/resources?group='+group+'&page='+page+'&limit=8&view=compact&q='+encodeURIComponent(query.slice(0,60)),{cache:'no-store',signal:ctrl.signal});
 if(!r.ok)throw Error('HTTP '+r.status+' · '+(await r.text()).slice(0,240));const data=await r.json();if(!data.paged||!Array.isArray(data.items))throw Error('HUB_VERSION · 资源服务不兼容');
 cache.set(key,data);if(cache.size>30)cache.delete(cache.keys().next().value);render(data);$('message').textContent+=' · '+((performance.now()-start)/1000).toFixed(1)+' s';
 }catch(e){if(last&&last.group!==group){$('list').replaceChildren();p=1;pages=1;$('page').textContent='—';last=null;}$('message').textContent='读取失败 ['+(e.name==='AbortError'?'HUB_TIMEOUT':'HUB_REQUEST')+'] '+(e.name==='AbortError'?'请求超时':e.message)+(last?' · 下方为上次成功结果':'')+'。可刷新重试或打开连接诊断。'}
 finally{clearTimeout(t);busy=false;lock()}}
 $('load').onclick=()=>{query=$('search').value.trim();cache.clear();load(1,true)};$('group').onchange=()=>{p=1;pages=1;last=null;$('list').replaceChildren();$('page').textContent='—';load(1)};$('find').onclick=()=>{query=$('search').value.trim();load(1)};$('search').onkeydown=e=>{if(e.key==='Enter')$('find').click()};$('prev').onclick=()=>load(p-1);$('next').onclick=()=>load(p+1);load();