/* Exact coefficients over the explicitly supplied finite pairs; no model or source-data mutation. */
(function(root){'use strict';
 function pearson(x,y){let ax=0,ay=0;for(let i=0;i<x.length;i++){ax=Math.max(ax,Math.abs(x[i]));ay=Math.max(ay,Math.abs(y[i]));}if(!ax||!ay)return null;let mx=0,my=0,vx=0,vy=0,c=0;for(let i=0;i<x.length;i++){const a=x[i]/ax,b=y[i]/ay,n=i+1,dx=a-mx,dy=b-my;mx+=dx/n;my+=dy/n;vx+=dx*(a-mx);vy+=dy*(b-my);c+=dx*(b-my);}return vx>0&&vy>0?Math.max(-1,Math.min(1,c/Math.sqrt(vx)/Math.sqrt(vy))):null;}
 function ranks(a){const ids=a.map((_,i)=>i).sort((i,j)=>a[i]-a[j]),out=new Array(a.length);for(let i=0;i<ids.length;){let j=i+1;while(j<ids.length&&a[ids[j]]===a[ids[i]])j++;const rank=(i+j-1)/2+1;for(let k=i;k<j;k++)out[ids[k]]=rank;i=j;}return out;}
 function ties(sorted,key){let total=0;for(let i=0;i<sorted.length;){let j=i+1;while(j<sorted.length&&key(sorted[j])===key(sorted[i]))j++;const n=j-i;total+=n*(n-1)/2;i=j;}return total;}
 function kendall(x,y){const pairs=x.map((a,i)=>({x:a,y:y[i]})).sort((a,b)=>a.x-b.x||a.y-b.y),n=pairs.length,total=n*(n-1)/2,tx=ties(pairs,p=>p.x),byY=pairs.slice().sort((a,b)=>a.y-b.y),ty=ties(byY,p=>p.y);let joint=0;for(let i=0;i<n;){let j=i+1;while(j<n&&pairs[j].x===pairs[i].x&&pairs[j].y===pairs[i].y)j++;joint+=(j-i)*(j-i-1)/2;i=j;}const denominator=Math.sqrt(total-tx)*Math.sqrt(total-ty);if(!denominator)return null;const ys=[...new Set(byY.map(p=>p.y))],indices=new Map(ys.map((v,i)=>[v,i+1])),tree=new Int32Array(ys.length+1);let seen=0,discordant=0;const sum=i=>{let v=0;for(;i>0;i-=i&-i)v+=tree[i];return v;};for(let i=0;i<n;){let j=i+1;while(j<n&&pairs[j].x===pairs[i].x)j++;for(let k=i;k<j;k++)discordant+=seen-sum(indices.get(pairs[k].y));for(let k=i;k<j;k++)for(let t=indices.get(pairs[k].y);t<tree.length;t+=t&-t)tree[t]++;seen+=j-i;i=j;}return Math.max(-1,Math.min(1,(total-tx-ty+joint-2*discordant)/denominator));}
 function calculate(x,y,method='pearson',missing='omit'){
  if(!Array.isArray(x)||!Array.isArray(y)||x.length!==y.length)throw Error('比较数组必须等长。');if(!['pearson','spearman','kendall'].includes(method))throw Error('未知相关性方法。');
  const a=[],b=[];for(let i=0;i<x.length;i++)if(Number.isFinite(x[i])&&Number.isFinite(y[i])){a.push(x[i]);b.push(y[i]);}
  const result={coefficient:null,n:a.length,dropped:x.length-a.length,reason:''};if(missing==='raise'&&result.dropped)return {...result,reason:'含缺失或非有限数值，请更换缺失值处理方式。',invalid:true};if(a.length<2){result.reason='有效成对样本不足 2 个';return result;}
  result.coefficient=method==='pearson'?pearson(a,b):method==='spearman'?pearson(ranks(a),ranks(b)):kendall(a,b);if(result.coefficient===null)result.reason=a.every(v=>v===a[0])||b.every(v=>v===b[0])?'常量列，相关系数无定义':'数值精度不足，无法稳定计算';return result;
 }
 function align({length,predictions,alignment,rawKeys,confirmed}){
  const target=new Array(length).fill(null),occupied=new Set();let matched=0,unmatched=0;
  if(alignment==='row'&&!confirmed)throw Error('请先确认原始文件与运行输入逐行对应，未重排或删行。');
  let lookup;if(alignment==='key'){if(!Array.isArray(rawKeys)||rawKeys.length!==length)throw Error('请选择原始数据样本键。');lookup=new Map();rawKeys.forEach((key,i)=>{if(!Number.isFinite(key))return;if(lookup.has(key))throw Error('原始数据样本键重复，不能唯一匹配。');lookup.set(key,i);});}else if(alignment!=='row')throw Error('请选择样本对应方式。');
  const predKeys=new Set();for(const p of predictions){const key=alignment==='row'?p.row:p.key;if(!Number.isFinite(key)){unmatched++;continue;}if(predKeys.has(key))throw Error('预测样本键重复，请限定单组或改用唯一键。');predKeys.add(key);const i=alignment==='row'?key:lookup.get(key);if(!Number.isInteger(i)||i<0||i>=length){unmatched++;continue;}if(occupied.has(i))throw Error('多个预测值对应同一原始样本，无法唯一匹配。');occupied.add(i);target[i]=p.value;matched++;}
  return {target,matched,unmatchedPredictions:unmatched,unmatchedRows:length-matched};
 }
 const api={calculate,align};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.FluxCorrelation=api;
})(typeof self!=='undefined'?self:globalThis);
