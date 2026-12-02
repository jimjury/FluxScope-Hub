const $=id=>document.getElementById(id);
$('address').textContent=location.origin;
async function check(){const button=$('check');button.disabled=true;$('connection').textContent='检测中';const ctrl=new AbortController(),timer=setTimeout(()=>ctrl.abort(),10000);
try{const r=await fetch('/health',{cache:'no-store',signal:ctrl.signal});if(!r.ok)throw Error('HTTP '+r.status);const s=await r.json();if(s.status!=='ok'||s.service!=='FluxScope resource gateway'||!s.pc_workspace)throw Error('服务版本不兼容');$('connection').textContent='服务在线';$('health').textContent='连接成功，可进入资源库或推理观测台。'}catch(e){$('connection').textContent='连接异常';$('health').textContent=e.name==='AbortError'?'连接超时，请检查服务器和网络。':String(e)}finally{clearTimeout(timer);button.disabled=false}}
$('check').onclick=check;$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(location.origin+'/');$('health').textContent='访问地址已复制'}catch(e){$('health').textContent='请手动复制上方地址'}};check();
