const fs=require('fs'),path=require('path'),os=require('os');
const pw=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'));
(async()=>{
 const browser=await pw.chromium.launch({headless:true,executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
 try{
  const page=await browser.newPage({viewport:{width:1366,height:768}}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(process.env.FLUX_LOCAL_URL||'http://127.0.0.1:8892/');
  await page.waitForFunction(()=>typeof S!=='undefined'&&S.catalog?.weights?.length);
  await page.locator('#inputKind').selectOption('normalized');
  await page.locator('#openAdvanced').click();
  await page.locator('#targetColumn').selectOption('');
  await page.locator('#warmup').fill('31');
  if(!(await page.locator('#scoreNote').textContent()).includes('仅预测'))throw Error('Prediction-only score note missing');
  await page.locator('#maxPoints').fill('35');
  await page.locator('#closeAdvanced').click();
  await page.locator('#speedRange').fill('6');await page.locator('#speedRange').dispatchEvent('input');
  await page.locator('#startBtn').click();
  await page.waitForFunction(()=>S.summary?.processed===35,null,{timeout:60000});
  const first=await page.evaluate(()=>({summary:S.summary,count:S.points.length,valid:S.points.every(p=>p.truth==null&&p.error==null&&p.is_scored===false),note:document.querySelector('#lcdState').textContent}));
  if(first.count!==35||first.summary.scored!==0||first.summary.RMSE!==null||first.summary.MAE!==null||!first.valid)throw Error('Invalid unlabelled UI result');
  await page.locator('#openAdvanced').click();
  await page.locator('#targetColumn').selectOption('SOC');await page.locator('#warmup').fill('0');
  if(!(await page.locator('#scoreNote').textContent()).includes('第一条'))throw Error('Scoring note did not update');
  await page.locator('#closeAdvanced').click();await page.locator('#startBtn').click();
  await page.waitForFunction(()=>S.summary?.processed===35&&S.summary?.scored===35,null,{timeout:60000});
  const second=await page.evaluate(()=>({processed:S.summary.processed,scored:S.summary.scored,RMSE:S.summary.RMSE,MAE:S.summary.MAE}));
  if(errors.length)throw Error(errors.join(';'));
  fs.writeFileSync(path.join(__dirname,'../reports/MISSING_VALUE_UI_VALIDATION.json'),JSON.stringify({status:'PASS',unlabelled:{processed:first.count,scored:first.summary.scored,RMSE:first.summary.RMSE,MAE:first.summary.MAE,all_points_unscored:first.valid},labelled:second,page_errors:errors},null,2));
  console.log(JSON.stringify({status:'PASS',unlabelled_points:first.count,labelled_scored:second.scored,errors}));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
