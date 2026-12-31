const {shared,confirm}=require('../../core/page');
const lookup={queued:'排队中',running:'运行中',preparing:'准备中',stopping:'正在终止',stopped:'已停止',completed:'已完成',failed:'失败',cancelled:'已取消',interrupted:'已中断'};
Page(Object.assign(shared(),{
 fields:[],data:{busy:false,error:'',feedback:'',snapshot:{},items:[],offset:0,nextOffset:null},
 onShow(){this.activate();const c=getApp().client;const scope=c.server+'|'+c.scope+'|'+getApp().demo;if(this._client!==c||this._scope!==scope){this._client=c;this._scope=scope;this.setData({items:[],offset:0,nextOffset:null});}},
 async load(offset){const data=await this.execute(()=>getApp().client.jobs('history','0'.repeat(32),{offset}),'任务目录已更新');if(data&&this._visible)this.setData({items:data.items.map(i=>Object.assign({},i,{shortId:i.job.slice(0,8)+'…'+i.job.slice(-6),statusText:lookup[i.status]||('未知状态：'+i.status),cancellable:['queued','running','preparing'].includes(i.status)})),offset:data.offset,nextOffset:data.next_offset>=data.total?null:data.next_offset});},
 refresh(){return this.load(0);},previous(){return this.load(Math.max(0,this.data.offset-24));},next(){if(this.data.nextOffset!==null)return this.load(this.data.nextOffset);},
 async inspect(e){const item=this.data.items[Number(e.currentTarget.dataset.index)];if(!item)return;const r=await this.execute(()=>getApp().client.jobs('status',item.job),'状态已更新');if(r&&this._visible)wx.showModal({title:'任务状态',content:JSON.stringify(r,null,2),showCancel:false,confirmText:'知道了'});},
 async cancel(e){const item=this.data.items[Number(e.currentTarget.dataset.index)];if(!item||!item.cancellable)return;if(!await this.ask('终止任务','将停止任务 '+item.shortId+'，已生成数据按服务器规则保留。断开连接无需终止。'))return;const r=await this.execute(()=>getApp().client.jobs('cancel',item.job),'终止请求已提交，请刷新核对最终状态');if(r&&this._visible){const items=this.data.items.map(i=>i.job===item.job?Object.assign({},i,{status:r.status,statusText:lookup[r.status]||r.status,cancellable:false}):i);this.setData({items});}},
}));
