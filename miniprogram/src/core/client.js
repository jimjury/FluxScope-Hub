'use strict';
const stale = () => new Error('操作已取消，请重新操作');
function validDevicePassword(value){return typeof value==='string'&&/^[\x21-\x7e]{6,63}$/.test(value);}
function deviceOrigin(value) {
  const m = /^http:\/\/(\d+\.\d+\.\d+\.\d+)(?::(\d{1,5}))?\/?$/.exec(String(value).trim());
  if (!m) throw new Error('设备地址需为同网段的 http://局域网IPv4 地址');
  const a = m[1].split('.').map(Number);
  if (a.some((n, i) => n > 255 || String(n) !== m[1].split('.')[i])) throw new Error('IPv4 地址格式不正确');
  if (!(a[0] === 10 || a[0] === 192 && a[1] === 168 || a[0] === 172 && a[1] >= 16 && a[1] <= 31)) throw new Error('仅允许局域网设备地址');
  if (m[2] && (+m[2] < 1 || +m[2] > 65535)) throw new Error('端口范围为 1–65535');
  return 'http://' + m[1] + (m[2] ? ':' + Number(m[2]) : '');
}
function serverOrigin(value) {
  const m = /^https:\/\/([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::(\d{1,5}))?\/?$/i.exec(String(value).trim());
  if (!m || !m[1].includes('.') || m[1].includes('..') || /^\d[\d.]*$/.test(m[1]) || m[1].split('.').some(p => !/^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/i.test(p))) throw new Error('服务器需为完整的 HTTPS 域名，不含路径、令牌或查询参数');
  if (m[2] && (+m[2] < 1 || +m[2] > 65535)) throw new Error('端口范围为 1–65535');
  return 'https://' + m[1].toLowerCase() + (m[2] ? ':' + Number(m[2]) : '');
}
function scanOrigin(value) {
  const m = /^(http:\/\/[^/?#]+)(?:\/(?:mobile\.html|index\.html)?)?$/.exec(String(value).trim());
  if (!m) throw new Error('请扫描 ESP32 网页地址码；Wi-Fi 密码码请使用系统相机');
  return deviceOrigin(m[1]);
}
class Transport {
  constructor(wx, timeout = 15000) { this.wx = wx; this.timeout = timeout; this.pending = new Set(); }
  request(url, method = 'GET', data, header = {}) {
    return new Promise((resolve, reject) => {
      let done = false, task, timer;
      const end = (fn, value) => { if (done) return; done = true; clearTimeout(timer); this.pending.delete(cancel); fn(value); };
      const cancel = () => { end(reject, stale()); if (task && task.abort) task.abort(); };
      this.pending.add(cancel);
      timer = setTimeout(() => { end(reject, new Error('请求超时，请检查网络后重试')); if (task && task.abort) task.abort(); }, this.timeout);
      try {
        task = this.wx.request({url, method, data, timeout: this.timeout, header: Object.assign({'Content-Type':'application/json'}, header),
          success: r => {
            if (r.statusCode < 200 || r.statusCode >= 300) return end(reject, new Error('HTTP ' + r.statusCode + (r.statusCode === 401 || r.statusCode === 403 ? '：请重新授权或检查权限' : '：请求未完成')));
            if (!r.data || typeof r.data !== 'object' || Array.isArray(r.data)) return end(reject, new Error('服务器返回格式不正确'));
            if (JSON.stringify(r.data).length > 1024 * 1024) return end(reject, new Error('响应过大，请缩小查询范围'));
            end(resolve, r);
          },
          fail: () => end(reject, new Error('连接失败：请检查同网段、HTTPS 合法域名或微信网络权限'))
        });
      } catch (_) { end(reject, new Error('网络接口不可用')); }
    });
  }
  abort() { Array.from(this.pending).forEach(cancel => cancel()); }
}
class Client {
  constructor(transport) {
    this.net = transport; this.epoch = 0; this.busy = false;
    this.device = ''; this.server = ''; this.cookie = ''; this.resource = ''; this.compute = '';
    this.claim = null; this.identity = null; this.deviceState = null; this.checkedAt = ''; this.scope = 0;
  }
  pause() { this.epoch++; this.net.abort(); this.busy = false; }
  disconnect() { this.pause(); this.cookie = ''; this.device = ''; this.deviceState = null; }
  clearServer() { this.pause(); this.scope++; this.server = ''; this.resource = ''; this.compute = ''; this.claim = null; this.identity = null; }
  snapshot() { return {busy:this.busy, device:this.device, server:this.server, deviceState:this.deviceState,
    resourceReady:!!this.resource, computeReady:!!this.compute, pairing:!!this.claim, checkedAt:this.checkedAt,
    serverIdentity:this.identity ? {project:this.identity.project, revision:this.identity.revision} : null}; }
  async run(fn) {
    if (this.busy) throw new Error('请等待当前操作完成');
    this.busy = true; const epoch = this.epoch;
    const check = () => { if (epoch !== this.epoch) throw stale(); };
    try { const value = await fn(check); check(); this.checkedAt = new Date().toISOString(); return value; }
    finally { if (epoch === this.epoch) this.busy = false; }
  }
  connectDevice(value) {
    if(this.busy)return Promise.reject(new Error('请等待当前操作完成'));
    const origin = deviceOrigin(value); this.disconnect();
    return this.run(async check => {
      const r = await this.net.request(origin + '/api/mobile/state'); check();
      if (!/^fluxscope-[a-f0-9]{6}$/i.test(r.data.hostname) || typeof r.data.password_set !== 'boolean' || typeof r.data.via_ap !== 'boolean') throw new Error('未识别到支持的小程序设备接口');
      this.device = origin; this.deviceState = {hostname:r.data.hostname, password_set:r.data.password_set, via_ap:r.data.via_ap, authenticated:false};
      return this.deviceState;
    });
  }
  refreshDevice(){
    if(!this.device)return Promise.reject(new Error('请先连接设备'));
    return this.run(async check=>{
      const r=await this.net.request(this.device+'/api/mobile/state','GET',undefined,this.cookie?{Cookie:this.cookie}:{});check();
      const d=r.data;
      if(d.hostname!==this.deviceState.hostname){this.disconnect();throw new Error('设备身份已变化，请重新识别后登录');}
      if(typeof d.password_set!=='boolean'||typeof d.via_ap!=='boolean'||typeof d.authenticated!=='boolean')throw new Error('设备状态响应无效');
      if(!d.authenticated)this.cookie='';
      this.deviceState={hostname:d.hostname,password_set:d.password_set,via_ap:d.via_ap,authenticated:d.authenticated};return this.deviceState;
    });
  }
  loginDevice(password, setupConfirmed) {
    if (!this.deviceState) return Promise.reject(new Error('请先连接设备'));
    if (!this.deviceState.password_set && (!this.deviceState.via_ap || !setupConfirmed)) return Promise.reject(new Error('首次设置须连接设备热点并确认保存密码'));
    if (!validDevicePassword(password)) return Promise.reject(new Error('密码使用 6–63 位英文、数字或符号，不含空格'));
    return this.run(async check => {
      const r = await this.net.request(this.device + '/api/mobile/login', 'POST', {password}); check();
      const cookies = (r.cookies || []).concat(Object.keys(r.header || {}).filter(k=>k.toLowerCase()==='set-cookie').map(k=>r.header[k])).join(';');
      const match = /(?:^|[;,\s])hub_session=([a-f0-9]{64})(?:;|\s|$)/.exec(cookies);
      if (!match) throw new Error('设备未返回有效会话，请检查微信客户端兼容性');
      const cookie = 'hub_session=' + match[1];
      const verify = await this.net.request(this.device + '/api/mobile/state', 'GET', undefined, {Cookie:cookie}); check();
      if (verify.data.hostname !== this.deviceState.hostname || verify.data.authenticated !== true) { this.cookie=''; throw new Error('设备身份变化或会话验证失败'); }
      this.deviceState = {hostname:verify.data.hostname,password_set:verify.data.password_set,via_ap:verify.data.via_ap,authenticated:true};
      this.cookie=cookie;
      return this.deviceState;
    });
  }
  connectServer(value) {
    if(this.busy)return Promise.reject(new Error('请等待当前操作完成'));
    const origin = serverOrigin(value),previous=origin===this.server?this.identity:null;if(!previous)this.clearServer();
    return this.run(async check => {
      const r = await this.net.request(origin + '/health'); check(); const d=r.data;
      const identity=d.identity;
      if (d.access_protocol !== 1 || !identity || identity.component!=='resource' || typeof identity.project !== 'string' || !identity.project || typeof identity.revision !== 'string') throw new Error('服务器不支持独立客户端授权协议');
      if(previous&&previous.project!==identity.project){this.clearServer();throw new Error('服务器项目身份已变化，旧授权已清除，请重新核对并授权');}
      this.server = origin; this.identity = {project:identity.project,revision:identity.revision}; return this.identity;
    });
  }
  setTokens(resource, compute, trusted) {
    if (!trusted || !this.server || !this.identity) throw new Error('请先核对并确认服务器身份');
    for (const token of [resource,compute]) if (typeof token !== 'string' || token.length > 512 || /[\s\x00-\x1f]/.test(token)) throw new Error('令牌格式不正确');
    if (!resource && !compute) throw new Error('请至少输入一种令牌');
    if(resource.startsWith('fsc_')||compute.startsWith('fsr_'))throw new Error('资源与推理令牌填写位置不正确');
    this.pause(); this.scope++; this.resource=resource; this.compute=compute; this.claim=null;
  }
  pair(invitation, name, trusted) {
    if (!trusted || !this.server) return Promise.reject(new Error('请先核对并确认服务器身份'));
    if (!invitation || invitation.length>256 || !name.trim() || name.length>64) return Promise.reject(new Error('请填写有效邀请码和客户端名称'));
    return this.run(async check => {
      const r=await this.net.request(this.server+'/api/access/pair','POST',{action:'request',invitation,name:name.trim()}); check();
      if (!/^[a-f0-9]{32}$/.test(r.data.pairing) || typeof r.data.claim_secret!=='string' || !/^[A-Za-z0-9_-]{32,128}$/.test(r.data.claim_secret)) throw new Error('配对响应无效');
      this.claim={pairing:r.data.pairing,secret:r.data.claim_secret}; return {pending:true};
    });
  }
  claimPair() {
    if (!this.claim) return Promise.reject(new Error('请先申请配对'));
    return this.run(async check => {
      const r=await this.net.request(this.server+'/api/access/pair','POST',{action:'claim',pairing:this.claim.pairing,claim_secret:this.claim.secret}); check();
      if (r.data.tokens) {
        const tokens=r.data.tokens;
        if (!Object.keys(tokens).length || Object.keys(tokens).some(k=>!['resource','compute'].includes(k)) || Object.values(tokens).some(v=>typeof v!=='string'||!v||v.length>512||/[\s\x00-\x1f]/.test(v)) || (tokens.resource||'').startsWith('fsc_') || (tokens.compute||'').startsWith('fsr_')) throw new Error('配对令牌响应无效');
        this.scope++; this.resource=tokens.resource||''; this.compute=tokens.compute||''; this.claim=null; return {approved:true};
      }
      if(r.data.state!=='pending')throw new Error('配对状态无法识别，请在管理器核对');
      return {approved:false};
    });
  }
  catalog(group, page=1, query='') {
    if (!this.server || !this.resource) return Promise.reject(new Error('请先设置资源授权'));
    if (!['datasets','models','weights'].includes(group) || !Number.isInteger(page) || page<1 || query.length>100) return Promise.reject(new Error('目录参数不正确'));
    return this.run(async check => {
      const r=await this.net.request(this.server+'/api/resources?group='+group+'&view=compact&page='+page+'&limit=12&q='+encodeURIComponent(query),'GET',undefined,{Authorization:'Bearer '+this.resource}); check();
      if (r.data.group!==group || !Array.isArray(r.data.items) || r.data.items.length>30 || r.data.items.some(i=>!i||typeof i.id!=='string'||!i.id) || !Number.isInteger(r.data.pages) || r.data.pages<1 || !Number.isInteger(r.data.total) || r.data.total<0 || !Number.isInteger(r.data.page) || r.data.page<1 || r.data.page>r.data.pages) throw new Error('目录响应无效');
      return r.data;
    });
  }
  jobs(action, job, extra={}) {
    if (!this.server || !this.compute) return Promise.reject(new Error('请先设置推理授权'));
    if (!['history','status','cancel'].includes(action) || !/^[a-f0-9]{32}$/.test(job)) return Promise.reject(new Error('任务参数不正确'));
    return this.run(async check => {
      const r=await this.net.request(this.server+'/api/jobs','POST',Object.assign({},extra,{compute_only:true,compute_token:this.compute,action,job})); check();
      if (action==='history') {
        const d=r.data;
        if (!Array.isArray(d.items) || d.items.length>24 || d.items.some(i=>!i||!/^[a-f0-9]{32}$/.test(i.job)||typeof i.status!=='string') || !Number.isInteger(d.total) || d.total<0 || d.offset!==extra.offset || !Number.isInteger(d.next_offset) || d.next_offset!==Math.min(d.offset+d.items.length,d.total) || (d.next_offset===d.offset&&d.offset<d.total)) throw new Error('任务目录响应无效');
      } else if (r.data.job !== job || typeof r.data.status!=='string') throw new Error('任务身份或状态不正确');
      return r.data;
    });
  }
}
module.exports={Transport,Client,deviceOrigin,serverOrigin,scanOrigin,validDevicePassword};
