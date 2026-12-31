/* Address discovery and QR encoding stay on this device; no online QR service. */
(()=>{'use strict';
 const $=id=>document.getElementById(id);let current=null,mode='lan',controller=null,generation=0,qrProblem='';
 const frames=['lan-qr','ap-wifi-qr','ap-page-qr'];
 if(typeof setActionIcon==='function'){
  setActionIcon($('share-refresh'),'refresh','刷新访问地址');
  setActionIcon($('lan-copy'),'copy','复制设备无线地址');setActionIcon($('ap-copy'),'copy','复制设备热点地址');
 }
 function ip(value){return typeof value==='string'&&/^\d{1,3}(\.\d{1,3}){3}$/.test(value)&&value.split('.').every(x=>Number(x)<=255)&&!['0.0.0.0','255.255.255.255'].includes(value);}
 function pageAddress(value){return ip(value)?'http://'+value+'/mobile.html':'';}
 function escapeWifi(value){return value.replace(/[\\;,:\"]/g,'\\$&');}
 function clear(){frames.forEach(id=>{$(id).replaceChildren();$(id).hidden=true;});for(const key of ['lan','ap']){$(key+'-address').hidden=true;$(key+'-address').removeAttribute('href');$(key+'-address').textContent='';$(key+'-copy').disabled=true;$(key+'-copy').hidden=true;}$('ap-name').textContent=$('ap-password').textContent='—';}
 function code(id,payload){if(typeof qrcode!=='function')throw Error('二维码组件未加载，仍可复制或输入地址。');const qr=qrcode(0,'M');qr.addData(payload,'Byte');qr.make();const count=qr.getModuleCount(),size=count+8,ns='http://www.w3.org/2000/svg';const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 '+size+' '+size);svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');const white=document.createElementNS(ns,'path');white.setAttribute('fill','#fff');white.setAttribute('d','M0 0h'+size+'v'+size+'H0z');svg.append(white);let d='';for(let y=0;y<count;y++)for(let x=0;x<count;x++)if(qr.isDark(y,x))d+='M'+(x+4)+' '+(y+4)+'h1v1h-1z';const black=document.createElementNS(ns,'path');black.setAttribute('fill','#000');black.setAttribute('d',d);svg.append(black);$(id).replaceChildren(svg);$(id).hidden=false;}
 function address(key,value){const a=$(key+'-address');if(value){a.textContent=value;a.href=value;a.hidden=false;$(key+'-copy').disabled=false;$(key+'-copy').hidden=false;}}
 function render(){qrProblem='';clear();$('lan-panel').hidden=mode!=='lan';$('ap-panel').hidden=mode!=='ap';$('mode-lan').setAttribute('aria-pressed',String(mode==='lan'));$('mode-ap').setAttribute('aria-pressed',String(mode==='ap'));if(!current)return;const lan=current.sta_connected?pageAddress(current.sta_ip):'',ap=pageAddress(current.ap_ip);address('lan',lan);address('ap',ap);$('ap-name').textContent=current.ap_ssid;$('ap-password').textContent=current.ap_password;$('lan-state').textContent=lan?'请用移动设备扫码，随后输入设备密码。':'ESP32 尚未连接 Wi-Fi。可切换到“设备热点”，或前往网络管理配置连接。';$('share-status').textContent='地址已更新';try{if(mode==='lan'&&lan)code('lan-qr',lan);if(mode==='ap'){if(!ap)throw Error('设备热点地址不可用，请刷新后重试。');code('ap-wifi-qr','WIFI:T:WPA;S:'+escapeWifi(current.ap_ssid)+';P:'+escapeWifi(current.ap_password)+';;');code('ap-page-qr',ap);}}catch(error){frames.forEach(id=>{$(id).replaceChildren();$(id).hidden=true;});qrProblem=error.message;$('share-status').textContent=qrProblem;}}
 function shareInfo(value){return {ap_ssid:value.ap_ssid,ap_password:value.ap_password,ap_ip:value.ap_ip,sta_connected:value.sta_connected,sta_ip:value.sta_connected?value.sta_ip:''};}
 async function refresh(manual=false){
  const serial=++generation;if(controller)controller.abort();controller=new AbortController();const active=controller;
  // Poll unchanged addresses without announcing loading, disabling focus, or rebuilding codes.
  if(!current)render();if(manual||!current)$('share-status').textContent='正在读取设备地址…';if(manual)$('share-refresh').disabled=true;
  const timer=setTimeout(()=>active.abort(),8000);
  try{
   const response=await fetch('/api/mobile/share',{cache:'no-store',signal:active.signal});
   if(!response.ok)throw Error(response.status===403?'请重新登录设备。':'读取地址失败（HTTP '+response.status+'），请重试。');
   const value=await response.json();if(serial!==generation)return;
   if(!value||typeof value.ap_ssid!=='string'||!/^FluxScope-[A-Za-z0-9]{6}$/.test(value.ap_ssid)||typeof value.ap_password!=='string'||value.ap_password.length<8||value.ap_password.length>63||!ip(value.ap_ip)||typeof value.sta_connected!=='boolean'||value.sta_connected&&!ip(value.sta_ip))throw Error('设备返回的地址无效，请刷新后重试。');
   const info=shareInfo(value),changed=JSON.stringify(current)!==JSON.stringify(info);current=info;
   if(changed){$('copy-status').textContent='';render();}else if(manual)$('share-status').textContent=qrProblem||'地址已更新';
  }catch(error){
   if(serial!==generation)return;current=null;clear();$('lan-state').textContent='暂时无法确认无线地址，请刷新后重试。';$('share-status').textContent=error.name==='AbortError'?'读取地址超时，请检查连接后重试。':error.message;
  }finally{clearTimeout(timer);if(serial===generation){controller=null;$('share-refresh').disabled=false;}}
 }
 async function copy(key){const a=$(key+'-address');if(!current||a.hidden||!a.getAttribute('href'))return;const value=a.getAttribute('href');try{if(navigator.clipboard&&window.isSecureContext)await navigator.clipboard.writeText(value);else{const focus=document.activeElement,input=document.createElement('textarea');input.value=value;input.setAttribute('readonly','');input.style.cssText='position:fixed;left:-9999px;top:0';document.body.append(input);try{input.select();if(!document.execCommand('copy'))throw Error('copy');}finally{input.remove();if(focus)focus.focus();}}$('copy-status').textContent='地址已复制';}catch(error){$('copy-status').textContent='复制失败，请长按或选中上方地址复制。';}}
 $('mode-lan').onclick=()=>{mode='lan';$('copy-status').textContent='';render();};$('mode-ap').onclick=()=>{mode='ap';$('copy-status').textContent='';render();};$('share-refresh').onclick=()=>refresh(true);$('lan-copy').onclick=()=>copy('lan');$('ap-copy').onclick=()=>copy('ap');
 function suspend(){++generation;if(controller)controller.abort();controller=null;current=null;clear();$('share-refresh').disabled=false;$('share-status').textContent='地址待重新确认';}
 document.addEventListener('visibilitychange',()=>document.hidden?suspend():refresh());window.addEventListener('pagehide',suspend);window.addEventListener('pageshow',event=>{if(event.persisted)refresh();});window.addEventListener('offline',suspend);window.addEventListener('online',refresh);
 setInterval(()=>{if(!document.hidden&&!controller)refresh();},300000);refresh();
})();
