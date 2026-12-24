'use strict';
const actionSymbols={'delete': '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 10v7m4-7v7"/>', 'chart': '<path d="M4 4v16h16M7 14l4-5 4 3 5-7"/>', 'report': '<path d="M14 3H5v18h14V8l-5-5Zm0 0v5h5M12 10v7m-3-3 3 3 3-3"/>', 'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v.1"/>', 'copy': '<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>', 'refresh': '<path d="M20 9a8.5 8.5 0 1 0 .8 5M20 3v6h-6"/>', 'remove': '<circle cx="12" cy="12" r="9"/><path d="M8 12h8"/>', 'up': '<path d="m6 12 6-6 6 6M12 6v14"/>'};
function symbolButton(id,label,kind){
 const button=document.createElement('button');button.type='button';button.className='symbol-button';
 if(id)button.id=id;if(kind==='refresh')button.classList.add('symbol-refresh');button.setAttribute('aria-label',label);button.title=label;
 button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'+actionSymbols[kind]+'</svg>';return button;
}

// Shared modal close control; callers keep their existing close/cancel action.
function dialogCloseButton(id,label='关闭'){
 const button=document.createElement('button');button.type='button';button.className='dialog-close';
 if(id)button.id=id;button.setAttribute('aria-label',label);button.title=label;
 button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg>';return button;
}

function signalPageCapacity(){
  const available=innerWidth/(parseFloat(getComputedStyle(document.documentElement).zoom)||1);
  if(available<600)return 1;
  if(available<=950)return Math.min(2,SIGNAL_PAGE_SIZE);
  const width=$('featureCharts')?.clientWidth||600;
  return Math.max(1,Math.min(SIGNAL_PAGE_SIZE,Math.floor(width/140)));
}
function initWorkspaceLayout(){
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
  $('rawTools').append(choose);choose.onclick=()=>{renderRawColumnChoices();columns.showModal();};$('closeRawColumns').onclick=()=>columns.close();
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
}
