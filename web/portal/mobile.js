(function(){'use strict';var $=function(id){return document.getElementById(id);};
var supported=window.fetch&&window.Promise&&window.AbortController&&window.indexedDB;
if(!supported){$('message').textContent='浏览器缺少所需功能，请更新 Android Chrome 后重试。';$('submit').disabled=true;return;}
var busy=false;
async function request(path,body){var c=new AbortController(),timer=setTimeout(function(){c.abort();},12000);try{var r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,cache:'no-store',signal:c.signal});if(!r.ok)throw Error((await r.text()).slice(0,240));return await r.json();}finally{clearTimeout(timer);}}
async function status(){var s=await request('/api/device/status'),d=await request('/api/device/diagnostics');$('ready').hidden=false;var id=String(s.device_id||'').slice(-6);if(/^[A-Fa-f0-9]{6}$/.test(id)){var link='http://fluxscope-'+id+'.local/mobile.html';$('device-link').href=link;$('device-link').textContent=link;}$('network').textContent=d.wifi_ip&&d.wifi_ip!=='0.0.0.0'?'联网地址：http://'+d.wifi_ip+'/mobile.html':'尚未连接热点。可先设置热点名称和密码，再开启手机热点。';}
$('login').onsubmit=async function(e){e.preventDefault();if(busy)return;busy=true;$('submit').disabled=true;$('message').textContent='正在连接…';try{await request('/api/mobile/login',{password:$('password').value});$('password').value='';await status();$('message').textContent='已连接设备。';}catch(e){$('message').textContent=e.name==='AbortError'?'连接超时，请检查 Wi-Fi 后重试。':String(e.message);}finally{busy=false;$('submit').disabled=false;}};
$('refresh').onclick=async function(){if(busy)return;busy=true;this.disabled=true;try{await status();}catch(e){$('message').textContent='连接已失效或设备离线，请重新登录。';}finally{busy=false;$('refresh').disabled=false;}};
})();
