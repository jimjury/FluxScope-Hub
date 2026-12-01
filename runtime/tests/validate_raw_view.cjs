const fs=require('fs'),path=require('path'),os=require('os'),assert=require('node:assert/strict');
const pw=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const b=await pw.chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 const page=await b.newPage({viewport:{width:1366,height:768}}),errors=[],calls=[];
 page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(r.url().includes('/api/'))calls.push(r.url());});
 try{
 await page.goto('http://127.0.0.1:8892/');
 await page.waitForFunction(()=>typeof RAW!=='undefined'&&RAW.data?.rows>0);
 assert.equal(await page.locator('#rawWorkspace').isVisible(),true);
 assert.equal(await page.locator('#mainChart').isVisible(),false);
 assert.equal(await page.locator('#modelSelect').isVisible(),false);
 assert.equal(calls.some(u=>u.includes('/api/start')),false);
 const names=await page.locator('#dataSelect option').allTextContents();assert.ok(names.every(n=>!/(原始|归一化)\s*$/.test(n)));
 const original=await page.evaluate(()=>({rows:RAW.data.rows,name:document.querySelector('#rawSequence').textContent,cols:[0,1,2,3].map(i=>document.querySelector('#rawColumn'+i).value)}));
 assert.deepEqual(original.cols,['Voltage_V','Current_A','T','SOC']);
 await page.locator('#rawCursor').fill('10');await page.locator('#rawCursor').dispatchEvent('input');
 assert.equal(await page.evaluate(()=>RAW.cursor),10);assert.ok(await page.locator('#rawCursorValue').textContent());
 await page.locator('#rawUnpin').click();assert.equal(await page.evaluate(()=>RAW.pinned),false);
 const c=await page.locator('#rawCanvas0').boundingBox();await page.mouse.move(c.x+c.width/2,c.y+c.height/2);
 await page.locator('#rawCanvas0').click({position:{x:c.width/2,y:c.height/2}});assert.equal(await page.evaluate(()=>RAW.pinned),true);
 await page.locator('#rawCanvas0').press('Escape');assert.equal(await page.evaluate(()=>RAW.pinned),false);
 await page.mouse.move(270,60);
 for(const size of [{width:1366,height:768},{width:1920,height:1080}]){
  await page.setViewportSize(size);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1));
  const bounds=await page.locator('#rawWorkspace').boundingBox();assert.ok(bounds.y+bounds.height<=size.height-60);
 }
 await page.setViewportSize({width:1366,height:768});await page.screenshot({path:path.join(__dirname,'../reports/RAW_VIEW_LIGHT.png')});
 await page.locator('#themeToggle').click();await page.screenshot({path:path.join(__dirname,'../reports/RAW_VIEW_DARK.png')});
 await page.locator('#themeToggle').click();
 await page.locator('#inputKind').selectOption('normalized');
 assert.equal(await page.locator('#rawWorkspace').isVisible(),false);assert.equal(await page.locator('#mainChart').isVisible(),true);
 assert.equal(await page.locator('#modelSelect').isVisible(),true);
 assert.ok((await page.locator('#dataSelect option').allTextContents()).every(n=>!n.includes('归一化')));
 await page.locator('#inputKind').selectOption('raw');await page.waitForFunction(()=>RAW.data?.rows>0);
 // Data viewing works even when no model or weight is registered.
 await page.evaluate(()=>{S.catalog.models=[];S.catalog.weights=[];syncSelection('data');});
 assert.equal(await page.locator('#startBtn').isEnabled(),true);
 await page.locator('#startBtn').click();await page.waitForFunction(()=>RAW.data?.rows>0&&!RAW.loading);
 assert.equal(calls.some(u=>u.includes('/api/start')),false);
 assert.deepEqual(errors,[]);
 fs.writeFileSync(path.join(__dirname,'../reports/RAW_VIEW_VALIDATION.json'),JSON.stringify({status:'PASS',source:original,raw_never_called_model:true,works_without_weights:true,viewport_fit:true,cursor:true,theme:true,page_errors:errors},null,2));
 console.log(JSON.stringify({status:'PASS',raw_rows:original.rows,no_model_calls:true,errors}));
 }finally{await b.close();}
})().catch(e=>{console.error(e);process.exit(1)});
