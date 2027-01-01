const {shared,confirm}=require('../../core/page');const {scanOrigin,deviceOrigin,validDevicePassword}=require('../../core/client');
Page(Object.assign(shared(),{
  fields:['address','password'],data:{address:'http://192.168.4.1',password:'',busy:false,error:'',feedback:'',snapshot:{}},
  derive(snapshot){let origin='';try{origin=deviceOrigin(this.data.address);}catch(_){}return{canConnect:!!origin&&snapshot.device!==origin,canLogin:!!snapshot.deviceState&&!snapshot.deviceState.authenticated&&validDevicePassword(this.data.password)};},
  async connect(){const c=getApp().client;if(c.device&&!await this.ask('切换设备','将清除原设备会话，不停止服务器任务。'))return;return this.execute(()=>c.connectDevice(this.data.address),'设备已识别，请登录','connect');},
  refreshDevice(){return this.execute(()=>getApp().client.refreshDevice(),'设备状态已更新','refreshDevice');},
  async login(){const c=getApp().client;const setup=!!(c.deviceState&&!c.deviceState.password_set);if(setup&&!await this.ask('设置设备密码','将保存新的设备访问密码。请记录密码；取消不会修改设备。'))return;
    const password=this.data.password;this.setData({password:''});return this.execute(()=>c.loginDevice(password,setup),'设备登录已验证','login');},
  async disconnect(){if(!await this.ask('断开设备','清除本次设备会话。已提交的服务器任务继续运行。'))return;getApp().client.disconnect();this.setData({password:'',feedback:'设备已断开',error:''});this.sync();},
  scan(){const epoch=this._pageEpoch;wx.scanCode({onlyFromCamera:true,scanType:['qrCode'],success:r=>{if(!this._visible||epoch!==this._pageEpoch)return;try{this.setData({address:scanOrigin(r.result),error:'',feedback:'地址已填入，请确认后连接'});}catch(e){this.setData({error:e.message});}},fail:e=>{if(!this._visible||epoch!==this._pageEpoch)return;this.setData(e&&/cancel/.test(e.errMsg||'')?{feedback:'已取消扫码'}:{error:'扫码失败，请检查相机权限或手动输入地址'});}});},
}));
