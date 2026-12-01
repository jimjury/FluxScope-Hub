/* Real browser interaction check; requires developer Playwright, not app runtime. */
const fs = require('fs');
const path = require('path');
const os = require('os');
let pw;
try { pw=require('playwright'); }
catch { pw=require(path.join(os.homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')); }
const root=path.resolve(__dirname,'..');
const out=path.join(root,'reports');fs.mkdirSync(out,{recursive:true});
(async()=>{
  const browser=await pw.chromium.launch({headless:true,executablePath:process.env.FLUX_BROWSER||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
  const page=await browser.newPage({viewport:{width:1440,height:1050},deviceScaleFactor:1});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const failed=[];page.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=400)failed.push({url:r.url(),status:r.status()});});
  await page.goto('http://127.0.0.1:8879');
  await page.waitForFunction(()=>document.querySelector('#weightSelect')?.options.length>0);
  await page.screenshot({path:path.join(out,'01_light_ready.png'),fullPage:true});
  await page.locator('#openAdvanced').click();
  await page.locator('#mappingDetails').evaluate(e=>e.open=true);
  await page.locator('#maxPoints').fill('128');
  await page.locator('#closeAdvanced').click();
  await page.locator('#speedRange').fill('5');
  await page.locator('#speedRange').dispatchEvent('input');
  await page.locator('#startBtn').click();
  await page.waitForFunction(()=>Number(document.querySelector('#pointCounter').textContent.replaceAll(',',''))>=12,{timeout:30000});
  await page.locator('#pauseBtn').click();
  await page.waitForTimeout(300);
  const pausedAt=Number((await page.locator('#pointCounter').textContent()).replaceAll(',',''));
  await page.waitForTimeout(650);
  const pausedAfter=Number((await page.locator('#pointCounter').textContent()).replaceAll(',',''));
  if(pausedAfter>pausedAt+1)throw Error('Pause did not stop input progression');
  await page.locator('#themeToggle').click();
  await page.waitForTimeout(250);
  await page.screenshot({path:path.join(out,'02_dark_paused.png'),fullPage:true});
  await page.locator('#speedRange').fill('6');await page.locator('#speedRange').dispatchEvent('input');
  await page.locator('#pauseBtn').click();
  await page.waitForFunction(()=>document.querySelector('#transportTitle').textContent==='推理完成',{timeout:30000});
  if((await page.locator('#pointCounter').textContent())!=='128')throw Error('Missing emitted points');
  const value=await page.locator('#lcdValue').textContent();
  if(!/^-?\d+(\.\d{1,2})?$/.test(value))throw Error('LCD precision or numeric rendering');
  if(Number(value)<0||Number(value)>100)throw Error('SOC display exceeds range');
  await page.locator('#themeToggle').click();
  await page.waitForTimeout(250);
  await page.locator('#chartWindow').selectOption('all');
  for(const viewport of [{width:1440,height:900},{width:1366,height:768},{width:1920,height:1080}]){
    await page.setViewportSize(viewport);await page.waitForTimeout(150);
    const bounds=await page.evaluate(()=>{
      const boxes=['mainChart','featureCharts','peakMemory','startBtn','openAdvanced'].map(id=>({id,...(()=>{const r=document.getElementById(id).getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right};})()}));
      return {height:innerHeight,width:innerWidth,scroll:document.documentElement.scrollHeight,boxes};
    });
    if(bounds.scroll>bounds.height+2||bounds.boxes.some(b=>b.top<0||b.bottom>bounds.height+1||b.right>bounds.width+1))throw Error('Overview overflow '+JSON.stringify(bounds));
  }
  await page.setViewportSize({width:1440,height:900});
  await page.screenshot({path:path.join(out,'03_light_completed.png'),fullPage:true});
  await page.locator('#openResults').click();
  await page.waitForSelector('#resultsDialog[open]');
  await page.locator('#closeResults').click();
  await page.locator('#detailsToggle').click();
  await page.waitForSelector('#statsDialog[open]');
  await page.locator('#closeStats').click();
  await page.locator('[data-tab=history]').click();
  await page.waitForSelector('.history-row');
  await page.locator('[data-load-run]').first().click();
  await page.waitForFunction(()=>document.querySelector('#transportTitle').textContent==='推理完成');
  await page.locator('[data-tab=assets]').click();
  await page.screenshot({path:path.join(out,'04_resources.png'),fullPage:true});
  await page.locator('[data-tab=guide]').click();
  await page.screenshot({path:path.join(out,'05_guide.png'),fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.locator('[data-tab=studio]').click();
  await page.screenshot({path:path.join(out,'06_mobile.png'),fullPage:true});
  const overflow=await page.evaluate(()=>({scroll:document.documentElement.scrollWidth,client:innerWidth}));
  if(overflow.scroll>overflow.client+2)throw Error('Horizontal overflow: '+JSON.stringify(overflow));
  const result={status:errors.length||failed.length?'FAIL':'PASS',page_errors:errors,failed_api_requests:failed,paused_at:pausedAt,paused_after:pausedAfter,final_points:128,lcd_value:value,mobile_width:overflow};
  fs.writeFileSync(path.join(out,'BROWSER_VALIDATION.json'),JSON.stringify(result,null,2));
  console.log(JSON.stringify(result));
  await browser.close();
  if(errors.length||failed.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
