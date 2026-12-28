/* Wait for actual responsive relocation before measuring or capturing a viewport. */
async function settleLayout(page){
 await page.waitForFunction(()=>!window.FluxWorkbenchLayout||document.body.dataset.workbenchLayout&&document.body.classList.contains('mobile-layout')===((document.body.clientWidth||innerWidth)<=950));
 await page.evaluate(async()=>{await document.fonts.ready;await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));});
 let last='',same=0;
 for(let frame=0;frame<30;frame++){
  const current=await page.evaluate(()=>JSON.stringify(['.chart-card','.readout-card','#transport'].map(s=>{const n=document.querySelector(s);if(!n)return null;const r=n.getBoundingClientRect();return [r.x,r.y,r.width,r.height];})));
  same=current===last?same+1:0;last=current;
  if(same>=2)return;
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(r)));
 }
 throw Error('Responsive geometry did not settle across 30 frames: '+last);
}
async function setViewport(page,size){await page.setViewportSize(size);await settleLayout(page);}
/* Capture the user's real viewport, without full-page capture changing its size. */
async function capturePage(page,options){await settleLayout(page);return page.screenshot({...options,animations:'disabled'});}
module.exports={settleLayout,setViewport,capturePage};
