const {shared}=require('../../core/page');
const lookup={queued:'排队中',running:'运行中',preparing:'准备中',stopping:'正在终止',stopped:'已停止',completed:'已完成',failed:'失败',cancelled:'已取消',interrupted:'已中断'};
function decorate(item){return Object.assign({},item,{shortId:item.job.slice(0,8)+'…'+item.job.slice(-6),statusText:lookup[item.status]||('未知状态：'+item.status),cancellable:['queued','running','preparing'].includes(item.status)});}
function cancelMessage(result){
 if(result.status==='stopping')return '终止请求已提交，请刷新核对最终状态';
 return {completed:'任务已完成，无需终止',stopped:'任务已停止',cancelled:'任务已取消',failed:'任务已失败，无需终止',interrupted:'任务已中断，无需终止'}[result.status]||('当前状态：'+(lookup[result.status]||result.status)+'，请刷新核对');
}
Page(Object.assign(shared(),{
 fields:[],data:{busy:false,error:'',feedback:'',snapshot:{},items:[],offset:0,nextOffset:null,total:0,pageNumber:1},
 onShow(){this.activate();const c=getApp().client,scope=c.server+'|'+c.scope+'|'+getApp().demo;if(this._client!==c||this._scope!==scope){this._client=c;this._scope=scope;this.setData({items:[],offset:0,nextOffset:null,total:0,pageNumber:1,error:'',feedback:''});}},
 async load(offset,operation='refresh'){
  const data=await this.execute(()=>getApp().client.jobs('history','0'.repeat(32),{offset}),'任务目录已更新',operation);
  if(data&&this._visible)this.setData({items:data.items.map(decorate),offset:data.offset,total:data.total,pageNumber:Math.floor(data.offset/24)+1,nextOffset:data.next_offset>=data.total?null:data.next_offset});
 },
 refresh(){return this.load(0);},previous(){if(this.data.offset>0)return this.load(Math.max(0,this.data.offset-24),'previous');},next(){if(this.data.nextOffset!==null)return this.load(this.data.nextOffset,'next');},
 updateStatus(result){this.setData({items:this.data.items.map(i=>i.job===result.job?decorate(Object.assign({},i,{status:result.status})):i)});},
 async inspect(e){
  if(this.data.locked)return;const item=this.data.items[Number(e.currentTarget.dataset.index)];if(!item)return;
  const result=await this.execute(()=>getApp().client.jobs('status',item.job),'状态已更新','inspect:'+item.job);
  if(result&&this._visible){this.updateStatus(result);wx.showModal({title:'任务状态',content:JSON.stringify(result,null,2),showCancel:false,confirmText:'知道了'});}
 },
 async cancel(e){
  if(this.data.locked)return;const item=this.data.items[Number(e.currentTarget.dataset.index)];if(!item||!item.cancellable)return;
  if(!await this.ask('终止任务','将停止任务 '+item.shortId+'，已生成数据按服务器规则保留。断开连接无需终止。'))return;
  const current=this.data.items.find(i=>i.job===item.job);
  if(!current||!current.cancellable){this.setData({feedback:'任务状态已变化，请查看详情'});return;}
  const result=await this.execute(()=>getApp().client.jobs('cancel',item.job),cancelMessage,'cancel:'+item.job);
  if(result&&this._visible)this.updateStatus(result);
 },
}));
