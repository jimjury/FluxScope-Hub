'use strict';
const actionSymbols={'delete': '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7"/>', 'chart': '<path d="M4 4v16h16M7 14l4-5 4 3 5-7"/>', 'report': '<path d="M14 3H5v18h14V8l-5-5Zm0 0v5h5M12 10v7m-3-3 3 3 3-3"/>', 'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>', 'copy': '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>', 'recognize':'<path d="M4 7V4h3m10 0h3v3M4 17v3h3m10 0h3v-3M3 12h18"/>', 'grid':'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>', 'list':'<path d="M8 5h13M8 12h13M8 19h13M3 5h1M3 12h1M3 19h1"/>', 'refresh': '<path d="M20 9a8.5 8.5 0 1 0 .8 5M20 3v6h-6"/>', 'remove': '<path d="M6 12h12"/>', 'up': '<path d="m6 12 6-6 6 6M12 6v14"/>',"search":"<circle cx=\"10.5\" cy=\"10.5\" r=\"6.5\"/><path d=\"m16 16 5 5\"/>","files":"<path d=\"M15 2H6v16h14V7l-5-5Zm0 0v5h5M3 6v15h13\"/>","download":"<path d=\"M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5\"/>","prev":"<path d=\"m15 6-6 6 6 6\"/>","next":"<path d=\"m9 6 6 6-6 6\"/>","plus":"<path d=\"M12 4v16M4 12h16\"/>","locate":"<circle cx=\"12\" cy=\"12\" r=\"7\"/><circle cx=\"12\" cy=\"12\" r=\"2\"/><path d=\"M12 1v4m0 14v4M1 12h4m14 0h4\"/>","expand":"<path d=\"M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5\"/>","collapse":"<path d=\"M3 8h5V3m8 0v5h5M3 16h5v5m8 0v-5h5\"/>","window":"<rect x=\"3\" y=\"9\" width=\"12\" height=\"12\" rx=\"1\"/><path d=\"M9 3h12v12M13 11l8-8\"/>","dock":"<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><path d=\"M14 3v18m-9-9h6m-3-3 3 3-3 3\"/>","move":"<path d=\"M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3m14-6 3 3-3 3\"/>","sun":"<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5\"/>","moon":"<path d=\"M20.5 13A9 9 0 0 1 11 3.5 9 9 0 1 0 20.5 13Z\"/>","image":"<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\"/><circle cx=\"8\" cy=\"8\" r=\"1\"/><path d=\"m3 17 5-5 4 4 3-3M18 10v8m-3-3 3 3 3-3\"/>","folder":"<path d=\"M3 9V5h6l2 3h10v3M3 9h18l-4 11H2L3 9Z\"/>","eye":"<path d=\"M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/>","eyeOff":"<path d=\"m3 3 18 18M10 5a12 12 0 0 1 12 7 18 18 0 0 1-4 5M6 6a18 18 0 0 0-4 6s4 7 10 7a12 12 0 0 0 5-1\"/>","eject":"<path d=\"m12 3 8 11H4l8-11ZM4 18h16v3H4z\"/>","undo":"<path d=\"M3 10a9 9 0 1 1 1 9M3 3v7h7\"/>","broom":"<path d=\"m17 3-7 10M6 11l9 6-5 5-8-5 4-6Zm-1 6 3 2m0-5 5 3\"/>","columns":"<rect x=\"3\" y=\"4\" width=\"18\" height=\"16\" rx=\"2\"/><path d=\"M10 4v16m5-16v16\"/>","unpin":"<path d=\"m3 3 18 18M8 8l-4 4 8 3 3 5 2-3M15 4l5 5-4 3M4 20l5-5\"/>","check":"<path d=\"m5 12 4 4 10-10\"/>","save":"<path d=\"M4 3h13l4 4v14H3V3h1Zm3 0v6h10V3M7 21v-8h10v8\"/>"};
function actionIconMarkup(kind){
 if(!actionSymbols[kind])throw Error('Unknown action icon: '+kind);
 return '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'+actionSymbols[kind]+'</svg>';
}
function setActionIcon(element,kind,label,visible=''){
 if(!element)return element;
 element.classList.toggle('symbol-button',!visible);element.classList.toggle('icon-label-button',!!visible);
 element.classList.toggle('symbol-refresh',kind==='refresh'&&!visible);element.dataset.actionIcon=kind;
 element.setAttribute('aria-label',label);element.title=label;element.innerHTML=actionIconMarkup(kind);
 if(visible){const span=document.createElement('span');span.textContent=visible;element.append(span)}
 return element;
}
function symbolButton(id,label,kind){
 const button=document.createElement('button');button.type='button';if(id)button.id=id;
 return setActionIcon(button,kind,label);
}

