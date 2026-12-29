/* Invitation-only enrollment. Tokens never enter URLs, logs or localStorage. */
'use strict';
const $=id=>document.getElementById(id);
let pending=null,busy=false;
const key='fluxscope-pairing-v1';
const errors={ACCESS_INVITATION_INVALID:'��������Ч����ʹ�û��ѵ��ڣ�����ϵ����Ա��ȡ�����롣',ACCESS_PAIRING_EXPIRED:'�����ѵ��ڣ���ʹ���������������롣',ACCESS_PAIRING_CONSUMED:'������ȡ�ѽ�������δ�������ƣ������Ա����ǩ����',ACCESS_BLOCKED:'�������ѱ���ֹ������ϵ����Ա��',ACCESS_NAME_INVALID:'������1��80�ֵĿͻ������ơ�',ACCESS_PAIRING_LIMIT:'������������࣬���Ժ����ԡ�',ACCESS_STORE_UNAVAILABLE:'���ʹ����ݲ����ã�����ϵ����Ա������'};
function show(s){$('message').textContent=s}
function update(){
 $('requestPanel').classList.toggle('hidden',!!pending);$('pendingPanel').classList.toggle('hidden',!pending);$('identity').textContent=pending?'�ͻ��˱�ţ�'+pending.client:'';
 for(const id of ['request','claim','reset'])$(id).disabled=busy;
}
async function call(body){
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{const r=await fetch('/api/access/pair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store',redirect:'error',signal:controller.signal});const data=await r.json();if(!r.ok)throw Error(errors[data.error]||'����ʧ�ܣ�'+String(data.error||r.status));return data}
 finally{clearTimeout(timer)}
}
$('request').onclick=async()=>{
 if(busy)return;
 const name=$('clientName').value.trim(),invitation=$('invitation').value.trim();
 if(!name||!invitation){show('����д�ͻ������ƺ������롣');return}
 busy=true;update();show('�����ύ������롭');
 try{pending=await call({action:'request',name,invitation});sessionStorage.setItem(key,JSON.stringify(pending));$('invitation').value='';show('�������ύ����ȴ�����Ա��׼��')}
 catch(e){show(e.name==='AbortError'?'�ύ��ʱ�����������ʹ�ã����������Ա�˶����룬�����ظ�������':e.message)}
 finally{busy=false;update()}
};
$('claim').onclick=async()=>{
 if(busy||!pending)return;busy=true;update();show('���ڼ����׼״̬��');
 try{
  const data=await call({action:'claim',pairing:pending.pairing,claim_secret:pending.claim_secret});
  if(data.state==='pending'){show('��δ��׼�������Ա�˶Ժ��ټ�顣');return}
  const target=$('credentials');target.replaceChildren();
  for(const scope of ['resource','compute'])if(data.tokens[scope]){
   const label=document.createElement('label');label.htmlFor='token-'+scope;label.textContent=scope==='resource'?'��Դ����':'��������';
   const input=document.createElement('input');input.id=label.htmlFor;input.readOnly=true;input.value=data.tokens[scope];input.autocomplete='off';input.spellcheck=false;
   const expiry=document.createElement('p');expiry.textContent='����ʱ�䣺'+(data.expires[scope]===null?'������Ч':new Date(data.expires[scope]*1000).toLocaleString());
   const actions=document.createElement('div');actions.className='actions';const copy=document.createElement('button');copy.textContent='����'+label.textContent;copy.onclick=async()=>{try{await navigator.clipboard.writeText(input.value);show('�Ѹ���'+label.textContent)}catch{input.focus();input.select();show('��ѡ�񲢸������ơ�')}};actions.append(copy);target.append(label,input,expiry,actions);
  }
  sessionStorage.removeItem(key);pending=null;$('tokens').classList.remove('hidden');$('requestPanel').classList.add('hidden');$('pendingPanel').classList.add('hidden');show('��Ȩ����ȡ����ֱ𱣴��������ơ�');
 }catch(e){show(e.name==='AbortError'?'��ȡ���δ֪�����������Ա�˶ԣ�������ȡ��δ�յ����ƣ���Ҫ����ǩ����':e.message)}
 finally{busy=false;if(pending)update();else for(const id of ['request','claim','reset'])$(id).disabled=false}
};
$('reset').onclick=()=>{if(!confirm('������ҳ�����¼���������룿ԭ��������������Ա������'))return;sessionStorage.removeItem(key);pending=null;update();show('��ʹ�����������������롣')};
try{const p=JSON.parse(sessionStorage.getItem(key)||'null');if(p&&p.expires*1000>Date.now())pending=p;else sessionStorage.removeItem(key)}catch{sessionStorage.removeItem(key)}
if(location.protocol!=='https:'&&!['127.0.0.1','localhost','[::1]'].includes(location.hostname)){
 busy=true;show('��ͨ�� HTTPS ������ַ�򱾻� localhost ҳ����ԣ���������ͨ���������紫�䡣');
}
update();
