/* Shared USB proxy / direct HTTPS client. Credentials stay in page memory. */
const Cloud=(()=>{
 const direct=location.protocol==='https:'||(['127.0.0.1','localhost','[::1]'].includes(location.hostname)&&location.protocol==='http:'), cache=new Map(), pages=new Map();let token='';
 if(direct){document.querySelectorAll('header nav a[href="/network.html"]').forEach(a=>a.remove());document.querySelector('header nav')?.setAttribute('aria-label','工作台页面');}
 const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));const active=new Set();let leaving=false;addEventListener('pagehide',()=>{leaving=true;for(const c of active)c.abort()});addEventListener('pageshow',()=>{leaving=false});
 const $=id=>document.getElementById(id);
 async function call(path,options={}){
   if(leaving)throw Error('HUB_PAGE_CLOSED');const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),options.timeout||65000);active.add(ctrl);
   try{
     const headers={...(options.body?{'Content-Type':'application/json'}:{}),...(direct?{'Authorization':'Bearer '+token}:options.expectedServer?{'X-Flux-Server':options.expectedServer}:{})};
     const r=await fetch((direct?'/api/':'/api/hub/')+path,{method:options.body?'POST':'GET',headers,body:options.body?JSON.stringify(options.body):undefined,cache:'no-store',signal:ctrl.signal});
     if(!r.ok){let msg=(await r.text()).slice(0,300);const e=Error('HTTP '+r.status+' · '+msg);e.status=r.status;throw e}
     return await r.json();
   }catch(e){if(e.name==='AbortError'){const err=Error('HUB_TIMEOUT · 请求超时');err.timeout=true;throw err}throw e}finally{clearTimeout(timer);active.delete(ctrl)}
 }
 async function idle(deadline=Date.now()+45000){
   if(direct)return;for(let i=0;i<45&&Date.now()<deadline;i++){if(leaving)throw Error('HUB_PAGE_CLOSED');let st;const c=new AbortController(),t=setTimeout(()=>c.abort(),2500);try{st=await(await fetch('/api/device/status',{cache:'no-store',signal:c.signal})).json()}catch(_){}finally{clearTimeout(t)}if(st?.busy===false)return;if(!st)return;await wait(1000)}throw Error('HUB_BUSY · 设备仍报告传输中，可稍后恢复原任务');
 }
 async function safe(path,options={}){const deadline=Date.now()+(options.budget||90000),attempts=options.attempts??2;for(let n=0;;n++){try{return await call(path,{...options,timeout:Math.max(1,Math.min(options.timeout||65000,deadline-Date.now()))})}catch(e){if(leaving||n>=attempts||Date.now()>=deadline||!(e.timeout||e instanceof TypeError||[429,502,503,504].includes(e.status)))throw e;if(e.status===429||e.timeout){try{await idle(Math.min(deadline-1000,Date.now()+8000))}catch(err){if(leaving)throw err}}await wait(Math.min(2000,300*2**n)+Math.floor(Math.random()*250));if(Date.now()>=deadline)throw e}}}
 async function catalog(path,expectedServer){
   // Only idempotent catalog GETs can retry. Do not replay job POSTs.
   for(let attempt=0;;attempt++){
     try{return await call(path,{expectedServer,timeout:direct?25000:55000})}
     catch(e){
       if(attempt>=1||!(e.status===429||e.status===502||e.status===503||e.status===504||e.timeout||e instanceof TypeError))throw e;
       if(!direct){try{await idle(Date.now()+8000)}catch(e){if(leaving)throw e}}else await wait(700);
     }
   }
 }
 async function page(name,number,term='',refresh=false){
   const key=JSON.stringify([name,number,term]);
   if(refresh)for(const k of pages.keys())if(JSON.parse(k)[0]===name)pages.delete(k);
   if(pages.has(key))return pages.get(key);
   const r=await catalog('resources?group='+name+'&view=compact&page='+number+'&limit=24&q='+encodeURIComponent(term));
   if(!r.paged||!Array.isArray(r.items)||!Number.isInteger(r.total)||!Number.isInteger(r.page)||r.items.length>24)throw Error('HUB_VERSION · 目录分页响应不兼容，请检查虚拟机服务版本');
   if(pages.size>=64)pages.delete(pages.keys().next().value);
   pages.set(JSON.stringify([name,r.page,term]),r);return r;
 }
 async function group(name,refresh=false,expectedServer=''){
   const key=JSON.stringify([expectedServer,name]);
   if(!refresh&&cache.has(key))return cache.get(key);
   // Remote inference needs selection metadata, not downloadable file manifests.
   const first=await catalog('resources?group='+name+'&view=compact&all=1&purpose=select',expectedServer);
   if(!first.bulk||!Array.isArray(first.items))throw Error('HUB_VERSION · 请先将虚拟机与 ESP32 更新到配套版本');
   cache.set(key,first);return first;
 }
 function setup(start){
   const panel=$('direct-auth'),link=$('direct-link');
   if(direct){
     if(panel)panel.hidden=false;
     if(link)link.hidden=true;
     $('read-token').addEventListener('keydown',e=>{if(e.key==='Enter')$('auth-load').click()});
     $('auth-load').onclick=()=>{token=$('read-token').value.trim();if(!token){$('message').textContent='请输入只读访问令牌';return}cache.clear();pages.clear();start()};
   }else{
     if(panel)panel.hidden=true;
     fetch('/api/device/status',{cache:'no-store'}).then(r=>r.json()).then(s=>{
       if(link&&typeof s.cloud_url==='string'&&/^https:\/\/[a-zA-Z0-9.-]+(?::[0-9]+)?$/.test(s.cloud_url)){link.href=s.cloud_url+(location.pathname==='/compute.html'?'/compute.html':'/workspace.html');link.hidden=false}
     }).catch(()=>{});
     start();
   }
 }
 async function download(file){
   if(!direct)throw Error('Use device download link');
   if(file.size>128*1024**2)throw Error('文件超过浏览器直连下载上限，请使用专业版');
   const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),180000);active.add(ctrl);
   try{
     const r=await fetch('/api/blobs/'+encodeURIComponent(file.sha256),{headers:{Authorization:'Bearer '+token},signal:ctrl.signal,cache:'no-store'});
     if(!r.ok)throw Error('HTTP '+r.status);
     const blob=await r.blob();
     if(blob.size!==file.size)throw Error('HUB_SIZE · 下载长度不一致');
     const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('');
     if(digest!==file.sha256)throw Error('HUB_HASH · 下载校验失败');
     const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=file.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
   }finally{clearTimeout(timer);active.delete(ctrl)}
 }
 return {direct,call,safe,idle,group,page,setup,download};
})();
