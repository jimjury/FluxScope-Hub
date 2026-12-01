const fs=require('fs'),path=require('path'),os=require('os');
const pw=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await pw.chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 const page=await browser.newPage({viewport:{width:1366,height:768}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('http://127.0.0.1:8879');await page.waitForFunction(()=>document.querySelector('#weightSelect')?.options.length>0);
 const matches=await page.evaluate(()=>{
   const cases=[];const change=id=>document.getElementById(id).dispatchEvent(new Event('change'));
   for(const ds of ['first','lg']){
    document.getElementById('datasetGroup').value=ds;change('datasetGroup');
    const dataOptions=[...document.getElementById('dataSelect').options].filter(x=>!x.value.includes('HWFTb'));
    for(const data of dataOptions){
     document.getElementById('dataSelect').value=data.value;change('dataSelect');
     // Model choice can occur after data selection.
     document.getElementById('modelSelect').value='GRU_Voltage_V_Current_A_T';change('modelSelect');
     const w=selectedWeight(),d=selectedData();
     if(w.dataset!==d.dataset||w.temperature!==d.temperature||w.condition!==d.condition)throw Error('Mismatch '+d.id+' '+w.name);
     cases.push({data:d.id,weight:w.id,collection:w.collection});
    }
   }
   return cases;
 });
 await page.locator('#openAdvanced').click();
 await page.locator('#scanEnvs').click();
 await page.locator('#probeBtn').click();await page.waitForFunction(()=>document.querySelector('#probeResult').textContent.includes('Python '));
 await page.locator('#previewBtn').click();await page.waitForSelector('#statsDialog[open]');
 await page.locator('#closeStats').click();await page.locator('#closeAdvanced').click();
 await page.locator('#goImport').click();await page.waitForSelector('#assetsPage:not(.hidden)');
 await page.locator('[data-tab=guide]').click();await page.waitForSelector('#guidePage:not(.hidden)');
 await page.locator('[data-tab=studio]').click();await page.locator('#openResults').click();await page.locator('#closeResults').click();
 const bounds=await page.evaluate(()=>({viewport:innerHeight,page:document.documentElement.scrollHeight,config:document.querySelector('.config-panel').scrollHeight,configVisible:document.querySelector('.config-panel').clientHeight}));
 if(bounds.page>bounds.viewport+1||bounds.config>bounds.configVisible+2)throw Error('Scrolling required '+JSON.stringify(bounds));
 await page.waitForTimeout(400);
 await page.screenshot({path:path.join(__dirname,'../reports/07_compact_1366.png')});
 fs.writeFileSync(path.join(__dirname,'../reports/MATCHING_VALIDATION.json'),JSON.stringify({status:'PASS',matched:matches.length,cases:matches,errors,bounds,buttons:['environment scan','dependency probe','data preview','nested dialog close','import navigation','guide','results dialog']},null,2));
 console.log(JSON.stringify({status:'PASS',matched:matches.length,errors,bounds}));await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
