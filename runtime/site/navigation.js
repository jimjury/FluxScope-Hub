/* Browser history represents views and dialogs; inference state stays in the original app. */
(()=>{'use strict';
// A failed core script leaves the loading error visible; do not install history
// hooks against globals which were never created.
if(typeof S==='undefined'||typeof showTab!=='function')return;
const key='fluxscopeNavigation',valid=['studio','raw','assets','history','guide'];let applying=false,leaving=false,traversal=null,timer,depth=0,past=[],serial=0,initializing=!!document.getElementById('workbenchLoading');
const opened=[],show=HTMLDialogElement.prototype.showModal,close=HTMLDialogElement.prototype.close,tab=showTab;
function snapshot(){return {tab:S.tab||'studio',view:document.body.dataset.mobileView||'chart',dialogs:opened.filter(d=>d.open&&d.isConnected).map(d=>d.id)}}
function equal(a,b){return JSON.stringify(a)===JSON.stringify(b)}
function state(v){return {...(history.state||{}),[key]:v,fluxscopeDepth:depth}}
function url(v){const u=new URL(location.href);u.hash='tab='+v.tab;return u}
function sync(){if(applying||initializing||leaving||traversal)return;const next=snapshot(),before=past[depth];if(equal(next,before))return;
 if(before&&next.tab===before.tab&&next.view===before.view&&before.dialogs.length&&next.dialogs.length&&!next.dialogs.includes(before.dialogs.at(-1))){past[depth]=next;history.replaceState(state(next),'',url(next));return}
 if(depth>0&&before?.dialogs.length>next.dialogs.length&&next.tab===before.tab&&next.view===before.view&&equal(next,past[depth-1])){let finish;const done=new Promise(resolve=>{finish=resolve});traversal={done,finish,snapshot:next};history.back();return}
 depth++;past=past.slice(0,depth);past[depth]=next;history.pushState(state(next),'',url(next));
}
function queue(){clearTimeout(timer);if(!applying&&!leaving)timer=setTimeout(sync,0)}
window.FluxNavigation={async navigate(href){
 if(leaving)return;clearTimeout(timer);sync();leaving=true;
 let deadline;try{if(traversal)await Promise.race([traversal.done,new Promise((_,reject)=>{deadline=setTimeout(()=>reject(Error('NAVIGATION_TIMEOUT')),5000)})]);location.assign(href)}finally{clearTimeout(deadline);leaving=false}
}};
addEventListener('pageshow',()=>{leaving=false});
HTMLDialogElement.prototype.showModal=function(){if(!this.id)this.id='navigation-dialog-'+(++serial);const result=show.call(this);const i=opened.indexOf(this);if(i>=0)opened.splice(i,1);opened.push(this);queue();return result};
HTMLDialogElement.prototype.close=function(...args){const result=close.apply(this,args);queue();return result};
showTab=function(...args){const result=tab.apply(this,args);queue();return result};
document.addEventListener('cancel',e=>{if(e.target instanceof HTMLDialogElement){e.preventDefault();e.target.close()}},true);
// Native <form method="dialog"> closes without calling the JS close override.
document.addEventListener('close',e=>{if(e.target instanceof HTMLDialogElement)queue()},true);
document.addEventListener('click',e=>{if(e.target.closest('.mobile-work-views button'))queue()});
function restore(v){applying=true;clearTimeout(timer);try{for(const d of [...opened].reverse())if(d.open)close.call(d);opened.length=0;showTab(valid.includes(v.tab)?v.tab:'studio');const modes={chart:'轨迹',metrics:'指标',inputs:'输入'};const button=[...document.querySelectorAll('.mobile-work-views button')].find(b=>b.textContent===modes[v.view]);if(button&&document.body.dataset.mobileView!==v.view)button.click();for(const id of v.dialogs||[]){const d=document.getElementById(id);if(d instanceof HTMLDialogElement){show.call(d);opened.push(d)}}scheduleDraw();}finally{applying=false}}
 addEventListener('popstate',e=>{const pending=traversal;traversal=null;const v=e.state?.[key];if(v){depth=e.state.fluxscopeDepth||0;past[depth]=v;if(!leaving){if(pending&&!equal(snapshot(),pending.snapshot))sync();else restore(v)}}pending?.finish()});
document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(e.defaultPrevented||e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey||!a||a.hasAttribute('download')||a.target&&a.target!=='_self')return;const target=new URL(a.href,location.href);if(!['http:','https:'].includes(target.protocol)||target.origin===location.origin&&target.pathname===location.pathname&&target.search===location.search)return;e.preventDefault();window.FluxNavigation.navigate(target.href).catch(()=>{if(typeof toast==='function')toast('页面跳转失败，请重试。')})});
const initial=history.state?.[key]||{tab:valid.includes(new URLSearchParams(location.hash.slice(1)).get('tab'))?new URLSearchParams(location.hash.slice(1)).get('tab'):S.tab||'studio',view:'chart',dialogs:[]};
past[0]=initial;history.replaceState(state(initial),'',url(initial));
if(initial.tab!==(S.tab||'studio'))restore(initial);
if(initializing){const observer=new MutationObserver(()=>{if(!document.getElementById('workbenchLoading')){observer.disconnect();initializing=false;clearTimeout(timer);if(!new URLSearchParams(location.search).has('run'))restore({...initial,dialogs:[]});past[depth]=snapshot();history.replaceState(state(past[depth]),'',url(past[depth]));}});observer.observe(document.body,{childList:true});}
})();
