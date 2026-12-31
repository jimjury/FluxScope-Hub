/* Shared icon fallback: begin */
if(typeof setActionIcon!=='function')window.setActionIcon=function(e,k,l,v=''){if(!e)return e;e.textContent=v||({search:'搜索',files:'查看文件',download:'下载',refresh:'刷新',next:'下一页'}[k]||l);e.setAttribute('aria-label',l);return e};
/* Shared icon fallback: end */
addEventListener('DOMContentLoaded',function(){
 var field=document.getElementById('job-id');if(!field)return;
 var box=document.createElement('section');box.className='panel';box.id='server-history';
 var heading=document.createElement('h2');heading.textContent='服务器历史任务';
 var label=document.createElement('label');label.htmlFor='server-job-list';label.textContent='选择任务';
 var list=document.createElement('select');list.id='server-job-list';list.append(new Option('先加载服务器任务',''));
 var actions=document.createElement('div');actions.style.cssText='display:flex;flex-wrap:wrap;gap:10px;margin-top:14px';
 var refresh=document.createElement('button');setActionIcon(refresh,'refresh','加载 / 刷新任务');
 var next=document.createElement('button');setActionIcon(next,'next','下一页');next.disabled=true;
 var open=document.createElement('button');open.textContent='查询选中任务';open.disabled=true;
 var message=document.createElement('p');message.setAttribute('role','status');message.style.overflowWrap='anywhere';
 actions.append(refresh,next,open);box.append(heading,label,list,actions,message);field.closest('section').after(box);
 var offset=0,busy=false,generation=0;
 function clear(){generation++;busy=false;refresh.disabled=false;list.replaceChildren(new Option('先加载服务器任务',''));offset=0;next.disabled=open.disabled=true;message.textContent='';}
 document.getElementById('forget-compute').addEventListener('click',clear);
 document.getElementById('compute-token').addEventListener('input',clear);
 document.getElementById('node-select').addEventListener('change',clear);
 async function load(start){if(busy)return;var requestGeneration=++generation;busy=true;refresh.disabled=next.disabled=true;message.textContent='正在读取任务…';
  try{var result=await call('history',{offset:start,job:'00000000000000000000000000000000'});if(requestGeneration!==generation)return;list.replaceChildren(new Option('选择服务器任务',''));result.items.forEach(function(item){var o=new Option(item.job.slice(0,8)+' · '+item.status+' · '+item.model,item.job);o.title=item.job;list.append(o);});offset=result.next_offset;next.disabled=offset>=result.total;message.textContent='共 '+result.total+' 个任务；选中后点击查询。';}
  catch(e){if(requestGeneration!==generation)return;message.textContent=String(e)+'；可继续使用原任务编号查询。';next.disabled=true;}
  finally{if(requestGeneration===generation){busy=false;refresh.disabled=false;open.disabled=!list.value;}}}
 refresh.onclick=function(){load(0);};next.onclick=function(){load(offset);};list.onchange=function(){open.disabled=!list.value;};
 open.onclick=function(){if(busy||!list.value)return;field.value=list.value;field.dispatchEvent(new Event('input'));document.getElementById('resume').click();};
});