// Shared modal close control; callers keep their existing close/cancel action.
function dialogCloseButton(id,label='关闭'){
 const button=document.createElement('button');button.type='button';button.className='dialog-close';
 if(id)button.id=id;button.setAttribute('aria-label',label);button.title=label;
 button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg>';return button;
}

// Pointer feedback and keyboard focus are distinct presentation states.
(()=>{if(window.fluxInputModalityInstalled)return;window.fluxInputModalityInstalled=true;
 document.addEventListener('pointerdown',()=>document.documentElement.dataset.inputModality='pointer',true);
 document.addEventListener('keydown',e=>{if(['Tab','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Home','End'].includes(e.key))document.documentElement.dataset.inputModality='keyboard'},true);
})();
/* Shared action helpers: end */

// Older CSSOM implementations may serialize zoom as a percentage or a keyword.
function cssPageZoom(){
 const value=String(getComputedStyle(document.documentElement).zoom||'1').trim(),number=parseFloat(value);
 const scale=/%$/.test(value)?number/100:number;
 return Number.isFinite(scale)&&scale>0?scale:1;
}

function signalPageCapacity(){
  const available=innerWidth/cssPageZoom();
  if(available<600)return 1;
  if(available<=950)return Math.min(2,SIGNAL_PAGE_SIZE);
  const width=$('featureCharts')?.clientWidth||600;
  return Math.max(1,Math.min(SIGNAL_PAGE_SIZE,Math.floor(width/140)));
}
function initWorkspaceLayout(){
  for(const [id,kind,label] of [['targetPrev','prev','上一页'],['targetNext','next','下一页'],['signalPrev','prev','上一页'],['signalNext','next','下一页'],['rawPrev','prev','上一页'],['rawNext','next','下一页'],['scanEnvs','refresh','重新扫描'],['addOutput','plus','添加输出'],['floatChartTip','window','浮窗'],['dockChartTip','dock','收回'],['dragChartTip','move','拖动']])setActionIcon($(id),kind,label);
  for(const [id,kind,label] of [['downloadCsv','download','预测 CSV'],['downloadSummary','download','统计 JSON'],['downloadReport','report','运行报告'],['pickDataFile','folder','选择文件'],['pickModelFile','folder','选择文件'],['clearTargetCursor','unpin','解除游标'],['detailsToggle','chart','完整统计']])setActionIcon($(id),kind,label,label);
  setActionIcon($('themeToggle'),document.documentElement.dataset.theme==='dark'?'sun':'moon','切换主题');

  const refreshCapacity=()=>{if(S.signalView&&S.tab==='studio'&&signalPageCapacity()!==S.signalView.pageSize)renderSignalBrowser();};
  window.addEventListener('resize',refreshCapacity);
  // Tab visibility changes the available width without a window resize event.
  let featureFrame=0;const featureResize=new ResizeObserver(()=>{if(!featureFrame)featureFrame=requestAnimationFrame(()=>{featureFrame=0;refreshCapacity();});});featureResize.observe($('featureCharts'));
  const targets=document.createElement('dialog');targets.id='otherTargetsDialog';
  targets.innerHTML='<div class="modal-head"><h2>其他预测目标</h2><button type="button" class="dialog-close" id="closeOtherTargets" aria-label="关闭" title="关闭"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div>';
  document.body.append(targets);targets.append($('targetPages'),$('extraTargets'));
  const more=document.createElement('button');more.id='openOtherTargets';more.type='button';more.className='secondary';more.textContent='查看其他目标';
  $('targetNavigation').append(more);more.onclick=()=>{targets.showModal();scheduleDraw();};$('closeOtherTargets').onclick=()=>targets.close();
  const columns=document.createElement('dialog');columns.id='rawColumnsDialog';
  columns.innerHTML='<div class="modal-head"><h2>显示哪些数据列</h2><button type="button" class="dialog-close" id="closeRawColumns" aria-label="关闭" title="关闭"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><div class="column-actions"><button id="rawSelectAll" class="secondary">全部显示</button><button id="rawSelectNone" class="secondary">全部隐藏</button></div><div id="rawColumnChecks"></div>';
  document.body.append(columns);
  const choose=document.createElement('button');choose.id='chooseRawColumns';choose.className='secondary';choose.textContent='选择数据列';
  setActionIcon(choose,'columns','选择数据列','选择数据列');setActionIcon(more,'chart','查看其他目标','查看其他目标');setActionIcon($('rawSelectAll'),'eye','全部显示','全部显示');setActionIcon($('rawSelectNone'),'eyeOff','全部隐藏','全部隐藏');$('rawTools').append(choose);choose.onclick=()=>{renderRawColumnChoices();columns.showModal();};$('closeRawColumns').onclick=()=>columns.close();
  $('rawSelectAll').onclick=()=>{S.raw.hidden.clear();renderRawColumnChoices();renderRawCharts();};
  $('rawSelectNone').onclick=()=>{S.raw.data.columns.forEach(c=>S.raw.hidden.add(c));renderRawColumnChoices();renderRawCharts();};
  $('rawColumnChecks').onchange=e=>{if(!e.target.matches('input'))return;const {value,checked}=e.target;checked?S.raw.hidden.delete(value):S.raw.hidden.add(value);renderRawCharts();};
  // File-first import: existing definitions and manifests need no repeated schema entry.
  const model=$('importModelCard'),drop=$('importWeightFile').closest('.dropzone');
  model.querySelector('h2').after(drop);
  const modelHeading=document.createElement('div');modelHeading.className='import-heading';model.querySelector('h2').before(modelHeading);modelHeading.append(model.querySelector('h2'));
  const modes=document.createElement('div');modes.className='model-mode-buttons';modes.setAttribute('role','group');modes.setAttribute('aria-label','模型登记方式');
  modes.innerHTML='<button id="newImportDefinition" type="button" class="secondary" aria-pressed="true">新建模型</button><button id="reuseImportDefinition" type="button" class="secondary" aria-pressed="false">复用已有模型</button>';
  modelHeading.append(modes);
  const schema=document.createElement('details');schema.id='newModelDetails';schema.open=true;schema.className='import-details';schema.innerHTML='<summary>模型输入、适配方式与预测目标</summary>';
  model.insertBefore(schema,$('importModelBtn'));
  const adapterRow=$('adapterField').parentElement;
  for(const node of [adapterRow,$('importFeatures').parentElement,$('importPluginFile').parentElement,$('importScalerFile').parentElement,$('legacyOutputFields'),$('importWarmup').parentElement,$('outputSchema'),$('modelSchemaHint')])schema.append(node);
  const dataOptions=document.createElement('details');dataOptions.id='dataImportOptions';dataOptions.open=true;dataOptions.className='import-details';dataOptions.innerHTML='<summary>名称与格式设置（可选）</summary>';
  $('importDataBtn').before(dataOptions);
  dataOptions.append($('dataNameField'),$('importSheet').closest('.two'),$('arrayKey').closest('.two'));
  $('importModelCard').querySelector('#modelImportHelp').textContent='选择模型文件，或将权重关联到已有模型。';
  $('modelImportHelp').classList.add('quiet-help');
  for(const [card,heading,help,picker] of [[$('importDataCard'),$('importDataCard').querySelector('.import-heading'),$('importDataCard').querySelector('.import-help'),$('importDataFile').closest('.dropzone')],[model,modelHeading,$('modelImportHelp'),drop]]){
    const lead=document.createElement('div');lead.className='import-lead';card.prepend(lead);lead.append(heading,help,picker);
  }
  $('newImportDefinition').onclick=()=>setImportDefinitionMode(false);
  $('reuseImportDefinition').onclick=()=>setImportDefinitionMode(true);
  const library=$('libraryStats').closest('.form-card');library.classList.add('condition-library');
  library.querySelector('h2').textContent='本地模型与工况';
  const tools=document.createElement('div');tools.className='library-filters';
  tools.innerHTML='<label>实验分组<select id="libraryGroup"></select></label><label>查找模型或工况<input id="libraryQuery" type="search" placeholder="例如 GRU、-10℃、UDDS"></label><button id="libraryPrev" class="secondary">上一页</button><span id="libraryPage" role="status"></span><button id="libraryNext" class="secondary">下一页</button>';
  $('libraryTable').parentElement.before(tools);
  setActionIcon($('libraryPrev'),'prev','上一页');setActionIcon($('libraryNext'),'next','下一页');
  $('libraryGroup').onchange=$('libraryQuery').oninput=()=>{S.libraryPage=0;renderConditionLibrary();};
  $('libraryPrev').onclick=()=>{S.libraryPage--;renderConditionLibrary();};$('libraryNext').onclick=()=>{S.libraryPage++;renderConditionLibrary();};
  $('libraryTable').onclick=e=>{const id=e.target.closest('[data-use-weight]')?.dataset.useWeight;if(!id)return;
    if(S.active||S.starting){toast('请先结束当前运行。',true);return;}
    const w=S.catalog.weights.find(w=>w.id===id);if(!w)return;showTab('studio');syncSelection('collection',w.collection);syncSelection('model',w.model_id);syncSelection('weight',w.id);toast('已选择对应模型、权重和数据。');};
  S.preferExistingImport=false;
  const weightLabel=$('weightSelect').parentElement;
  weightLabel.firstChild.textContent='工况 / 已训练权重';
  document.querySelector('.metric-grid .metric-card:nth-child(1)>span').textContent='均方根误差 (RMSE)';
  document.querySelector('.metric-grid .metric-card:nth-child(2)>span').textContent='平均绝对误差 (MAE)';
}
function renderRawColumnChoices(){
  const cols=S.raw?.data?.columns||[];
  $('rawColumnChecks').innerHTML=cols.map(c=>'<label><input type="checkbox" value="'+esc(c)+'" '+(!S.raw.hidden.has(c)?'checked':'')+'><span>'+esc(c)+'</span></label>').join('');
}
function updateImportLayout({auto,existing,models}){
  if(!$('newModelDetails'))return;
  const details=$('newModelDetails');details.hidden=auto||existing;
  if(!auto&&!existing)details.open=true;
  $('newImportDefinition').setAttribute('aria-pressed',String(!existing));
  $('reuseImportDefinition').setAttribute('aria-pressed',String(existing));
  $('newImportDefinition').disabled=S.browserEdition||models.length>0&&auto;
  $('reuseImportDefinition').disabled=auto||!S.catalog.models.length;
  $('reuseImportDefinition').hidden=!!S.browserEdition;
  if(!details.hidden&&models.length&&S.schemaFile!==models[0].file){details.open=true;S.schemaFile=models[0].file;}
  const extensions=importQueues.data.map(x=>x.file.name.split('.').pop().toLowerCase());
  const sheet=!extensions.length||extensions.some(x=>['xlsx','xls','xlsm'].includes(x));
  const matrix=!extensions.length||extensions.some(x=>['npy','npz','mat'].includes(x));
  $('importSheet').parentElement.hidden=!sheet;$('importSheet').closest('.two').hidden=!sheet;
  $('arrayKey').closest('.two').hidden=!matrix;
  $('modelImportHelp').textContent=auto?'结构、特征和预测目标从模型文件读取。':existing?'使用已登记模型定义，无需重复填写特征和输出。':'首次接入新结构时，按训练配置填写模型定义。';
}
function setImportDefinitionMode(reuse){
  const select=$('importExistingModel');if(!select)return;
  const fields=['importModelName','importFeatures','importAdapter','importArchitecture','customArchitecture','importOutputName','importOutputFactor','importOutputUnit','importWarmup'];
  if(reuse){
    if(!select.value)S.newModelDraft=Object.fromEntries(fields.map(id=>[id,$(id).value]));
    select.value=selectedModel()?.id||S.catalog.models[0]?.id||'';select.dispatchEvent(new Event('change'));
  }else{
    select.value='';select.dispatchEvent(new Event('change'));
    if(S.newModelDraft){for(const id of fields)$(id).value=S.newModelDraft[id];refreshImportFields();}
    $('newModelDetails').open=true;
  }
}
function rememberImportDefinitionChange(id){
  const fields=['importModelName','importFeatures','importAdapter','importArchitecture','customArchitecture','importOutputName','importOutputFactor','importOutputUnit','importWarmup'];
  const previous=S.importDefinitionId||'';
  if(id&&!previous)S.newModelDraft=Object.fromEntries(fields.map(key=>[key,$(key).value]));
  if(!id&&previous&&S.newModelDraft)for(const key of fields)$(key).value=S.newModelDraft[key];
  S.importDefinitionId=id;
}
function renderConditionLibrary(){
  if(!$('libraryGroup'))return;
  const select=$('libraryGroup'),group=select.value;
  options(select,[...new Set(S.catalog.weights.map(w=>w.collection))].map(id=>({id,name:id})),group,'全部实验分组');
  const q=$('libraryQuery').value.toLowerCase().replace(/℃|°c/g,'').trim().split(/\s+/).filter(Boolean);
  const models=new Map(S.catalog.models.map(m=>[m.id,m]));
  const rows=S.catalog.weights.filter(w=>(!select.value||w.collection===select.value)&&q.every(term=>[w.collection,models.get(w.model_id)?.name,w.temperature,w.condition].join(' ').toLowerCase().includes(term)));
  const size=16,pages=Math.max(1,Math.ceil(rows.length/size));S.libraryPage=Math.max(0,Math.min(S.libraryPage||0,pages-1));
  $('libraryPage').textContent=rows.length+' 项 · '+(S.libraryPage+1)+' / '+pages;
  $('libraryPrev').disabled=!S.libraryPage;$('libraryNext').disabled=S.libraryPage+1>=pages;
  $('libraryTable').innerHTML='<thead><tr><th>实验分组</th><th>模型</th><th>温度 / 工况</th><th>操作</th></tr></thead><tbody>'+rows.slice(S.libraryPage*size,(S.libraryPage+1)*size).map(w=>'<tr><td>'+esc(w.collection)+'</td><td>'+esc(models.get(w.model_id)?.name||w.model_id)+'</td><td>'+esc([w.temperature!==''?w.temperature+'℃':'',w.condition||w.name].filter(Boolean).join(' · '))+'</td><td><button class="secondary" data-use-weight="'+esc(w.id)+'">用于预测</button></td></tr>').join('')+'</tbody>';
  $('libraryTable').querySelectorAll('[data-use-weight]').forEach(b=>setActionIcon(b,'check','用于预测','用于预测'));
}
