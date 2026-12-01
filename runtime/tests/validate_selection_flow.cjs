const fs=require('fs'),path=require('path'),os=require('os');
const pw=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await pw.chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 const page=await browser.newPage({viewport:{width:1366,height:768}});const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:8879');await page.waitForFunction(()=>document.querySelector('#weightSelect')?.options.length>1);
 const report=await page.evaluate(()=>{
   const change=id=>$(id).dispatchEvent(new Event('change'));
   const assert=(v,m)=>{if(!v)throw Error(m);};
   const groups=[...$('collectionSelect').options].map(o=>o.value);
   const cases=[];
   function aligned(){
     const m=selectedModel(),w=selectedWeight(),d=selectedData();
     assert(w&&m&&d,'Selection missing');
     assert(w.model_id===m.id&&w.collection===$('collectionSelect').value,'Wrong model/group');
     assert(w.dataset===d.dataset&&w.temperature===d.temperature&&w.condition===d.condition,'Data mismatch '+w.name+' '+d.id);
     assert($('weightNote').hidden,'Unnecessary warning');
   }
   for(const g of groups){
     $('collectionSelect').value=g;change('collectionSelect');
     const models=[...$('modelSelect').options].map(o=>o.value);
     assert(g==='六编码器'?models.length===6:models.length===1,'Wrong model choices '+g);
     if(g!=='六编码器')assert(selectedModel().architecture==='GRU','Expected GRU');
     for(const model of models){
       $('modelSelect').value=model;change('modelSelect');aligned();
       const weights=[...$('weightSelect').options].filter(o=>o.value).map(o=>o.value);
       // Every weight must synchronize its data before another group is chosen.
       for(const weight of weights){$('weightSelect').value=weight;change('weightSelect');aligned();}
       cases.push({group:g,model: selectedModel().architecture,weights:weights.length});
     }
   }
   for(const g of groups){
     $('collectionSelect').value=g;change('collectionSelect');aligned();
     assert(!document.body.textContent.includes('权重与输入工况不同'),'Old warning');
   }
   $('collectionSelect').value='六编码器';change('collectionSelect');
   $('modelSelect').value=S.catalog.models.find(m=>m.architecture==='Transformer').id;change('modelSelect');aligned();
   $('collectionSelect').value='LG · GRU128';change('collectionSelect');aligned();
   assert(selectedModel().architecture==='GRU'&&$('modelSelect').options.length===1,'Transformer leaked into GRU group');
   const section=parseFloat(getComputedStyle(document.querySelector('.section-label')).fontSize);
   const field=parseFloat(getComputedStyle($('modelSelect').parentElement).fontSize);
   const feature=parseFloat(getComputedStyle(document.querySelector('.feature-chart header')).fontSize);
   assert(section>field&&field===feature,'Typography hierarchy mismatch');
   return {cases,sectionFont:section,fieldFont:field,featureFont:feature};
 });
 // Exercise all principal buttons without changing model parameters.
 await page.locator('#openAdvanced').click();
 await page.locator('#scanEnvs').click();
 await page.locator('#probeBtn').click();await page.waitForFunction(()=>$('probeResult').textContent.includes('Python '));
 await page.locator('#previewBtn').click();await page.locator('#closeStats').click();
 await page.locator('#maxPoints').fill('64');await page.locator('#closeAdvanced').click();
 await page.locator('#speedRange').fill('6');await page.locator('#speedRange').dispatchEvent('input');
 await page.locator('#startBtn').click();await page.waitForFunction(()=>$('transportTitle').textContent==='推理完成');
 // Download actions must yield actual files, not dead controls.
 await page.locator('#openResults').click();
 for(const button of ['downloadCsv','downloadSummary','downloadReport']){
   const response=page.waitForResponse(r=>r.url().includes('/api/download?'));
   await page.locator('#'+button).click();const r=await response;
   if(r.status()!==200)throw Error('Download failed '+button);
 }
 await page.locator('#closeResults').click();
 const shot=page.waitForEvent('download');await page.locator('#saveChart').click();await shot;
 await page.locator('#detailsToggle').click();await page.locator('#closeStats').click();
 await page.locator('#themeToggle').click();await page.locator('#themeToggle').click();
 await page.waitForTimeout(300);await page.screenshot({path:path.join(__dirname,'../reports/10_hierarchy_1366.png')});
 await page.locator('[data-tab=assets]').click();await page.locator('[data-tab=guide]').click();
 await page.locator('[data-tab=history]').click();await page.locator('#refreshHistory').click();
 fs.writeFileSync(path.join(__dirname,'../reports/SELECTION_FLOW_VALIDATION.json'),JSON.stringify({status:'PASS',errors,...report,downloads:['CSV','JSON','HTML','PNG'],settings:true,navigation:true},null,2));
 console.log(JSON.stringify({status:'PASS',errors,modelGroupCases:report.cases.length,weightSelections:report.cases.reduce((n,c)=>n+c.weights,0),typography:[report.sectionFont,report.fieldFont,report.featureFont]}));
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
