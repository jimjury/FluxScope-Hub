/* Trusted row-wise CNN contract. No history, labels, fitting or hidden model state. */
'use strict';
globalThis.SOHUDAKernel=class {
 constructor(value,readTensor){
  const cfg=value.config||{},w=cfg.width,d=cfg.depth;
  if(value.format!=='fluxscope.sohuda.fp32.v1'||!Number.isInteger(w)||w<2||w>256||!Number.isInteger(d)||d<1||d>4||JSON.stringify(value.features)!==JSON.stringify(['Avg_Capacity','Max_Capacity','v_low','v_high']))throw Error('SOHUDA声明或维度无效');
  this.w=w;this.depth=d;this.t={};
  const need=(name,shape)=>{const v=value.tensors?.[name];if(!v||JSON.stringify(v.shape)!==JSON.stringify(shape))throw Error('CNN权重维度不符：'+name);this.t[name]=readTensor(v)};
  need('token_proj.weight',[w,1]);need('token_proj.bias',[w]);
  for(let i=0;i<d;i++){
   const p='feature.'+i+'.net.';
   need(p+'0.weight',[w,w,3]);need(p+'0.bias',[w]);need(p+'4.weight',[w,w,1]);need(p+'4.bias',[w]);
   for(const b of [1,5])for(const k of ['weight','bias','running_mean','running_var'])need(p+b+'.'+k,[w]);
  }
  need('regressor.0.weight',[Math.floor(w/2),w]);need('regressor.0.bias',[Math.floor(w/2)]);need('regressor.3.weight',[1,Math.floor(w/2)]);need('regressor.3.bias',[1]);
  this.scaler=value.input_transform;if(this.scaler?.kind!=='segment_minmax_v1'||!Array.isArray(this.scaler.capacity))throw Error('缺少已保存的CNN预处理');
  const valid=rule=>{if(!rule||['scale','offset'].some(k=>!Array.isArray(rule[k])||rule[k].length!==2||!rule[k].every(Number.isFinite)))throw Error('CNN预处理参数无效');return rule};
  valid(this.scaler.voltage);valid(this.scaler.fallback);this.intervals=new Map();
  for(const r of this.scaler.capacity){valid(r);if(!Array.isArray(r.voltage)||r.voltage.length!==2||!r.voltage.every(Number.isFinite))throw Error('电压区间无效');const k=r.voltage.map(Math.fround).join(',');if(this.intervals.has(k))throw Error('重复电压区间');this.intervals.set(k,r)}
 }
 affine(vector){const x=Float32Array.from(vector),s=this.scaler,c=this.intervals.get([x[2],x[3]].join(','))||s.fallback;for(let j=0;j<4;j++){const r=j<2?c:s.voltage,k=j%2;x[j]=Math.fround(Math.fround(x[j]*r.scale[k])+r.offset[k])}return x}
 linear(x,name,out){const w=this.t[name+'.weight'],b=this.t[name+'.bias'],y=new Float32Array(out);for(let i=0;i<out;i++){let a=b[i];for(let j=0;j<x.length;j++)a+=w[i*x.length+j]*x[j];y[i]=a}return y}
 conv(x,name,k){const w=this.w,a=this.t[name+'.weight'],b=this.t[name+'.bias'],y=new Float32Array(w*4),pad=(k-1)/2;for(let o=0;o<w;o++)for(let p=0;p<4;p++){let z=b[o];for(let i=0;i<w;i++)for(let q=0;q<k;q++){const t=p+q-pad;if(t>=0&&t<4)z+=a[(o*w+i)*k+q]*x[i*4+t]}y[o*4+p]=z}return y}
 bn(x,name){const t=this.t,y=new Float32Array(x.length);for(let c=0;c<this.w;c++){const scale=Math.fround(t[name+'.weight'][c]/Math.sqrt(t[name+'.running_var'][c]+1e-5));for(let p=0;p<4;p++)y[c*4+p]=Math.fround(Math.fround((x[c*4+p]-t[name+'.running_mean'][c])*scale)+t[name+'.bias'][c])}return y}
 silu(x){for(let j=0;j<x.length;j++)x[j]=x[j]/(1+Math.exp(-x[j]));return x}
 infer(vector){
  const w=this.w,raw=this.affine(vector),t=this.t;let x=new Float32Array(w*4);
  for(let c=0;c<w;c++)for(let p=0;p<4;p++)x[c*4+p]=t['token_proj.weight'][c]*raw[p]+t['token_proj.bias'][c];
  for(let i=0;i<this.depth;i++){const p='feature.'+i+'.net.';let y=this.silu(this.bn(this.conv(x,p+'0',3),p+'1'));y=this.bn(this.conv(y,p+'4',1),p+'5');for(let j=0;j<y.length;j++)y[j]=Math.fround(y[j]+x[j]);x=this.silu(y)}
  const pooled=new Float32Array(w);for(let c=0;c<w;c++)pooled[c]=Math.fround(Math.fround(Math.fround(x[c*4]+x[c*4+1])+x[c*4+2])+x[c*4+3])/4;
  return this.linear(this.silu(this.linear(pooled,'regressor.0',Math.floor(w/2))),'regressor.3',1);
 }
};
