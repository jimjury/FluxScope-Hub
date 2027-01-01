function shared() {return {
  data:{busy:false,error:'',feedback:'',demo:false,snapshot:{}},
  onShow(){this.activate();},
  activate(){this._visible=true;this._pageEpoch=(this._pageEpoch||0)+1;this.setData({focusedField:'',confirming:false,pendingAction:''});this.sync();},
  onHide(){this._visible=false;this._pageEpoch++;this._asking=null;if(this.data.busy)this.setData({feedback:'请求已中断，请重新核验操作结果',error:''});getApp().client.pause();this.setData({confirming:false,locked:false,focusedField:'',pendingAction:''});this.clearDrafts();},
  onUnload(){this.onHide();},
  clearDrafts(){const changes={};for(const key of ['password','invitation','resourceToken','computeToken'])if(Object.prototype.hasOwnProperty.call(this.data,key))changes[key]='';this.setData(changes);},
  async ask(title,content){
    if(this._asking||this.data.busy)return false;
    const marker={},epoch=this._pageEpoch,client=getApp().client,scope=client.scope,device=client.device;
    this._asking=marker;this.setData({confirming:true,locked:true});
    try{const yes=await confirm(title,content);return yes&&this._visible&&this._pageEpoch===epoch&&getApp().client===client&&scope===client.scope&&device===client.device;}
    finally{if(this._asking===marker){this._asking=null;this.setData({confirming:false});if(this._visible)this.sync();}}
  },
  sync(){const client=getApp().client,snapshot=client.snapshot();this.setData(Object.assign({snapshot,busy:client.busy,locked:client.busy||!!this.data.confirming,demo:getApp().demo},this.derive?this.derive(snapshot):{}));},
  field(e){const key=e.currentTarget.dataset.field;if(this.data.locked)return;if(this.fields.includes(key)){this.setData({[key]:e.detail.value});this.sync();}},
  activateInput(e){const key=e.currentTarget.dataset.field,disabled=e.currentTarget.dataset.disabled;if(this.data.locked||disabled===true||disabled==='true'||!this._visible||!this.fields.includes(key)||(e.timeStamp||0)<(this._focusTime||0))return;if(this.data.focusedField!==key){this._focusTime=e.timeStamp||0;this.setData({focusedField:key});}},
  focusField(e){const key=e.currentTarget.dataset.field;if(!this._visible||!this.fields.includes(key)||this.data.focusedField===key||(e.timeStamp||0)<(this._focusTime||0))return;this._focusTime=e.timeStamp||0;this.setData({focusedField:key});},
  blurField(e){const key=e.currentTarget.dataset.field;if(!this._visible||this.data.focusedField!==key||(e.timeStamp||0)<(this._focusTime||0))return;this.setData({focusedField:''});},
  async execute(action, message, operation=''){
    if(this.data.busy||this.data.confirming)return;
    const epoch=this._pageEpoch, app=getApp(), client=app.client;
    const current=()=>this._visible&&this._pageEpoch===epoch&&getApp().client===client;
    this.setData({busy:true,locked:true,pendingAction:operation,error:'',feedback:'操作中…'});
    try {const result=await action(); if(current()){this.setData({feedback:typeof message==='function'?message(result):(message||'已完成')});return result;}}
    catch(error){if(current())this.setData({error:error.message,feedback:''});}
    finally{if(current()){this.setData({pendingAction:''});this.sync();}}
  },
};}
function confirm(title, content) {return new Promise(resolve=>wx.showModal({title,content,confirmText:'确认',cancelText:'取消',success:r=>resolve(!!r.confirm),fail:()=>resolve(false)}));}
module.exports={shared,confirm};
