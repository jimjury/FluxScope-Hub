function shared() {return {
  data:{busy:false,error:'',feedback:'',demo:false,snapshot:{}},
  onShow(){this.activate();},
  activate(){this._visible=true;this._pageEpoch=(this._pageEpoch||0)+1;this.sync();},
  onHide(){this._visible=false;this._pageEpoch++;if(this.data.busy)this.setData({feedback:'请求已中断，请重新核验操作结果',error:''});getApp().client.pause();this.clearDrafts();},
  onUnload(){this.onHide();},
  clearDrafts(){const changes={};for(const key of ['password','invitation','resourceToken','computeToken'])if(Object.prototype.hasOwnProperty.call(this.data,key))changes[key]='';this.setData(changes);},
  async ask(title,content){const epoch=this._pageEpoch,client=getApp().client,scope=client.scope,device=client.device;const yes=await confirm(title,content);return yes&&this._visible&&this._pageEpoch===epoch&&getApp().client===client&&scope===client.scope&&device===client.device;},
  sync(){this.setData({snapshot:getApp().client.snapshot(),busy:getApp().client.busy,demo:getApp().demo});},
  field(e){const key=e.currentTarget.dataset.field; if(this.fields.includes(key))this.setData({[key]:e.detail.value});},
  async execute(action, message){
    if(this.data.busy)return;
    const epoch=this._pageEpoch, app=getApp(), client=app.client;
    const current=()=>this._visible&&this._pageEpoch===epoch&&getApp().client===client;
    this.setData({busy:true,error:'',feedback:'操作中…'});
    try {const result=await action(); if(current()){this.setData({feedback:message||'已完成'});this.sync();return result;}}
    catch(error){if(current())this.setData({error:error.message,feedback:''});}
    finally{if(current())this.sync();}
  },
};}
function confirm(title, content) {return new Promise(resolve=>wx.showModal({title,content,confirmText:'确认',cancelText:'取消',success:r=>resolve(!!r.confirm),fail:()=>resolve(false)}));}
module.exports={shared,confirm};
