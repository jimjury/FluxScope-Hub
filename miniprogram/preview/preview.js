/* Development-only WXML/Page adapter. No remote service requests are allowed here.
   Rendering is approximate DOM, not proof of native WeChat behaviour. */
(async()=>{
const files=['app.js','core/client.js','core/page.js','core/fixtures.js',...['device','resources','jobs','settings'].map(p=>'pages/'+p+'/index.js')],sources={},modules={},templates={},pages={};
await Promise.all(files.map(async p=>sources[p]=await(await fetch('/src/'+p)).text()));
await Promise.all(['device','resources','jobs','settings'].map(async p=>templates[p]=await(await fetch('/src/pages/'+p+'/index.wxml')).text()));
let app,current,currentName='',frame=false;
const notice=document.querySelector('.preview-notice'),modal=document.querySelector('#modal');
window.wx={request(o){queueMicrotask(()=>o.fail({errMsg:'辅助预览只允许演示接口'}));return{abort(){}};},
showModal(o){document.querySelector('#modal-title').textContent=o.title;document.querySelector('#modal-body').textContent=o.content;const yes=document.querySelector('#modal-yes'),no=document.querySelector('#modal-no');yes.textContent=o.confirmText||'确认';no.hidden=o.showCancel===false;no.textContent=o.cancelText||'取消';let settled=false;const end=confirm=>{if(settled)return;settled=true;modal.close();o.success?.({confirm,cancel:!confirm});};yes.onclick=()=>end(true);no.onclick=()=>end(false);modal.oncancel=e=>{e.preventDefault();end(false);};modal.showModal();},
scanCode(o){o.fail({errMsg:'scanCode:fail cancel'});}};
window.getApp=()=>app;window.App=o=>{app=o;app.onLaunch();};window.Page=o=>{current=o;};
function load(name,from=''){let p=name.startsWith('.')?from.split('/').slice(0,-1).join('/')+'/'+name:name;const parts=[];for(const a of p.split('/')){if(a==='..')parts.pop();else if(a!=='.'&&a)parts.push(a);}p=parts.join('/');if(!p.endsWith('.js'))p+='.js';if(modules[p])return modules[p].exports;if(!(p in sources))throw Error('Missing local module '+p);const module={exports:{}};modules[p]=module;new Function('require','module','exports',sources[p])(n=>load(n,p),module,module.exports);return module.exports;}
function evaluate(expression,scope){try{return new Function('scope','with(scope){return ('+expression+');}')(scope);}catch(_){return '';}}
function interpolate(value,scope){const single=/^{{([^{}]*?)}}$/.exec(value);if(single)return evaluate(single[1],scope);return value.replace(/{{([\s\S]*?)}}/g,(_,e)=>String(evaluate(e,scope)??''));}
function buildChildren(nodes,parent,scope){let conditional=null;for(const node of nodes){if(node.nodeType===3){parent.append(document.createTextNode(String(interpolate(node.textContent,scope))));continue;}if(node.nodeType!==1)continue;
 if(node.hasAttribute('wx:if')){conditional=!!interpolate(node.getAttribute('wx:if'),scope);if(!conditional)continue;}else if(node.hasAttribute('wx:elif')){if(conditional)continue;conditional=!!interpolate(node.getAttribute('wx:elif'),scope);if(!conditional)continue;}else if(node.hasAttribute('wx:else')){if(conditional)continue;conditional=true;}else conditional=null;
 if(node.hasAttribute('wx:for')){const items=interpolate(node.getAttribute('wx:for'),scope);if(Array.isArray(items))items.forEach((item,index)=>{const clone=node.cloneNode(true);clone.removeAttribute('wx:for');buildChildren([clone],parent,Object.assign({},scope,{item,index}));});continue;}
 const picker=node.tagName==='PICKER',tag=picker?'select':({VIEW:'div',TEXT:'span'}[node.tagName]||node.tagName.toLowerCase()),el=document.createElement(tag);
 for(const attr of node.attributes){if(attr.name.startsWith('wx:')||attr.name.startsWith('bind')||['password','range'].includes(attr.name))continue;const value=interpolate(attr.value,scope);if(['disabled','loading'].includes(attr.name)){if(value)el.setAttribute(attr.name,'');}else if(attr.name==='value')el.value=String(value??'');else el.setAttribute(attr.name,String(value??''));}
 if(node.hasAttribute('password'))el.type='password';
 if(picker){const options=interpolate(node.getAttribute('range'),scope)||[];options.forEach((text,index)=>{const option=document.createElement('option');option.value=String(index);option.textContent=text;el.append(option);});el.value=String(interpolate(node.getAttribute('value'),scope));}else buildChildren(Array.from(node.childNodes),el,scope);
 for(const [binding,event]of [['bindtap','click'],['bindinput','input'],['bindchange','change']])if(node.hasAttribute(binding)){const handler=node.getAttribute(binding);el.addEventListener(event,()=>{const owner=current;Promise.resolve(owner[handler]({currentTarget:{dataset:Object.assign({},el.dataset)},detail:{value:el.value}})).catch(e=>{owner.setData({error:e.message});});});}
 parent.append(el);
 }}
function render(){frame=false;if(!current)return;const active=document.activeElement,id=active?.id,position=active?.selectionStart;const container=document.createElement('template');container.innerHTML=templates[currentName].replace(/<input([^>]*?)\/>/g,'<input$1>');const content=document.createDocumentFragment();buildChildren(Array.from(container.content.childNodes),content,current.data);document.querySelector('#app').replaceChildren(content);if(id&&active.tagName==='INPUT'){const target=document.getElementById(id);target?.focus({preventScroll:true});if(typeof position==='number')try{target?.setSelectionRange(position,position);}catch(_){}}document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.page===currentName?'page':'false'));notice.textContent='浏览器辅助预览 · 非微信运行时 · '+(app.demo?'合成演示已启用':'请在授权页进入演示');}
function requestRender(){if(!frame){frame=true;queueMicrotask(render);}}
function switchPage(name){current?.onHide?.();currentName=name;if(pages[name])current=pages[name];else{load('pages/'+name+'/index.js');pages[name]=current;current.setData=function(changes){Object.assign(this.data,changes);if(this===current)requestRender();};}current.onShow();render();window.scrollTo(0,0);}
load('app.js');document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>switchPage(b.dataset.page));switchPage('device');
window.preview={switchPage,get page(){return current;},get app(){return app;}};
})();
