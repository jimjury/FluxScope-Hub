"""Synthetic, explicitly labelled data/model; contains no research assets."""
import base64,json,struct,math,hashlib

FEATURES=['Avg_Capacity','Max_Capacity','v_low','v_high']


def fixture(groups=19,full_count=41):
    tensors={}
    def tensor(name,shape,value=0.):
        values=[value]*math.prod(shape)
        tensors[name]={'shape':shape,'data':base64.b64encode(struct.pack('<'+'f'*len(values),*values)).decode()}
    width=4
    tensor('token_proj.weight',[width,1]);tensor('token_proj.bias',[width])
    for k in [0,4]:
        tensor(f'feature.0.net.{k}.weight',[width,width,3 if k==0 else 1]);tensor(f'feature.0.net.{k}.bias',[width])
    for k in [1,5]:
        for field in ['weight','bias','running_mean','running_var']:tensor(f'feature.0.net.{k}.{field}',[width],1. if field in ['weight','running_var'] else 0.)
    for name,shape in [('regressor.0.weight',[2,4]),('regressor.0.bias',[2]),('regressor.3.weight',[1,2]),('regressor.3.bias',[1])]:tensor(name,shape,.8 if name=='regressor.3.bias' else 0.)
    profile={'id':'soh','warmup_control':False,'metrics':['RMSE','MAE','MAPE']}
    model={'format':'fluxscope.sohuda.fp32.v1','architecture':'SOHUDA','features':FEATURES,'outputs':[{'id':'SOH','label':'SOH','unit':'%','factor':100}],
           'config':{'width':4,'depth':1,'dropout':0.},'task_profile':profile,'experiment_id':'synthetic-soh',
           'input_transform':{'kind':'segment_minmax_v1','capacity':[],'fallback':{'scale':[1,1],'offset':[0,0]},'voltage':{'scale':[1,1],'offset':[0,0]}},'tensors':tensors}
    data=[];display=[]
    for g in range(1,groups+1):
        rows=[]
        for i in range(full_count):
            vector=[.9-i*.005,1-i*.004,3.6+g*.01,3.65+g*.01];truth=.91-i*.002-g*.0001
            rows.append({'key':i+17,'features':vector,'truth':truth})
            if i%5==0:data.append({'segment':str(g),'Cycle':i+17,'display_index':i,**dict(zip(FEATURES,vector)),'SOH':truth})
        display.append({'id':str(g),'label':'片段 '+str(g),'rows':rows})
    packet={'format':'fluxscope.experiment.v1','experiment_id':'synthetic-soh','name':'构造实验 · SOH','features':FEATURES,
            'task_profile':{'id':'soh','group_column':'segment','key_column':'Cycle','display_column':'display_index'},'data':data,'display_groups':display,'reference':[]}
    spec={'id':'synthetic-model','name':'构造模型 · SOHUDA','adapter':'builtin','architecture':'SOHUDA','features':FEATURES,'outputs':model['outputs'],'task_profile':profile}
    weight={'id':'synthetic-weight','model_id':spec['id'],'name':'构造权重','collection':'构造实验','path':'library/model.flux.json','dataset_id':'synthetic-data','experiment_id':'synthetic-soh','dataset':'synthetic-soh','condition':'','temperature':'','warmup':0}
    dataset={'id':'synthetic-data','name':'构造数据','kind':'normalized','path':'library/experiment.json','columns':list(data[0]),'rows':len(data),'dataset':'synthetic-soh','dataset_name':'构造实验','condition':'','temperature':'','time':'','target':'SOH','target_factor':100,'task_profile':packet['task_profile'],'experiment_id':'synthetic-soh','groups':[{'id':g['id'],'label':g['label']} for g in display]}
    raw=json.dumps(model,separators=(',',':')).encode();weight['sha256']=hashlib.sha256(raw).hexdigest()
    return model,packet,{'version':'test','models':[spec],'weights':[weight],'datasets':[dataset]}
