/* Shared USB proxy / direct HTTPS client. Credentials stay in page memory. */
const Cloud=(()=>{
 const direct=location.protocol==='https:', cache=new Map();let token='';
 const $=id=>document.getElementById(id);
 async function call(path,options={}){
   const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),options.timeout||45000);
   try{
     const headers={...(options.body?{'Content-Type':'application/json'}:{}),...(direct?{'Authorization':'Bearer '+token}:{})};
     const r=await fetch((direct?'/api/':'/api/hub/')+path,{method:options.body?'POST':'GET',headers,body:options.body?JSON.stringify(options.body):undefined,cache:'no-store',signal:ctrl.signal});
     if(!r.ok){let msg=(await r.text()).slice(0,300);throw Error('HTTP '+r.status+' · '+msg)}
     return await r.json();
   }catch(e){if(e.name==='AbortError')throw Error('HUB_TIMEOUT · 请求超时');throw e}finally{clearTimeout(timer)}
 }
 async function group(name,refresh=false){
   if(!refresh&&cache.has(name))return cache.get(name);
   const first=await call('resources?group='+name+'&view=compact&all=1');
   if(!first.bulk)throw Error('HUB_VERSION · 请先将资源服务器与 ESP32 更新到配套版本');
   if(!Array.isArray(first.items))throw Error('HUB_CATALOG');
   cache.set(name,first);return first;
 }
 function setup(start){
   const panel=$('direct-auth'),link=$('direct-link');
   if(direct){
     if(panel)panel.hidden=false;
     if(link)link.hidden=true;
     $('read-token').addEventListener('keydown',e=>{if(e.key==='Enter')$('auth-load').click()});
     $('auth-load').onclick=()=>{token=$('read-token').value.trim();if(!token){$('message').textContent='请输入只读访问令牌';return}cache.clear();start()};
   }else{
     if(panel)panel.hidden=true;
     fetch('/api/device/status',{cache:'no-store'}).then(r=>r.json()).then(s=>{
       if(link&&s.private_ca!==true&&typeof s.cloud_url==='string'&&/^https:\/\/[a-zA-Z0-9.-]+(?::[0-9]+)?$/.test(s.cloud_url)){link.href=s.cloud_url+'/workspace.html';link.hidden=false}
     }).catch(()=>{});
     start();
   }
 }
 async function download(file){
   if(!direct)throw Error('Use device download link');
   if(file.size>128*1024**2)throw Error('文件超过浏览器直连下载上限，请使用专业版');
   const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),180000);
   try{
     const r=await fetch('/api/blobs/'+encodeURIComponent(file.sha256),{headers:{Authorization:'Bearer '+token},signal:ctrl.signal,cache:'no-store'});
     if(!r.ok)throw Error('HTTP '+r.status);
     const blob=await r.blob();
     if(blob.size!==file.size)throw Error('HUB_SIZE · 下载长度不一致');
     const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('');
     if(digest!==file.sha256)throw Error('HUB_HASH · 下载校验失败');
     const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=file.name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
   }finally{clearTimeout(timer)}
 }
 return {direct,call,group,setup,download};
})();
