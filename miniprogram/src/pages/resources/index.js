const {shared}=require('../../core/page');const groups=['datasets','models','weights'];
Page(Object.assign(shared(),{
 fields:['query'],data:{busy:false,error:'',feedback:'',snapshot:{},groups:['数据','模型','权重'],groupIndex:0,query:'',items:[],total:0,page:1,pages:1,view:'cards'},
 onShow(){this.activate();const c=getApp().client,scope=c.server+'|'+c.scope+'|'+getApp().demo;if(this._client!==c||this._scope!==scope){this._client=c;this._scope=scope;this.setData({items:[],total:0,page:1,pages:1});}},
 changeGroup(e){this.setData({groupIndex:Number(e.detail.value),items:[],total:0,page:1,pages:1});},
 toggleView(){this.setData({view:this.data.view==='cards'?'list':'cards'});},
 async load(page){const result=await this.execute(()=>getApp().client.catalog(groups[this.data.groupIndex],page,this.data.query),'目录已更新');if(result&&this._visible)this.setData({items:result.items,total:result.total,page:result.page,pages:result.pages});},
 search(){return this.load(1);},previous(){return this.load(this.data.page-1);},next(){return this.load(this.data.page+1);},
 detail(e){const item=this.data.items[Number(e.currentTarget.dataset.index)];if(item)wx.showModal({title:'资源详情',content:JSON.stringify(item,null,2),showCancel:false,confirmText:'知道了'});},
}));
