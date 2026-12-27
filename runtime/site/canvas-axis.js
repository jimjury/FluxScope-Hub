/* View-only axis settings. Original point objects, scoring, model input and data exports are never changed. */
(()=>{'use strict';
 const records=new Map(),states=new Map(),resets=new Map();let initialized=false,dialog,activeCanvas=null,activeKey=null;
 const $=id=>document.getElementById(id),defaults=()=>({mode:'linear',constant:1,format:'auto',range:null,revision:0});
 const modeNames={linear:'线性',log10:'对数（10）',symlog:'对称对数'};
 function maps(mode,constant=1){if(mode==='log10')return {forward:Math.log10,inverse:x=>10**x};if(mode==='symlog')return {forward:x=>Math.sign(x)*Math.log1p(Math.abs(x)/constant),inverse:x=>Math.sign(x)*Math.expm1(Math.abs(x))*constant};return {forward:x=>x,inverse:x=>x};}
 function contextKey(canvas){
  const task=window.FLUX_TASK_PROFILE?.id||'soc',run=typeof S==='undefined'?'':S.run||'unstarted';
  if(canvas.id==='mainChart'){const target=typeof focusSpec==='function'?focusSpec():{};const display=typeof presentation==='function'?presentation(target):{};return JSON.stringify([task,run,canvas.id,target.id,display.factor,display.unit]);}
  const detail=typeof S==='undefined'?null:S.signalDetail;return JSON.stringify([task,run,canvas.id,detail?.feature?.raw,detail?.feature?.i,detail?.title]);
 }
 function stateFor(key){if(!states.has(key)){states.set(key,defaults());if(states.size>96)states.delete(states.keys().next().value);}return states.get(key);}
 function bounds(record){let low=Infinity,high=-Infinity,count=0,nonpositive=0;for(const p of record.points)for(const series of record.series){const v=series.value(p);if(Number.isFinite(v)){low=Math.min(low,v);high=Math.max(high,v);count++;if(v<=0)nonpositive++;}}return {low,high,count,nonpositive};}
 function formatted(value,format){if(!Number.isFinite(value))return '—';if(value===0)return '0';if(format==='scientific')return value.toExponential(2).replace('e+','e');const a=Math.abs(value);if(a>=1e6||a<1e-4)return value.toExponential(2).replace('e+','e');return Number(value.toPrecision(5)).toString();}
 function fraction(value,low,high){return Number.isFinite(high-low)?(value-low)/(high-low):(value/2-low/2)/(high/2-low/2);}
 function tickScale(low,high,divisions,state,effective){
  if(effective==='linear'&&state.format==='auto')return scaleLabels(low,high,divisions);
  const map=maps(effective,state.constant),a=map.forward(low),b=map.forward(high);let values=[];
  if(effective==='log10'&&b-a>=1){const step=Math.max(1,Math.ceil((Math.floor(b)-Math.ceil(a)+1)/(divisions+1)));for(let e=Math.ceil(a);e<=Math.floor(b);e+=step)values.push(10**e);}
  if(values.length<2)values=Array.from({length:divisions+1},(_,i)=>map.inverse(a*(1-i/divisions)+b*(i/divisions)));
  if(effective==='symlog'&&low<0&&high>0&&!values.some(v=>Math.abs(v)<1e-12))values.push(0);
  const seen=new Set();return {base:0,ticks:values.filter(v=>Number.isFinite(v)&&v>=low-Math.abs(low)*1e-12&&v<=high+Math.abs(high)*1e-12).sort((x,y)=>y-x).flatMap(value=>{const label=formatted(value,state.format);if(seen.has(label))return [];seen.add(label);return [{value,label}];})};
 }
 function status(record,state,message=''){
  const id=record.canvas.id==='mainChart'?'mainAxisStatus':'detailAxisStatus';let node=$(id);if(!node){node=document.createElement('button');node.id=id;node.type='button';node.className='axis-view-status';node.onclick=()=>open(record.canvas.id);if(record.canvas.id==='mainChart')document.querySelector('.chart-footer')?.append(node);else $('signalDetailInfo')?.after(node);}
  const visible=!!message||state.mode!=='linear'||!!state.range||state.format!=='auto';node.hidden=!visible;const label=message||'Y 轴：'+modeNames[state.mode]+(state.range?' · 自定义范围':' · 自动范围');if(node.textContent!==label)node.textContent=label;node.classList.toggle('axis-view-warning',!!message);
 }
 function prepare(canvas,points,series,axis,config){
  if(!initialized||!['mainChart','signalDetailCanvas'].includes(canvas.id))return null;
  const key=contextKey(canvas),record={canvas,points,series,axis,config,key};records.set(canvas.id,record);const state=stateFor(key),b=bounds(record);
  if(!b.count){status(record,state,state.mode!=='linear'||state.range?'当前没有可见数值':'');return null;}
  let effective=state.mode,warning='';if(effective==='log10'&&b.nonpositive){effective='linear';warning='包含零或负值，暂以线性显示；可改用对称对数';}
  let range=state.range?state.range.slice():null;if(range&&effective==='log10'&&range[0]<=0){effective='linear';warning='范围包含非正数，暂以线性显示';}
  if(effective==='log10'&&!range&&b.low===b.high){const a=b.low;range=[a>Number.MIN_VALUE?a/1.1:a,a<Number.MAX_VALUE/1.1?a*1.1:a];if(!(range[0]<range[1])){effective='linear';range=null;warning='数值范围不足以使用对数刻度，暂以线性显示';}}
  status(record,state,warning);if(effective==='linear'&&!range&&state.format==='auto')return null;
  const map=maps(effective,state.constant);
  return {key:JSON.stringify([key,state.revision,effective]),mode:effective,requestedMode:state.mode,range,caption:effective==='linear'?'':modeNames[effective],
   fraction:(value,low,high)=>fraction(map.forward(value),map.forward(low),map.forward(high)),ticks:(low,high,n)=>tickScale(low,high,n,state,effective)};
 }
 const axisIcon='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 3v17h17M4 7h3M4 13h3M10 20v-3M16 20v-3M9 13l4-5 4 3 4-6"/></svg>';
 function button(id){const b=document.createElement('button');b.type='button';b.id=id;b.className='plot-icon axis-settings-trigger';b.title='坐标轴设置：刻度、X / Y 缩放与范围';b.setAttribute('aria-label','坐标轴设置');b.innerHTML=axisIcon;return b;}
 function getView(id){return id==='mainChart'?S.overviewZoom:S.signalDetail;}
 function basePoints(id){return id==='mainChart'?S.points:S.signalDetail?.base||[];}
 function prefix(id){return id==='mainChart'?'chartZoom':'detailZoom';}
 function reportError(message){const n=$('axisSettingsError');n.textContent=message||'';n.hidden=!message;}
 function ensureRecord(){const record=records.get(activeCanvas);if(!record||record.key!==activeKey)throw Error('图表已切换，请关闭后重新打开坐标轴设置。');return record;}
 function number(id,label){const text=$(id).value.trim();if(!text)throw Error('请填写'+label+'。');const value=Number(text);if(!Number.isFinite(value))throw Error(label+'必须为有限数值。');return value;}
 function readDraft(record){
  const previous=stateFor(record.key),next={...previous,mode:$('axisYScale').value,format:$('axisTickFormat').value,constant:number('axisSymlogConstant','对称对数常数')};
  if(!(next.constant>0))throw Error('对称对数常数必须大于零。');
  const b=bounds(record);if(!b.count)throw Error('当前没有可见数值，请先加载数据并显示曲线。');
  if(next.mode==='log10'&&b.nonpositive)throw Error('普通对数仅适用于全部大于零的数值。当前可见曲线含零或负值，请选择对称对数；没有删除任何数据点。');
  next.range=$('axisYRange').value==='auto'?null:[number('axisYMin','Y 轴最小值'),number('axisYMax','Y 轴最大值')];
  if(next.range&&!(next.range[0]<next.range[1]))throw Error('Y 轴最小值必须小于最大值。');if(next.range&&next.mode==='log10'&&next.range[0]<=0)throw Error('对数 Y 轴的范围必须全部大于零。');
  let xRange=null;if($('axisXRange').value==='manual'){
   const low=number('axisXMin','X 轴最小值'),high=number('axisXMax','X 轴最大值');if(!(low<high))throw Error('X 轴最小值必须小于最大值。');
   const base=basePoints(record.canvas.id),selected=base.filter(p=>{const x=record.axis.value(p);return x>=low&&x<=high;});if(selected.length<2)throw Error('X 轴范围内至少需要两个已存在的样本；没有对缺失样本补值。');xRange=[selected[0].row,selected[selected.length-1].row];
  }
  return {next,xRange};
 }
 function commitX(record,range){const view=getView(record.canvas.id);if(!view)return;const current=view.range;if(JSON.stringify(current)!==JSON.stringify(range)){view.back.push(current?current.slice():null);if(view.back.length>25)view.back.shift();view.range=range?range.slice():null;}view.selecting=false;if(record.canvas.id==='mainChart')cleanCursor();else{view.cursor=null;view.pinned=false;}}
 function apply(close=true){try{const record=ensureRecord(),{next,xRange}=readDraft(record);next.revision++;states.set(record.key,next);commitX(record,xRange);record.canvas._base=null;reportError('');scheduleDraw();if(close)dialog.close();return true;}catch(e){reportError(e.message);return false;}}
 function fill(record){
  const state=stateFor(record.key),view=getView(record.canvas.id),chart=record.canvas._chart,b=bounds(record);
  $('axisSettingsTitle').textContent=(record.canvas.id==='mainChart'?'预测轨迹':S.signalDetail?.title||'输入信号')+' · 坐标轴';
  $('axisYScale').value=state.mode;$('axisSymlogConstant').value=state.constant;$('axisTickFormat').value=state.format;$('axisYRange').value=state.range?'manual':'auto';
  $('axisYMin').value=Number.isFinite(state.range?.[0]??chart?.low??b.low)?String(state.range?.[0]??chart?.low??b.low):'';$('axisYMax').value=Number.isFinite(state.range?.[1]??chart?.high??b.high)?String(state.range?.[1]??chart?.high??b.high):'';
  $('axisXRange').value=view?.range?'manual':'auto';const points=chart?.points||record.points;$('axisXMin').value=points.length?record.axis.value(points[0]):'';$('axisXMax').value=points.length?record.axis.value(points[points.length-1]):'';
  $('axisXUnit').textContent=record.axis.id==='sample'?'X 轴范围使用图中原采样序号。':'X 轴范围使用图中原单位：'+record.axis.name;
  $('axisValueScope').textContent=b.count?'当前可见数值：'+formatted(b.low,'auto')+' 至 '+formatted(b.high,'auto')+(b.nonpositive?'；包含零或负值。':'；全部大于零。'):'尚无可见曲线。';
  updateFields();for(const [id,suffix] of [['axisXZoomIn','In'],['axisXBack','Back'],['axisXReset','Reset']])$(id).disabled=!!$(prefix(record.canvas.id)+suffix)?.disabled;
 }
 function updateFields(){const yManual=$('axisYRange').value==='manual',xManual=$('axisXRange').value==='manual';$('axisYLimits').hidden=!yManual;$('axisXLimits').hidden=!xManual;$('axisSymlogField').hidden=$('axisYScale').value!=='symlog';}
 function open(id){if(typeof draw==='function')draw();const record=records.get(id);if(!record)return;activeCanvas=id;activeKey=record.key;reportError('');fill(record);dialog.showModal();}
 function zoomY(factor){if(!apply(false))return;try{const record=ensureRecord(),state=stateFor(record.key),b=bounds(record),chart=record.canvas._chart,map=maps(state.mode,state.constant),range=state.range||[chart?.low??b.low,chart?.high??b.high];let a=map.forward(range[0]),z=map.forward(range[1]);if(a===z){a-=.5;z+=.5;}const mid=a/2+z/2,half=(z/2-a/2)/factor,low=map.inverse(mid-half),high=map.inverse(mid+half);if(!Number.isFinite(low)||!Number.isFinite(high)||!(low<high)||(state.mode==='log10'&&low<=0))throw Error('已达到当前刻度可表示的缩放范围。');state.range=[low,high];state.revision++;record.canvas._base=null;draw();fill(records.get(activeCanvas));reportError('');}catch(e){reportError(e.message);}}
 function resetRange(axis){const record=ensureRecord();if(axis==='y'){const s=stateFor(record.key);s.range=null;s.revision++;record.canvas._base=null;}else{resets.get(prefix(record.canvas.id)+'Reset')?.call($(prefix(record.canvas.id)+'Reset'));}draw();fill(records.get(activeCanvas));reportError('');}
 function init(){
  if(initialized)return;initialized=true;
  const mainButton=button('mainAxisSettings');$('plotMore').before(mainButton);mainButton.onclick=()=>open('mainChart');
  // Keep a compact primary row; the original floating readout remains in the secondary plot tools.
  $('plotExtras').prepend($('floatChartTip'));
  const detailButton=button('detailAxisSettings');$('signalDialog').querySelector('.detail-actions').prepend(detailButton);detailButton.onclick=()=>open('signalDetailCanvas');
  dialog=document.createElement('dialog');dialog.id='axisSettingsDialog';dialog.setAttribute('aria-labelledby','axisSettingsTitle');dialog.innerHTML=`
   <form id="axisSettingsForm"><div class="axis-settings-head"><h2 id="axisSettingsTitle">坐标轴</h2><button type="button" class="dialog-close" id="closeAxisSettings" aria-label="关闭坐标轴设置">×</button></div>
   <p class="axis-settings-note">仅改变当前图表的显示。悬停读数、评分及数据导出使用原值。</p>
   <section class="axis-settings-section"><h3>Y 轴</h3><div class="axis-fields"><label>刻度类型<select id="axisYScale"><option value="linear">线性</option><option value="log10">对数（以 10 为底）</option><option value="symlog">对称对数（支持零和负值）</option></select></label><label>刻度数字<select id="axisTickFormat"><option value="auto">自动</option><option value="scientific">科学计数法</option></select></label></div>
   <label id="axisSymlogField" hidden>近零线性区常数<input type="number" id="axisSymlogConstant" min="0" step="any" value="1"><small>须大于零；常数越大，近零区域越接近线性。</small></label>
   <p id="axisValueScope" class="axis-settings-note"></p><label>显示范围<select id="axisYRange"><option value="auto">自动适应可见曲线</option><option value="manual">自定义范围</option></select></label>
   <div class="axis-fields" id="axisYLimits" hidden><label>最小值<input id="axisYMin" type="number" step="any"></label><label>最大值<input id="axisYMax" type="number" step="any"></label></div>
   <div class="axis-setting-actions"><button type="button" class="secondary" id="axisYZoomIn">放大 Y 轴</button><button type="button" class="secondary" id="axisYZoomOut">缩小 Y 轴</button><button type="button" class="secondary" id="axisYReset">Y 轴自动范围</button></div></section>
   <section class="axis-settings-section"><h3>X 轴</h3><p id="axisXUnit" class="axis-settings-note"></p><label>显示范围<select id="axisXRange"><option value="auto">跟随显示范围</option><option value="manual">自定义范围</option></select></label><div class="axis-fields" id="axisXLimits" hidden><label>最小值<input id="axisXMin" type="number" step="any"></label><label>最大值<input id="axisXMax" type="number" step="any"></label></div><div class="axis-setting-actions"><button type="button" class="secondary" id="axisXZoomIn">放大 X 轴</button><button type="button" class="secondary" id="axisXBack">X 轴上一级</button><button type="button" class="secondary" id="axisXReset">恢复 X 轴</button></div></section>
   <p id="axisSettingsError" role="alert" hidden></p><div class="axis-setting-actions axis-settings-footer"><button type="button" class="secondary" id="axisResetDefault">恢复默认</button><button type="submit" class="primary" id="axisApply">应用设置</button></div></form>`;
  document.body.append(dialog);$('closeAxisSettings').onclick=()=>dialog.close();$('axisSettingsForm').onsubmit=e=>{e.preventDefault();apply();};for(const id of ['axisYScale','axisYRange','axisXRange'])$(id).onchange=updateFields;
  $('axisYZoomIn').onclick=()=>zoomY(2);$('axisYZoomOut').onclick=()=>zoomY(.5);$('axisYReset').onclick=()=>resetRange('y');$('axisXReset').onclick=()=>resetRange('x');
  for(const suffix of ['In','Back'])$('axisX'+(suffix==='In'?'ZoomIn':'Back')).onclick=()=>{if(!apply(false))return;const record=ensureRecord(),b=$(prefix(record.canvas.id)+suffix);if(!b.disabled)b.click();draw();fill(records.get(activeCanvas));};
  $('axisResetDefault').onclick=()=>{const record=ensureRecord();states.set(record.key,defaults());record.canvas._base=null;resets.get(prefix(record.canvas.id)+'Reset')?.call($(prefix(record.canvas.id)+'Reset'));draw();fill(records.get(activeCanvas));reportError('');};
  for(const [id,canvasID] of [['chartZoomReset','mainChart'],['detailZoomReset','signalDetailCanvas']]){const b=$(id),handler=b.onclick;resets.set(id,handler);b.onclick=function(e){handler?.call(this,e);const record=records.get(canvasID);if(record){const state=stateFor(record.key);state.range=null;state.revision++;record.canvas._base=null;}scheduleDraw();};b.title='恢复全图：X / Y 轴自动范围，保留刻度类型';new MutationObserver(()=>{const record=records.get(canvasID);if(b.disabled&&record&&stateFor(record.key).range)b.disabled=false;}).observe(b,{attributes:true,attributeFilter:['disabled']});}
  scheduleDraw();
 }
 window.FluxAxisView={prepare,init,maps};
})();
