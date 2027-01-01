'use strict';
// 显式演示模式：所有数据合成，不连接生产设备或服务器。
const job='0123456789abcdef0123456789abcdef';
function demoWx() { const states={};return {request(options) {
  let cancelled=false;
  const timer=setTimeout(()=>{
    if(cancelled)return;
    const u=options.url, body=options.data||{}; let data, cookies=[];
    if(u.endsWith('/api/mobile/state')) data={hostname:'fluxscope-a1b2c3',password_set:true,via_ap:true,authenticated:!!(options.header||{}).Cookie};
    else if(u.endsWith('/api/mobile/login')) {data={ok:true};cookies=['hub_session='+'a'.repeat(64)+'; HttpOnly; Path=/'];}
    else if(u.endsWith('/health')) data={access_protocol:1,identity:{component:'resource',project:'演示服务器（合成）',revision:'demo'}};
    else if(u.includes('/api/resources?')) { const group=/group=([^&]+)/.exec(u)[1];data={group,page:1,pages:1,total:2,items:[{id:'demo-long',name:'Panasonic · Bottleneck-level · 10°C · HWFET [412dbb].flux.json · sd-data-'+'ab'.repeat(32)+'-normalized · 合成示例',condition:'HWFET',source:'合成示例'},{id:'demo-2',name:'LG HG2 · 25°C · UDDS · 演示资源',condition:'UDDS',source:'合成示例'}]}; }
    else if(u.endsWith('/api/access/pair'))data=body.action==='claim'?{state:'approved',tokens:{resource:'demo-resource',compute:'demo-compute'}}:{pairing:'c'.repeat(32),claim_secret:'d'.repeat(43)};
    else if(body.action==='history')data={items:[{job,status:'completed',model:'通用多目标模型（合成）',dataset:'Panasonic · 10°C · HWFET · 演示数据'},{job:'b'.repeat(32),status:states['b'.repeat(32)]||'running',model:'GRU · 演示模型',dataset:'LG HG2 · 25°C · UDDS'}],total:2,offset:0,next_offset:2};
    else {if(body.action==='cancel'){states[body.job]='stopped';data={job:body.job,status:'stopping'};}else data={job:body.job,status:states[body.job]||(body.job==='b'.repeat(32)?'running':'completed'),processed:100,total:100,metrics:{RMSE:1.29,MAE:1.08}};}
    options.success({statusCode:200,data,cookies,header:{}});
  },150);
  return {abort(){cancelled=true;clearTimeout(timer);options.fail({errMsg:'abort'});}};
}};}
module.exports={demoWx,job};
