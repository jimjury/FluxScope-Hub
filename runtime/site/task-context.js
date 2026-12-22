/* Workspace scope is independent of asset storage and never changes the SOC default. */
(()=>{
 'use strict';
 const registry=window.FluxCatalog.profiles,explicit=new URLSearchParams(location.search).get('profile'),profile=Object.hasOwn(registry,explicit)?explicit:'soc';
 window.FLUX_TASK_PROFILE={...registry[profile]};
 const fetchBefore=window.fetch.bind(window);
 window.fetch=async(...args)=>{
  const response=await fetchBefore(...args),url=new URL(typeof args[0]==='string'?args[0]:args[0]?.url||location.href,location.href);
   if(['/api/bootstrap','/api/catalog','/api/history'].includes(url.pathname)&&response.ok){
    let packet=await response.clone().json();const matches=row=>window.FluxCatalog.profile(row)===profile;
    if(url.pathname==='/api/history')packet=packet.filter(matches);
    else{const source=url.pathname==='/api/bootstrap'?packet.catalog:packet;window.FluxTaskCatalog=source;
    const models=source.models.filter(matches),ids=new Set(models.map(m=>m.id));
    const filtered={...source,models,weights:source.weights.filter(w=>ids.has(w.model_id)),datasets:source.datasets.filter(matches)};
    if(url.pathname==='/api/bootstrap')packet.catalog=filtered;else packet=filtered;}
   return new Response(JSON.stringify(packet),{status:response.status,headers:response.headers});
  }
  return response;
 };
 function selector(){
  const rail=document.querySelector('.rail');if(!rail)return;
  const label=document.createElement('label');label.className='profile-switch';label.textContent='任务工作区';
  const select=document.createElement('select');select.id='taskProfile';select.setAttribute('aria-label','任务工作区');
  for(const item of Object.values(registry))select.add(new Option(item.label,item.id));select.value=profile;label.append(select);rail.querySelector('nav').before(label);
  select.onchange=()=>{if((document.body.classList.contains('running')||document.body.classList.contains('queue-running'))){select.value=profile;return}const u=new URL(location.href);u.searchParams.set('profile',select.value);u.searchParams.delete('run');if(window.FluxNavigation)window.FluxNavigation.navigate(u.href).catch(()=>{select.value=profile;if(typeof toast==='function')toast('工作区切换失败，请重试。')});else location.href=u.href};
  new MutationObserver(()=>{select.disabled=(document.body.classList.contains('running')||document.body.classList.contains('queue-running'));select.title=select.disabled?'结束当前推理后可切换工作区':''}).observe(document.body,{attributes:true,attributeFilter:['class']});
 }
 if(document.readyState==='loading')addEventListener('DOMContentLoaded',selector,{once:true});else selector();
})();
