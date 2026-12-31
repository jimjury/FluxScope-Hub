const {shared,confirm}=require('../../core/page');
Page(Object.assign(shared(),{
 fields:['serverAddress','clientName','invitation','resourceToken','computeToken'],data:{busy:false,error:'',feedback:'',snapshot:{},serverAddress:'',clientName:'Android 手机',invitation:'',resourceToken:'',computeToken:''},
 connectServer(){return this.execute(()=>getApp().client.connectServer(this.data.serverAddress),'服务器已识别，请核对归属后授权');},
 async clearServer(){if(!await this.ask('清除服务器授权','清除本次资源和推理令牌，不终止服务器任务。'))return;getApp().client.clearServer();this.setData({resourceToken:'',computeToken:'',invitation:'',feedback:'授权已清除',error:''});this.sync();},
 async pair(){if(!await this.ask('确认配对服务器',getApp().client.server+'\n仅向自己信任的服务器发送邀请码。'))return;const invitation=this.data.invitation;this.setData({invitation:''});return this.execute(()=>getApp().client.pair(invitation,this.data.clientName,true),'已申请，请在管理器批准后检查');},
 async claim(){const r=await this.execute(()=>getApp().client.claimPair(),'已检查配对状态');if(r&&this._visible)this.setData({feedback:r.approved?'配对已批准，授权已载入':'仍待管理员批准，请稍后手动检查'});},
 async saveTokens(){if(!await this.ask('确认使用令牌',getApp().client.server+'\n资源与推理令牌分别使用，仅保留本次会话。'))return;const r=this.data.resourceToken,c=this.data.computeToken;this.setData({resourceToken:'',computeToken:''});return this.execute(()=>getApp().client.setTokens(r,c,true),'令牌已载入，实际请求时核验权限');},
 async toggleDemo(){if(!await this.ask('切换运行模式','将清除本次设备和服务器授权；不停止服务器任务。'))return;getApp().setDemo(!getApp().demo);this.setData({resourceToken:'',computeToken:'',invitation:'',serverAddress:getApp().demo?'https://demo.example.com':'',feedback:'运行模式已切换',error:''});this.sync();},
}));
