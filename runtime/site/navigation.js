/* Browser history represents views and dialogs; inference state stays in the original app. */
(()=>{'use strict';
const key='fluxscopeNavigation',valid=['studio','raw','assets','history','guide'];let applying=false,timer,depth=0,past=[],serial=0,initializing=!!document.getElementById('workbenchLoading');
const opened=[],show=HTMLDialogElement.prototype.showModal,close=HTMLDialogElement.prototype.close,tab=showTab;
function snapshot(){return {tab:S.tab||'studio',view:document.body.dataset.mobileView||'chart',dialogs:opened.filter(d=>d.open&&d.isConnected).map(d=>d.id)}}
function equal(a,b){return JSON.stringify(a)===JSON.stringify(b)}
function state(v){return {...(history.state||{}),[key]:v,fluxscopeDepth:depth}}
function url(v){const u=new URL(location.href);u.hash='tab='+v.tab;return u}
function sync(){if(applying||initializing)return;const next=snapshot(),before=past[depth];if(equal(next,before))return;
 if(before&&next.tab===before.tab&&next.view===before.view&&before.dialogs.length&&next.dialogs.length&&!next.dialogs.includes(before.dialogs.at(-1))){past[depth]=next;history.replaceState(state(next),'',url(next));return}
 if(depth>0&&before?.dialogs.length>next.dialogs.length&&next.tab===before.tab&&next.view===before.view&&equal(next,past[depth-1])){history.back();return}
 depth++;past=past.slice(0,depth);past[depth]=next;history.pushState(state(next),'',url(next));
}
function queue(){clearTimeout(timer);if(!applying)timer=setTimeout(sync,0)}
HTMLDialogElement.prototype.showModal=function(){if(!this.id)this.id='navigation-dialog-'+(++serial);const result=show.call(this);const i=opened.indexOf(this);if(i>=0)opened.splice(i,1);opened.push(this);queue();return result};
HTMLDialogElement.prototype.close=function(...args){const result=close.apply(this,args);queue();return result};
showTab=function(...args){const result=tab.apply(this,args);queue();return result};
document.addEventListener('cancel',e=>{if(e.target instanceof HTMLDialogElement){e.preventDefault();e.target.close()}},true);
document.addEventListener('click',e=>{if(e.target.closest('.mobile-work-views button'))queue()});
function restore(v){applying=true;clearTimeout(timer);try{for(const d of [...opened].reverse())if(d.open)close.call(d);opened.length=0;showTab(valid.includes(v.tab)?v.tab:'studio');const modes={chart:'轨迹',metrics:'指标',inputs:'输入'};const button=[...document.querySelectorAll('.mobile-work-views button')].find(b=>b.textContent===modes[v.view]);if(button&&document.body.dataset.mobileView!==v.view)button.click();for(const id of v.dialogs||[]){const d=document.getElementById(id);if(d instanceof HTMLDialogElement){show.call(d);opened.push(d)}}scheduleDraw();}finally{applying=false}}
addEventListener('popstate',e=>{const v=e.state?.[key];if(v){depth=e.state.fluxscopeDepth||0;past[depth]=v;restore(v)}});
const initial=history.state?.[key]||{tab:valid.includes(new URLSearchParams(location.hash.slice(1)).get('tab'))?new URLSearchParams(location.hash.slice(1)).get('tab'):S.tab||'studio',view:'chart',dialogs:[]};
past[0]=initial;history.replaceState(state(initial),'',url(initial));
if(initial.tab!==(S.tab||'studio'))restore(initial);
if(initializing){const observer=new MutationObserver(()=>{if(!document.getElementById('workbenchLoading')){observer.disconnect();initializing=false;clearTimeout(timer);if(!new URLSearchParams(location.search).has('run'))restore({...initial,dialogs:[]});past[depth]=snapshot();history.replaceState(state(past[depth]),'',url(past[depth]));}});observer.observe(document.body,{childList:true});}
})();
