/* Invitation-only enrollment. Tokens never enter URLs, logs or localStorage. */
'use strict';
const $=id=>document.getElementById(id);
let pending=null,busy=false;
const key='fluxscope-pairing-v1';
const errors={ACCESS_INVITATION_INVALID:'邀请码无效、已使用或已到期，请联系管理员获取新邀请。',ACCESS_PAIRING_EXPIRED:'申请已到期，请使用新邀请重新申请。',ACCESS_PAIRING_CONSUMED:'本次领取已结束；若未保存令牌，请管理员重新签发。',ACCESS_BLOCKED:'此申请已被阻止，请联系管理员。',ACCESS_NAME_INVALID:'请输入1至80字的客户端名称。',ACCESS_PAIRING_LIMIT:'待审批申请过多，请稍后重试。',ACCESS_STORE_UNAVAILABLE:'访问管理暂不可用，请联系管理员检查服务。'};
function show(s){$('message').textContent=s}
function update(){
 $('requestPanel').classList.toggle('hidden',!!pending);$('pendingPanel').classList.toggle('hidden',!pending);$('identity').textContent=pending?'客户端编号：'+pending.client:'';
 for(const id of ['request','claim','reset'])$(id).disabled=busy;
}
async function call(body){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{const r=await fetch('/api/access/pair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store',redirect:'error',signal:controller.signal});const data=await r.json();if(!r.ok)throw Error(errors[data.error]||'操作失败：'+String(data.error||r.status));return data}
 finally{clearTimeout(timer)}
}
$('request').onclick=async()=>{
 if(busy)return;
 const name=$('clientName').value.trim(),invitation=$('invitation').value.trim();
 if(!name||!invitation){show('请填写客户端名称和邀请码。');return}
 busy=true;update();show('正在提交配对申请…');
 try{pending=await call({action:'request',name,invitation});sessionStorage.setItem(key,JSON.stringify(pending));$('invitation').value='';show('申请已提交，请等待管理员批准。')}
 catch(e){show(e.name==='AbortError'?'提交超时，邀请可能已使用；请先向管理员核对申请，避免重复操作。':e.message)}
 finally{busy=false;update()}
};
$('claim').onclick=async()=>{
 if(busy||!pending)return;busy=true;update();show('正在检查批准状态…');
 try{
  const data=await call({action:'claim',pairing:pending.pairing,claim_secret:pending.claim_secret});
  if(data.state==='pending'){show('尚未批准，请管理员核对后再检查。');return}
  const target=$('credentials');target.replaceChildren();
  for(const scope of ['resource','compute'])if(data.tokens[scope]){
   const label=document.createElement('label');label.htmlFor='token-'+scope;label.textContent=scope==='resource'?'资源令牌':'推理令牌';
   const input=document.createElement('input');input.id=label.htmlFor;input.readOnly=true;input.value=data.tokens[scope];input.autocomplete='off';input.spellcheck=false;
   const expiry=document.createElement('p');expiry.textContent='到期时间：'+(data.expires[scope]===null?'永久有效':new Date(data.expires[scope]*1000).toLocaleString());
   const actions=document.createElement('div');actions.className='actions';const copy=document.createElement('button');copy.textContent='复制'+label.textContent;copy.onclick=async()=>{try{await navigator.clipboard.writeText(input.value);show('已复制'+label.textContent)}catch{input.focus();input.select();show('请选择并复制令牌。')}};actions.append(copy);target.append(label,input,expiry,actions);
  }
  sessionStorage.removeItem(key);pending=null;$('tokens').classList.remove('hidden');$('requestPanel').classList.add('hidden');$('pendingPanel').classList.add('hidden');show('授权已领取，请分别保存两类令牌。');
 }catch(e){show(e.name==='AbortError'?'领取结果未知。请先向管理员核对；若已领取但未收到令牌，需要重新签发。':e.message)}
 finally{busy=false;if(pending)update();else for(const id of ['request','claim','reset'])$(id).disabled=false}
};
$('reset').onclick=()=>{if(!confirm('放弃本页申请记录并重新申请？原申请可能仍需管理员处理。'))return;sessionStorage.removeItem(key);pending=null;update();show('请使用新邀请码重新申请。')};
try{const p=JSON.parse(sessionStorage.getItem(key)||'null');if(p&&p.expires*1000>Date.now())pending=p;else sessionStorage.removeItem(key)}catch{sessionStorage.removeItem(key)}
if(location.protocol!=='https:'&&!['127.0.0.1','localhost','[::1]'].includes(location.hostname)){
 busy=true;show('请通过 HTTPS 公网地址或本机 localhost 页面配对，避免令牌通过明文网络传输。');
}
update();
