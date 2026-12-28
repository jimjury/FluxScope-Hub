/* Shared icon fallback: begin */
if(typeof setActionIcon!=='function')window.setActionIcon=function(e,k,l,v=''){if(!e)return e;e.textContent=v||({search:'搜索',files:'查看文件',download:'下载',refresh:'刷新',next:'下一页'}[k]||l);e.setAttribute('aria-label',l);return e};
/* Shared icon fallback: end */
/* Complete lightweight index, bounded rendering and explicit downloads. */
'use strict';
const $=id=>document.getElementById(id), FC=window.FluxCatalog;
const categories={datasets:'数据',models:'模型',weights:'权重'},roles={path:'文件',config:'模型配置',scaler:'归一化参数',plugin_path:'模型代码',parquet:'Parquet 数据',browser_model:'浏览器模型'};
let current=null,filtered=[],loading=false,loadController=null,detailController=null,detailSerial=0,downloadBusy=false,lastFocus=null;
let rowHeight=96,columnCount=1,visible=new Map(),rowOffsets=[0],cardSizes=new Map(),layoutWidth=0,layoutMode='',layoutRevision='',catalogFrame=0,catalogLayout=matchMedia('(max-width:760px)').matches?'grid':'list';
try{catalogLayout=localStorage.getItem('fluxscope.catalog.layout')||catalogLayout}catch{}
if(!['grid','list'].includes(catalogLayout))catalogLayout='list';
const fmt=n=>n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KiB':(n/1048576).toFixed(2)+' MiB';
const compatibility=row=>row.browser_status==='BROWSER_NOT_PREPARED'?'浏览器模型未准备':row.browser_status==='BROWSER_UNSUPPORTED'?'使用专业版或云端推理':'';
function choices(id,values,caption,label=x=>x){
 const select=$(id),old=select.value;select.replaceChildren(new Option(caption,''));
 for(const value of values)select.add(new Option(label(value),value));
 if(values.includes(old))select.value=old;
}
function filters(reset=true){
 const rows=current?.items||[];
 choices('task',FC.options(rows,r=>FC.profile(r)),'全部任务',id=>FC.label(id,rows.find(r=>FC.profile(r)===id)));
 choices('collection',FC.options(rows,r=>r.collection,r=>!$('task').value||FC.profile(r)===$('task').value),'全部实验组');apply(reset);
}
function apply(reset=true){
 filtered=(current?.items||[]).filter(r=>FC.matches(r,{task:$('task').value,category:$('group').value,collection:$('collection').value,query:$('search').value}));
 $('resource-count').textContent=filtered.length+' 项'+(current&&!current.complete?' · 已读取 '+current.items.length+' / '+current.total:'');
 if(reset)$('list').scrollTop=0;draw(reset);
}
function catalogRowAt(offset){
 let lo=0,hi=Math.max(0,rowOffsets.length-2);
 while(lo<hi){const mid=Math.ceil((lo+hi)/2);if(rowOffsets[mid]<=offset)lo=mid;else hi=mid-1}return lo;
}
function catalogOffsets(grid){
 const next=[0],rows=Math.ceil(filtered.length/columnCount);
 for(let row=0;row<rows;row++){
  let height=rowHeight;
  if(grid){height=0;for(let i=row*columnCount;i<Math.min(filtered.length,(row+1)*columnCount);i++){const item=filtered[i];height=Math.max(height,cardSizes.get(item.category+':'+item.id)||136)}}
  next.push(next.at(-1)+height+(grid?12:0));
 }
 rowOffsets=next;
}
function draw(reset=false){
 const pane=$('list'),body=$('resource-rows'),grid=catalogLayout==='grid',oldTop=pane.scrollTop;
 const anchor=catalogRowAt(oldTop)*columnCount,offset=oldTop-(rowOffsets[Math.floor(anchor/columnCount)]||0);
 const wasBottom=oldTop>0&&pane.scrollHeight-pane.clientHeight-oldTop<=2;
 pane.dataset.layout=catalogLayout;
 const cols=grid?Math.max(1,Math.floor((pane.clientWidth+12)/292)):1,nextHeight=parseInt(getComputedStyle(pane).getPropertyValue('--resource-row-height'))||96;
 if(layoutWidth!==pane.clientWidth||layoutMode!==catalogLayout||layoutRevision!==(current?.revision||'')){
  cardSizes.clear();layoutWidth=pane.clientWidth;layoutMode=catalogLayout;layoutRevision=current?.revision||'';reset=true;
 }
 columnCount=cols;rowHeight=nextHeight;catalogOffsets(grid);
 body.style.height=rowOffsets.at(-1)+'px';
 if(!reset||oldTop>0)pane.scrollTop=wasBottom?pane.scrollHeight-pane.clientHeight:(rowOffsets[Math.floor(anchor/cols)]||0)+offset;
 $('resource-empty').hidden=filtered.length>0;
 $('resource-empty').textContent=loading?'正在读取目录…':current?'没有匹配资源，请调整筛选。':'连接资源库后查看目录。';
 const focused=document.activeElement?.closest('.catalog-row');
 if(reset){for(const node of visible.values())node.remove();visible.clear()}
 const width=(pane.clientWidth-(cols-1)*12)/cols;
 // Measure only the virtual window. Prefix offsets include measured row maxima,
 // not a CSS minimum that creates empty card interiors or overlapping rows.
 for(let pass=0;pass<3;pass++){
  const top=pane.scrollTop,start=Math.max(0,catalogRowAt(top)-2)*cols,end=Math.min(filtered.length,(catalogRowAt(top+pane.clientHeight)+4)*cols),keep=new Set();
  let changed=false;
  for(let i=start;i<end;i++){
   const row=filtered[i],key=row.category+':'+row.id;keep.add(key);let node=visible.get(key);
   if(!node){
    node=document.createElement('article');node.className='catalog-row';node.setAttribute('role','listitem');node.dataset.key=key;
    const info=document.createElement('div');info.className='catalog-info';
    const title=document.createElement('strong');info.append(title);const meta=document.createElement('span');meta.className='catalog-meta';info.append(meta);node.append(info);
    const button=document.createElement('button');button.type='button';setActionIcon(button,'files','查看文件');button.onclick=()=>openDetail(node.resource);
    button.onkeydown=e=>{if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key))return;e.preventDefault();const at=filtered.findIndex(r=>r.category+':'+r.id===key),next=e.key==='Home'?0:e.key==='End'?filtered.length-1:Math.max(0,Math.min(filtered.length-1,at+(e.key==='ArrowDown'?1:-1)));$('list').scrollTop=rowOffsets[Math.floor(next/columnCount)]||0;draw();visible.get(filtered[next].category+':'+filtered[next].id)?.querySelector('button').focus()};
    node.append(button);body.append(node);visible.set(key,node);
   }
   node.resource=row;const title=node.querySelector('strong'),meta=node.querySelector('.catalog-meta'),button=node.querySelector('button');
   const name=FC.clean(row.name)||row.original_id,description=[FC.label(FC.profile(row),row),categories[row.category],row.kind==='raw'?'原始数据':row.kind==='normalized'?'处理数据':row.kind,compatibility(row),row.model_name,row.collection,row.temperature!==undefined?row.temperature+'°C':'',row.condition].filter(Boolean).join(' · ');
   if(title.textContent!==name)title.textContent=name;if(meta.textContent!==description)meta.textContent=description;button.setAttribute('aria-label','查看文件：'+name);button.title='查看文件：'+name;
   node.style.top=rowOffsets[Math.floor(i/cols)]+'px';node.style.left=(i%cols)*(width+12)+'px';node.style.width=width+'px';node.style.height=grid?'auto':rowHeight+'px';node.setAttribute('aria-posinset',String(i+1));node.setAttribute('aria-setsize',String(filtered.length));
  }
  for(const [key,node] of visible)if(!keep.has(key)&&(node!==focused||!filtered.some(r=>r.category+':'+r.id===key))){node.remove();visible.delete(key)}
  if(!grid)break;
  const anchorRow=catalogRowAt(pane.scrollTop),anchorOffset=pane.scrollTop-rowOffsets[anchorRow];
  for(const node of visible.values()){const height=node.offsetHeight;if(height>0&&cardSizes.get(node.dataset.key)!==height){cardSizes.set(node.dataset.key,height);changed=true}}
  if(!changed)break;
  catalogOffsets(true);body.style.height=rowOffsets.at(-1)+'px';
  for(const node of visible.values())node.style.top=rowOffsets[Math.floor((Number(node.getAttribute('aria-posinset'))-1)/cols)]+'px';
  pane.scrollTop=wasBottom?pane.scrollHeight-pane.clientHeight:(rowOffsets[anchorRow]||0)+anchorOffset;
 }
 // Measurement can add an earlier row in a later pass. Keep DOM/Tab order in
 // resource order, moving siblings around the active row without detaching it.
 const ordered=[...visible.values()].sort((a,b)=>Number(a.getAttribute('aria-posinset'))-Number(b.getAttribute('aria-posinset')));
 let next=null;for(let i=ordered.length-1;i>=0;i--){const node=ordered[i];if(node!==focused&&node.nextElementSibling!==next)body.insertBefore(node,next);next=node;}
 if(reset&&focused&&!focused.isConnected&&document.activeElement===document.body)visible.get(focused.dataset.key)?.querySelector('button').focus({preventScroll:true});
}
function initCatalogViews(){
 const group=document.createElement('div');group.className='catalog-view-controls';group.setAttribute('role','group');group.setAttribute('aria-label','资源显示方式');
 const tools=$('load').parentElement;tools.before(group);$('list').dataset.layout=catalogLayout;
 const apply=value=>{catalogLayout=value;$('list').dataset.layout=value;for(const b of group.children)b.setAttribute('aria-pressed',String(b.dataset.layout===value));try{localStorage.setItem('fluxscope.catalog.layout',value)}catch{}draw(true)};
 for(const [value,kind,label] of [['grid','grid','卡片'],['list','list','列表']]){const b=document.createElement('button');b.type='button';b.className='secondary';b.dataset.layout=value;setActionIcon(b,kind,label,label);b.onclick=()=>apply(value);group.append(b)}
 apply(catalogLayout);
}
async function load(force=false){
 if(loading)return;loading=true;loadController=new AbortController();const previous=current,t=performance.now();
 $('load').disabled=true;$('auth-load').disabled=true;$('cancel-load').hidden=false;$('message').textContent='正在读取目录…';
 try{
  const result=await Cloud.index({refresh:force,signal:loadController.signal,onProgress:value=>{if(!previous?.complete||value.complete){current=value;if(value.complete)filters(false);else apply(false)}$('message').textContent=value.complete?'目录已读取':'正在读取目录：'+value.items.length+' / '+value.total}});
  current=result;if(Cloud.direct)$('direct-auth').open=false;$('message').textContent='目录 '+result.total+' 项 · '+((performance.now()-t)/1000).toFixed(2)+' 秒';
 }catch(e){if([401,403].includes(e.status)){current=null;filters();if(Cloud.direct)$('direct-auth').open=true}else if(previous?.complete){current=previous;filters(false)}$('message').textContent=e.name==='AbortError'?'目录读取已取消。':String(e)+' · 可点击刷新目录重试。'}
 finally{loading=false;loadController=null;$('load').disabled=false;$('auth-load').disabled=false;$('cancel-load').hidden=true;draw()}
}
async function openDetail(row){
 const serial=++detailSerial;detailController?.abort();detailController=new AbortController();lastFocus=document.activeElement;
 const dialog=$('resource-detail');$('detail-title').textContent='资源文件';$('detail-meta').replaceChildren();$('detail-files').replaceChildren();$('detail-status').textContent='正在读取文件信息…';if(!dialog.open)dialog.showModal();
 try{
  const item=await Cloud.detail(row,current.revision,detailController.signal);if(serial!==detailSerial)return;
  for(const [name,value] of [['名称',FC.clean(item.name)||item.original_id],['任务',FC.label(FC.profile(row),row)],['资源类别',categories[row.category]],['兼容性',compatibility(item)],['实验组',item.collection],['模型',row.model_name||(row.category==='models'?item.name:'')],['数据集',item.dataset_name||item.dataset],['资源标识',item.original_id]]){
   if(value==null||value==='')continue;const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=name;dd.textContent=String(value);$('detail-meta').append(dt,dd);
  }
  for(const [role,file] of Object.entries(item.files||{})){
   if(!/^[a-f0-9]{64}$/.test(file.sha256)||!Number.isSafeInteger(file.size)||file.size<1||typeof file.name!=='string')throw Error('文件声明无效，请刷新目录');
   const line=document.createElement('div');line.className='catalog-file';const label=document.createElement('span');label.textContent=(role==='path'?(row.category==='weights'?'权重':row.category==='datasets'?'数据文件':'文件'):roles[role]||role)+' · '+file.name+' · '+fmt(file.size);line.append(label);
   const a=document.createElement('a');a.className='secondary';a.href=Cloud.direct?'#':'/api/hub/blob?sha='+file.sha256;a.download=file.name;setActionIcon(a,'download','下载 '+file.name);
   a.onclick=async e=>{
    if(downloadBusy){e.preventDefault();return}
    if(Cloud.direct){e.preventDefault();downloadBusy=true;$('detail-status').textContent='正在下载并校验 '+file.name;
     try{await Cloud.download(file);$('detail-status').textContent='下载校验通过';$('message').textContent='已下载 '+file.name}catch(err){$('detail-status').textContent=String(err)}finally{downloadBusy=false}
    }else{if(!confirm('通过 ESP32 下载 '+file.name+'（'+fmt(file.size)+'）？')){e.preventDefault();return}$('detail-status').textContent='已发起下载，请查看浏览器下载记录。'}
   };line.append(a);$('detail-files').append(line);
  }
  $('detail-status').textContent=$('detail-files').children.length?'':'内置模型定义，没有独立文件。';
 }catch(e){if(serial===detailSerial&&e.name!=='AbortError')$('detail-status').textContent=String(e)+' · 资源变化时请刷新目录。'}
}
initCatalogViews();
setActionIcon($('find'),'search','搜索');
$('resource-detail').addEventListener('close',()=>{
 const dialog=$('resource-detail');if(dialog.open)return; // A queued event may belong to a previous opening.
 ++detailSerial;detailController?.abort();const active=document.activeElement;
 if(active&&active!==document.body&&!dialog.contains(active)&&active!==lastFocus)return;
 if(lastFocus?.isConnected)lastFocus.focus();else $('search').focus();
});$('detail-close').onclick=()=>$('resource-detail').close();
const scheduleCatalogDraw=()=>{if(!catalogFrame)catalogFrame=requestAnimationFrame(()=>{catalogFrame=0;draw()})};
$('list').addEventListener('scroll',scheduleCatalogDraw,{passive:true});new ResizeObserver(scheduleCatalogDraw).observe($('list'));
document.fonts?.ready.then(scheduleCatalogDraw);
$('task').onchange=()=>{choices('collection',FC.options(current?.items||[],r=>r.collection,r=>!$('task').value||FC.profile(r)===$('task').value),'全部实验组');apply()};$('group').onchange=$('collection').onchange=apply;
$('search').oninput=()=>apply();$('search').addEventListener('search',()=>apply());$('search').onkeydown=e=>{if(e.key==='Escape'){$('search').value='';apply()}};$('find').onclick=apply;$('load').onclick=()=>load(true);$('cancel-load').onclick=()=>loadController?.abort();
if(Cloud.direct){$('catalog-sd-link').hidden=true;$('mode').textContent='直接连接资源服务器';$('home').href='/pc.html';$('home').textContent='工作台'}
Cloud.setup(()=>{current=null;filters();load(true)});
