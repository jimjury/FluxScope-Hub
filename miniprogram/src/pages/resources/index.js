const {shared}=require('../../core/page');
const groups=['datasets','models','weights'];
Page(Object.assign(shared(),{
 fields:['query'],
 data:{busy:false,error:'',feedback:'',snapshot:{},groups:['数据','模型','权重'],groupIndex:0,query:'',items:[],total:0,page:1,pages:1,view:'cards',hasQueried:false},
 onShow(){
  this.activate();const c=getApp().client,scope=c.server+'|'+c.scope+'|'+getApp().demo;
  if(this._client!==c||this._scope!==scope){this._client=c;this._scope=scope;this.setData({items:[],total:0,page:1,pages:1,hasQueried:false,error:'',feedback:''});}
 },
 changeGroup(e){if(this.data.locked)return;const index=Number(e.detail.value);if(!Number.isInteger(index)||index<0||index>=groups.length)return;this.setData({groupIndex:index,items:[],total:0,page:1,pages:1,hasQueried:false,error:'',feedback:''});},
 setView(e){if(this.data.locked)return;const view=e.currentTarget.dataset.view;if(['cards','list'].includes(view))this.setData({view});},
 toggleView(){if(!this.data.locked)this.setData({view:this.data.view==='cards'?'list':'cards'});},
 async load(page,operation='search'){
  const result=await this.execute(()=>getApp().client.catalog(groups[this.data.groupIndex],page,this.data.query),'目录已更新',operation);
  if(result&&this._visible)this.setData({items:result.items,total:result.total,page:result.page,pages:result.pages,hasQueried:true});
 },
 search(){if(this.data.locked)return;this.setData({items:[],total:0,page:1,pages:1,hasQueried:false});return this.load(1);},
 previous(){if(this.data.page>1)return this.load(this.data.page-1,'previous');},
 next(){if(this.data.page<this.data.pages)return this.load(this.data.page+1,'next');},
 detail(e){if(this.data.locked)return;const item=this.data.items[Number(e.currentTarget.dataset.index)];if(item)wx.showModal({title:'资源详情',content:JSON.stringify(item,null,2),showCancel:false,confirmText:'知道了'});},
}));
