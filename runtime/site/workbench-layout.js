/* Shared workbench presentation. Existing controllers retain all data, inference and storage actions. */
window.FluxWorkbenchLayout=true;
(()=>{'use strict';
 const $=id=>document.getElementById(id),el=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text)n.textContent=text;return n;};
 const pulse='<svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="currentColor"/><path d="M5 17h5l3-9 5 17 4-11 2 3h3" fill="none" stroke="white" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
 const icons={play:'<path d="m8 5 11 7-11 7Z"/>',pause:'<path d="M8 5v14M16 5v14"/>',tools:'<path d="M4 6h16M4 12h16M4 18h16M9 3v6M15 9v6M9 15v6"/>',more:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>'};
 const svg=kind=>'<svg viewBox="0 0 24 24" aria-hidden="true">'+icons[kind]+'</svg>';
 function disclosure(label,cls){const d=el('details','preview-disclosure '+(cls||'')),s=el('summary','',label);d.append(s);return d;}
 function header(){
  const h=el('header','preview-header'),inner=el('div','preview-header-inner'),a=el('a','preview-brand');a.href='/';a.innerHTML=pulse+'<span>FluxScope</span>';
  const nav=el('nav','preview-nav');nav.setAttribute('aria-label','设备页面');
  for(const [name,url] of [['设备首页','/'],['观测台','/fluxscope/'],['资源库','/resources.html'],['云端推理','/compute.html']]){const link=el('a','',name);link.href=url;if(location.pathname===url||(url==='/fluxscope/'&&location.pathname.startsWith('/professional/')))link.classList.add('active');nav.append(link);}
  const manage=disclosure('设备管理','preview-nav-menu'),deviceOptions=el('div','preview-device-options');deviceOptions.id='previewDeviceOptions';for(const [name,url] of [['网络管理','/network.html'],['扫码访问','/share.html'],['连接设备','/devices.html'],['健康与更新','/health.html'],['电脑工作台','/pc.html']]){const link=el('a','',name);link.href=url;deviceOptions.append(link);}manage.append(deviceOptions);manage.querySelector('summary').setAttribute('aria-controls',deviceOptions.id);manage.addEventListener('toggle',()=>manage.querySelector('summary').setAttribute('aria-expanded',String(manage.open)));nav.append(manage);inner.append(a,nav);h.append(inner);
  if(document.documentElement.dataset.workbenchEntry==='professional'||document.documentElement.dataset.deviceHost==='cloud'){nav.replaceChildren();for(const original of document.querySelectorAll('.rail nav button[data-tab]')){const button=el('button','',original.querySelector('span')?.textContent||original.textContent);button.type='button';button.dataset.targetTab=original.dataset.tab;button.onclick=()=>original.click();const sync=()=>{button.classList.toggle('active',original.classList.contains('active'));button.setAttribute('aria-current',original.classList.contains('active')?'page':'false');};new MutationObserver(sync).observe(original,{attributes:true,attributeFilter:['class']});sync();nav.append(button);}}
  document.body.prepend(h);document.addEventListener('click',e=>{for(const d of document.querySelectorAll('.preview-nav-menu[open],.preview-actions-menu[open]'))if(!d.contains(e.target)||(d.contains(e.target)&&e.target.closest('button,a')))d.open=false;});document.addEventListener('keydown',e=>{if(e.key==='Escape')for(const d of document.querySelectorAll('.preview-nav-menu[open],.preview-actions-menu[open]')){d.open=false;d.querySelector('summary')?.focus();}});return h;
 }
 function modal(title,id){const d=el('dialog','preview-tool-dialog');d.id=id;d.setAttribute('aria-label',title);const head=el('div','modal-head'),h=el('h2','',title),close=dialogCloseButton('','关闭'+title);close.onclick=()=>d.close();head.append(h,close);d.append(head);document.body.append(d);return d;}
 function trigger(label,dialog,id){const b=el('button','secondary preview-tool-trigger');b.type='button';if(id)b.id=id;b.innerHTML=svg('tools')+'<span>'+label+'</span>';b.onclick=()=>dialog.showModal();return b;}
 function workbench(){
  if(document.body.classList.contains('flux-workbench'))return;
  document.body.classList.add('flux-workbench');
  header();const main=document.querySelector('main'),rail=document.querySelector('.rail'),studio=$('studioPage'),chart=document.querySelector('.chart-card'),readout=document.querySelector('.readout-card');
  const top=document.querySelector('.topbar');main.prepend(top);const heading=el('div','preview-page-heading'),title=el('div','preview-title-block'),h=el('h1','','观测台');title.append(h);heading.append(title);top.before(heading);
  // The original navigation buttons keep their original click callbacks.
  const nav=rail.querySelector('nav');nav.classList.add('preview-work-nav');
  const originalTitle=$('pageTitle');if(originalTitle){h.replaceChildren(originalTitle);const updateTitle=()=>{const text=originalTitle.textContent.replace('推理观测台','观测台');if(text!==originalTitle.textContent)originalTitle.textContent=text;};new MutationObserver(updateTitle).observe(originalTitle,{childList:true,subtree:true});updateTitle();}
  const shell=el('div','preview-observe-shell');studio.before(shell);shell.append(rail,studio,$('rawPage'));const config=rail.querySelector('.config-panel');const brand=rail.querySelector('.brand');if(brand)brand.remove();rail.querySelector('.rail-title')?.remove();const railFoot=rail.querySelector('.rail-foot');if(railFoot)main.querySelector('footer').append(railFoot);
  const configHead=el('div','preview-config-head');configHead.append(el('h2','','实验配置'));rail.prepend(configHead);
  const profile=rail.querySelector('.profile-switch');if(profile)config.prepend(profile);
  // Compact primary choices, with the same selectors and file actions in explicit groups.
  const prediction=config.querySelector('.prediction-config');
  if(prediction){const modelGroup=disclosure('模型与权重','preview-model-group');const weight=$('weightSelect')?.parentElement,model=$('modelSelect')?.parentElement;prediction.append(modelGroup);const originalLabel=prediction.querySelector('.section-label');if(originalLabel)modelGroup.append(originalLabel);for(const n of [model,weight,$('chooseLocalModel'),$('weightNote')])if(n)modelGroup.append(n);}
  else if($('sohMode')){const modelGroup=disclosure('模型与迁移任务','preview-model-group');$('collectionSelect')?.parentElement.after(modelGroup);for(const n of [$('modelSelect')?.parentElement,$('weightSelect')?.parentElement,$('chooseLocalModel')])if(n)modelGroup.append(n);}
  const dataGroup=disclosure('数据来源与导入','preview-data-group');const sourceGroup=disclosure('视图与云端结果','preview-source-group');const linkGroup=disclosure('更多入口','preview-link-group');
  const dataLabel=$('datasetGroup')?.parentElement;if(dataLabel)dataGroup.append(dataLabel);for(const id of ['chooseLocalData','sdOpen','dataNote'])if($(id))dataGroup.append($(id));
  for(const n of [...config.children]){if(n.classList.contains('data-view-control')||n.id==='remoteRunSource'||n.id==='remoteRunPicker')sourceGroup.append(n);else if(n.tagName==='A')linkGroup.append(n);else if(n.classList.contains('section-label')){if(n.contains($('goImport')))dataGroup.prepend(n);else n.remove();}}
  if(dataGroup.children.length>1)config.append(dataGroup);if($('openAdvanced'))config.append($('openAdvanced'));if(sourceGroup.children.length>1)config.append(sourceGroup);if(linkGroup.children.length>1)config.append(linkGroup);
  // The four original metric nodes become rows in the current-prediction card.
  const stats=readout.querySelector('.readout-stats'),metrics=studio.querySelector('.metric-grid');if(metrics){stats.append(metrics);metrics.classList.add('preview-readout-metrics');for(const card of metrics.children){const label=card.querySelector(':scope>span'),value=card.querySelector(':scope>div');if(label&&value){label.title=label.textContent;label.textContent=label.textContent.includes('RMSE')?'RMSE':label.textContent.includes('MAE')?'MAE':label.textContent;const caption=card.querySelector('p');if(caption)value.title=caption.textContent;}}}
  // Overview and point-error plot are secondary details, absent from the main workspace.
  const detail=modal('运行详情','previewRunDetails'),performance=studio.querySelector('.performance-card'),residual=readout.querySelector('.residual-chart');if(performance){performance.querySelector('h2').textContent='性能明细';detail.append(performance);}if(residual)detail.append(residual);
  const actions=document.querySelector('.top-actions'),plotTools=document.querySelector('.primary-chart-tools');
  // Restore the original icon controls to the plot heading; keep their callbacks and tooltip labels.
  chart.querySelector('.card-head').append(plotTools);
  const tools=el('div','preview-heading-actions');heading.append(tools);
  const experiments=$('experimentToolsOpen');if(experiments){experiments.classList.add('preview-tool-trigger');experiments.insertAdjacentHTML('afterbegin',svg('tools'));tools.append(experiments);}if($('openResults'))tools.append($('openResults'));
  const menu=disclosure('更多操作','preview-actions-menu');const menuBody=el('div','preview-action-list');menu.append(menuBody);actions.classList.add('preview-secondary-actions');menuBody.append(nav,actions);actions.append(trigger('运行详情',detail,'previewRunDetailsOpen'));tools.append(menu);
  // These groups reuse every original action; the original toolbar's named grid areas must not position menu items.
  const demoGroup=el('div','preview-menu-group'),displayGroup=el('div','preview-menu-group');demoGroup.setAttribute('role','group');demoGroup.setAttribute('aria-label','示例与运行详情');displayGroup.setAttribute('role','group');displayGroup.setAttribute('aria-label','显示与下载');
  for(const id of ['demoCard','exitDemo','previewRunDetailsOpen'])if($(id))demoGroup.append($(id));for(const id of ['themeToggle','exportPackage'])if($(id))displayGroup.append($(id));actions.append(demoGroup,displayGroup);
  // Retain a single reserved, non-overlapping feedback row above all content.
  const status=el('div','preview-status-row');if($('connection'))status.append($('connection'));if($('toast'))status.append($('toast'));top.replaceChildren(status);$('preview-mode')?.remove();
  // Chart transport follows the plot. Its original state/action buttons remain the source of truth.
  const bar=$('transport');chart.append(bar);const start=$('startBtn'),pause=$('pauseBtn'),buttons=bar.querySelector('.transport-buttons');start.classList.add('preview-execute');pause.classList.add('preview-execute');buttons.append($('stopBtn'));
  const subtitle=$('transportSubtitle');const clearIdleSubtitle=()=>{if(subtitle.textContent.trim()==='等待开始推理')subtitle.textContent='';};new MutationObserver(clearIdleSubtitle).observe(subtitle,{childList:true,characterData:true,subtree:true});clearIdleSubtitle();
  // Keep the truth legend discoverable before data is selected, while accurately disabling it when no truth exists.
  const truthLegend=$('mainTruthLegend');const syncTruthAvailability=()=>{const missing=truthLegend.classList.contains('hidden');truthLegend.disabled=missing;truthLegend.title=missing?'尚未绑定真实值；选择数据并设置真值列后可显示':'显示/隐藏所有真实值曲线';};new MutationObserver(syncTruthAvailability).observe(truthLegend,{attributes:true,attributeFilter:['class']});syncTruthAvailability();
  // Name, original zoom/export tools and close button share an aligned header in the feature inspector.
  const signal=$('signalDialog'),signalHead=signal.querySelector('.modal-head'),signalTools=signal.querySelector('.signal-detail-tools');signalHead.insertBefore(signalTools,$('closeSignalDialog'));
  const sync=()=>{const active=!!(typeof S!=='undefined'&&S.active);if(start.hidden!==active)start.hidden=active;if(pause.hidden===active)pause.hidden=!active;for(const [node,text,kind]of [[start,start.textContent.includes('回放云端')?'回放云端结果':'执行推理','play'],[pause,pause.textContent.includes('继续')?'继续':'暂停',pause.textContent.includes('继续')?'play':'pause']]){if(node.textContent!==text||!node.querySelector('svg'))node.innerHTML=svg(kind)+'<span>'+text+'</span>';if(node.getAttribute('aria-label')!==text)node.setAttribute('aria-label',text);}};
  for(const node of [start,pause])new MutationObserver(sync).observe(node,{attributes:true,childList:true,subtree:true,characterData:true});document.addEventListener('fluxscope-run-change',()=>queueMicrotask(sync));sync();
  const lower=studio.querySelector('.lower-grid');lower.classList.add('preview-input-region');
  // SOH multi-segment cards use the same available plot space as the single plot.
  const segmentGrid=$('sohGrid');if(segmentGrid){const fitSegmentPlots=()=>{let changed=false;for(const canvas of segmentGrid.querySelectorAll(':scope>article>canvas')){const plot=el('div','preview-segment-plot');canvas.before(plot);plot.append(canvas);changed=true;}if(changed)requestAnimationFrame(()=>window.sohProfile?.drawGroups());};new MutationObserver(fitSegmentPlots).observe(segmentGrid,{childList:true});fitSegmentPlots();}
  // New layout scrolls naturally; execution never depends on viewport height.
  // CSS zoom changes the available layout width without changing window.innerWidth.
  // Reuse the existing responsive rules in their original order for that actual width.
  const zoomStyle=el('style');zoomStyle.id='workbenchZoomRules';document.head.append(zoomStyle);let zoomKey='';
  function fitZoom(width){const scaled=width<innerWidth-2,key=scaled?String(Math.round(width)):'';if(key===zoomKey)return;zoomKey=key;const rules=[];if(scaled)for(const sheet of document.styleSheets){if(sheet.ownerNode===zoomStyle||!/(?:ui-theme|workbench-layout|workbench-refinement)\.css(?:\?|$)/.test(sheet.href||''))continue;try{for(const rule of sheet.cssRules){if(rule.type!==CSSRule.MEDIA_RULE||!/(?:min|max)-width\s*:/.test(rule.conditionText))continue;const condition=rule.conditionText.replace(/\((min|max)-width:\s*([\d.]+)px\)/g,(_,kind,value)=>((kind==='max'?width<=Number(value):width>=Number(value))?'(min-width: 0px)':'(max-width: 0px)'));if(matchMedia(condition).matches)for(const child of rule.cssRules)rules.push(child.cssText);}}catch{}}zoomStyle.textContent=rules.join('\n');}
  const disclosureStates=new Map();
  window.FluxMobileLayout=initMobileWorkAreas({adapted:true,brand:document.querySelector('.preview-brand'),headHost:heading,nav,actions,more:[document.querySelector('.preview-nav'),experiments,$('openResults')],beforeFit:width=>{fitZoom(width);document.body.classList.toggle('preview-narrow',width<=950);document.body.classList.toggle('preview-extra-narrow',width<320);},enter:()=>{for(const d of config.querySelectorAll('.preview-disclosure')){disclosureStates.set(d,d.open);d.open=true;}},leave:()=>{for(const [d,open]of disclosureStates)d.open=open;disclosureStates.clear();}});
  // SOH uses its original task adapter, which replaces configuration fields on initial load.
  document.body.dataset.workbenchLayout='device-design-1';
  const entry=new URL(location.href).searchParams.get('entry');if(entry==='sd')$('sdOpen')?.click();if(entry==='recording'){const openRecording=()=>{if(!$('recordingTools'))return false;$('experimentToolsOpen')?.click();$('toolTab-live')?.click();$('recordingTools').open=true;$('recordingTools').scrollIntoView({block:'nearest'});return true;};if(!openRecording()){let attempt=0;const timer=setInterval(()=>{if(openRecording()||++attempt>100)clearInterval(timer);},100);}}
  window.FluxAxisView?.init();
  window.FluxCorrelationUI?.init();
  finishWorkbenchLoading();
 }
 function init(){let favicon=document.querySelector('link[rel=icon]');if(!favicon){favicon=document.createElement('link');favicon.rel='icon';document.head.append(favicon);}favicon.href=new URL('./favicon.svg',document.currentScript?.src||location.href).href;if($('mainChart')){if(window.FluxWorkbenchReady&&$('experimentToolsOpen')&&($('openAdvanced')||$('sohMode'))){workbench();return true;}return false;}return true;}
 document.addEventListener('fluxscope-workbench-ready',init);
 document.addEventListener('fluxscope-task-ready',init);
 addEventListener('load',()=>{if(init())return;let count=0;const timer=setInterval(()=>{if(init()||++count>150)clearInterval(timer);},100);},{once:true});
})();
