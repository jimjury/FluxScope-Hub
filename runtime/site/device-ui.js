/* A browser-local bootstrap cannot establish whether the physical device is reachable. */
(()=>{
 const direct=location.protocol==='https:'||['127.0.0.1','localhost','[::1]'].includes(location.hostname);
 if(direct)return;
 window.FluxDeviceConnection={async verify(){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),5000);
  try{
   const response=await fetch(new URL('/api/device/status',location.href).href,{cache:'no-store',signal:controller.signal});
   if(!response.ok)throw Error('设备连接未恢复（HTTP '+response.status+'）');
   const state=await response.json();
   if(typeof state.device_id!=='string'||!state.device_id||typeof state.version!=='string')throw Error('设备连接响应无效，请重新连接设备。');
   return state;
  }finally{clearTimeout(timer)}
 }};
})();
/* The device portal API bypasses FluxScope's in-browser /api mock transport. */
(()=>{const base=new URL('/',location.href);const b=document.createElement('a');b.href='/resources.html';b.textContent='云端资源 / 下载';b.className='secondary full';b.style.display='block';b.style.textAlign='center';document.querySelector('.config-panel').append(b);const remote=document.createElement('a');remote.href='/compute.html';remote.textContent='云端推理';remote.className='secondary full';remote.style.display='block';remote.style.textAlign='center';document.querySelector('.config-panel').append(remote);const home=document.createElement('a');const direct=location.protocol==='https:'||['127.0.0.1','localhost','[::1]'].includes(location.hostname);home.href=direct?'/pc.html':'/';home.textContent=direct?'返回工作台':'返回设备首页';home.className='secondary full';home.style.display='block';home.style.textAlign='center';document.querySelector('.config-panel').append(home);const addNavigation=()=>{const more=document.querySelector('.mobile-sheet .top-actions');if(more&&!more.querySelector('[data-device-links]')){const links=document.createElement('div');links.dataset.deviceLinks='true';links.className='device-nav-links';links.setAttribute('role','navigation');links.setAttribute('aria-label','设备页面');for(const [label,href] of [[direct?'工作台':'设备首页',home.href],['网络管理','/network.html'],['云端资源','/resources.html'],['云端推理','/compute.html']]){if(direct&&href==='/network.html')continue;const a=document.createElement('a');a.href=href;a.className='secondary device-nav-link';a.textContent=label;links.append(a)}more.append(links)}const brand=document.querySelector('.brand');if(brand){brand.href=home.href;brand.setAttribute('aria-label',direct?'返回工作台':'返回设备首页')}};addNavigation();addEventListener('resize',addNavigation);addEventListener('beforeunload',e=>{if(typeof S!=='undefined'&&S.active&&!S.remoteSource){e.preventDefault();e.returnValue=''}});let busy=false,previous='';const beat=()=>{if(busy||document.hidden||typeof S==='undefined')return;let state=S.active?(S.paused?'paused':'running'):(S.summary?.status==='completed'&&previous!=='completed'?'completed':'idle');busy=true;fetch(new URL('api/session/heartbeat',base).href,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({state,session:'browser'})}).then(async r=>{if(r.status===403&&(await r.text()).includes('DEVICE_AUTH_REQUIRED'))location.replace('/mobile.html');}).catch(()=>{}).finally(()=>{busy=false;previous=state})};if(!direct){beat();setInterval(beat,8000)}})();
