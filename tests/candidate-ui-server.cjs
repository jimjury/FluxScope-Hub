/* Browser-test-only HTTP fixtures. This file is never included by stage_web.py. */
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process');
const ROOT=path.resolve(__dirname,'..');
function createServer(edition='device'){
  const state={wifi:true,ssid:'UI-test-WiFi',brightness:25,uptime:195480,offline:false,bootstrapOffline:false,sd:true,requests:[],servers:[]};
 const send=(res,data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(data));};
 const server=http.createServer(async(req,res)=>{
  const url=new URL(req.url,'http://test.local'),p=url.pathname;let raw='';for await(const chunk of req)raw+=chunk;let body={};try{body=raw?JSON.parse(raw):{};}catch{return send(res,{error:'Invalid JSON'},400);}state.requests.push({path:p,method:req.method,body});
  if(p.startsWith('/api/')){
   if(p==='/api/device/status'){if(state.offline)return send(res,{error:'TEST_DEVICE_OFFLINE'},503);return send(res,{version:'1.2.33',device_id:'TEST-DEVICE-S3',protocol:'hub-4',wifi:state.wifi,wifi_ssid:state.ssid,wifi_rssi:-52,wifi_connecting:false,cloud:false,cloud_url:'',brightness:state.brightness,led:'已联网',color:'#3b6fb6',busy:false,usb_ip:'192.168.10.1',usb_profile:'ncm',uptime_s:state.uptime,server_count:0,active_server:-1});}
   if(p==='/api/device/diagnostics')return send(res,{protocol:'hub-4',uptime_s:state.uptime,wifi:true,wifi_ip:'192.0.2.32',clock_ready:true,heap_free:221184,heap_min:196608,psram_free:6710886,psram_min:6291456,flash_bytes:16777216,spiffs_total:9437184,spiffs_used:2097152,ota_supported:false,ota_reason:'TEST_NO_OTA',usb_busy_drops:0,server_count:0});
   if(p==='/api/session/heartbeat')return send(res,{ok:true});
   if(p==='/api/device/servers')return send(res,{items:[],active:-1,count:0});
   if(p==='/api/wifi/scan')return send(res,{networks:[{ssid:'UI-test-WiFi',rssi:-52,authmode:3},{ssid:'UI-test-Guest',rssi:-66,authmode:0,open:true}]});
   if(p==='/api/wifi/connect'){state.wifi=true;state.ssid=body.ssid;return send(res,{ok:true});}
   if(p==='/api/wifi/disconnect'){state.wifi=false;state.ssid='';return send(res,{ok:true});}
   if(p==='/api/led/config'){state.brightness=body.brightness;return send(res,{ok:true});}
   if(p==='/api/cloud/connect')return send(res,{ok:true});
   if(p==='/api/sd/status')return send(res,{mounted:state.sd,ejected:!state.sd,busy:false,error:'ESP_OK'});
   if(p==='/api/sd/archive')return send(res,{items:[],more:false,generation:1,available_bytes:0,total_bytes:0});
   if(p==='/api/device/clients')return send(res,{uptime_ms:state.uptime*1000,ap_capacity:2,clients:[],sessions:[],blocked:[],usb:true,allowed:true,block_capacity:16,policy_healthy:true});
   if(p==='/api/mobile/share')return send(res,{ap_ssid:'FluxScope-A1B2C3',ap_password:'Test-Only',ap_ip:'192.168.4.1',sta_connected:true,sta_ip:'192.0.2.32'});
   if(p==='/api/mobile/state')return send(res,{configured:true,authenticated:false,via_ap:true,password_set:true,setup_required:false,device_id:'TEST-DEVICE-S3'});
   if(p==='/api/mobile/status')return send(res,{configured:true,password_set:true,setup_required:false,authenticated:true,via_ap:true,interface:'ap'});
   if(p==='/api/wifi/campus')return send(res,{state:'closed',active:false,remaining_seconds:0});
   if(p==='/api/record/status')return send(res,{state:'idle',active:false,committed_samples:0,committed_bytes:0});
    if(p==='/api/bootstrap'){if(state.bootstrapOffline)return send(res,{error:'TEST_BOOTSTRAP_OFFLINE'},503);return send(res,{token:'test-only',catalog:{models:[],weights:[],datasets:[],version:'1.2.33'},version:'1.2.33',root:'Test service',envs:[],settings:{},capabilities:{workflow:1}});}
   if(p==='/api/history')return send(res,{items:[],runs:[]});
   if(p==='/api/device/ota/status')return send(res,{state:'idle',phase:'idle',supported:false,available:false,busy:false,version:'1.2.33',current_version:'1.2.33',message:'TEST_NO_OTA'});
   return send(res,{error:'TEST_UNCONFIGURED_ENDPOINT',path:p},503);
  }
  const mime={'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript','.json':'application/json','.svg':'image/svg+xml','.csv':'text/csv'};
  if(edition==='baseline'&&p.startsWith('/fluxscope/')||p.startsWith('/baseline/fluxscope/')){let asset=p.slice(p.startsWith('/baseline/')?'/baseline/fluxscope/'.length:'/fluxscope/'.length)||'index.html';if(!/^[a-zA-Z0-9_./-]+$/.test(asset)||asset.includes('..'))return send(res,{error:'Not found'},404);try{const bytes=cp.execFileSync('git',['show','1ceaf033d3ef05fa139019102ee4494d3ac3e594:runtime/site/'+asset],{cwd:ROOT,maxBuffer:4000000,stdio:['ignore','pipe','pipe']});res.writeHead(200,{'Content-Type':mime[path.extname(asset)]||'application/octet-stream'});return res.end(bytes);}catch{return send(res,{error:'Not found'},404);}}
  let file;if(edition==='professional')file=path.join(ROOT,'runtime/web',p==='/'?'index.html':p);else file=p==='/health.html'?path.join(ROOT,'firmware/main/health.html'):path.join(ROOT,'firmware/web_image',p==='/'?'index.html':p.endsWith('/')?p+'index.html':p);
  if(!file.startsWith(ROOT+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())return send(res,{error:'Not found',path:p},404);
  res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream','Cache-Control':'no-store'});res.end(fs.readFileSync(file));
 });return {server,state};
}
module.exports={createServer};
if(require.main===module){const {server}=createServer();server.listen(18334,'127.0.0.1',()=>console.log('Candidate production assets; test-only API fixtures: http://127.0.0.1:18334/'));}
