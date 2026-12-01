import {parquetMetadataAsync,parquetReadObjects} from 'hyparquet';
import {compressors} from 'hyparquet-compressors';

const MB=1024*1024;
function cell(v){
  if(typeof v==='bigint'){
    return v>=BigInt(Number.MIN_SAFE_INTEGER)&&v<=BigInt(Number.MAX_SAFE_INTEGER)?Number(v):String(v)+'（超出安全整数范围）';
  }
  if(v instanceof Date)return Number.isFinite(v.getTime())?v.toISOString():null;
  if(v==null||typeof v==='number'&&!Number.isFinite(v))return null;
  if(['string','number','boolean'].includes(typeof v))return v;
  // Binary and rich values are not model inputs.
  return '（非标量）';
}
async function read(blob){
  if(blob.size>128*MB)throw Error('Parquet 文件超过在线版的 128 MiB 限制，请分批或使用本地版。');
  const file={byteLength:blob.size,slice:(start,end)=>blob.slice(start,end).arrayBuffer()};
  const metadata=await parquetMetadataAsync(file,{geoparquet:false});
  const {schema,row_groups,num_rows}=metadata;
  const columns=schema.slice(1).map(c=>c.name);
  if(!columns.length||schema[0].num_children!==columns.length||
    schema.slice(1).some(c=>c.num_children||c.repetition_type==='REPEATED'))
    throw Error('在线版需要平面表，请先展开嵌套或列表列。');
  if(columns.some(x=>!x.trim())||new Set(columns).size!==columns.length)
    throw Error('Parquet 存在空白或重复列名。');
  if(schema.slice(1).some(c=>(c.converted_type==='DECIMAL'||c.logical_type?.type==='DECIMAL')&&
    (c.logical_type?.precision??c.precision??0)>15))
    throw Error('此 Parquet 有高精度 Decimal 列，请确认转换精度后再导入。');
  if(num_rows<=0n)throw Error('数据为空');
  if(columns.length>256||num_rows>500000n||num_rows*BigInt(columns.length)>5000000n||
    row_groups.reduce((size,row)=>size+row.total_byte_size,0n)>384n*BigInt(MB))
    throw Error('Parquet 解压或表格尺寸超过在线版限制。请分批或使用本地版。');
  const rows=await parquetReadObjects({file,metadata,compressors,geoparquet:false});
  if(rows.length!==Number(num_rows))throw Error('Parquet 行数与文件索引不一致。');
  return rows.map(row=>Object.fromEntries(columns.map(name=>[name,cell(Object.hasOwn(row,name)?row[name]:null)])));
}
self.onmessage=async({data})=>{
  try{self.postMessage({rows:await read(data)});}
  catch(e){self.postMessage({error:'无法读取 Parquet：'+(e?.message||'文件损坏或格式不支持')});}
};
