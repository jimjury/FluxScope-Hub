"""Prepare an independent SD resource folder. Never converts or executes user models."""
import argparse, base64, csv, hashlib, json, os, shutil, tempfile
from pathlib import Path
MAX_ROWS=100_000
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def check_model(path):
    if not 0<path.stat().st_size<=32*1024**2:raise ValueError('模型文件超过 32MiB')
    v=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(v,dict):raise ValueError('模型文件必须是 JSON 对象')
    if v.get('format')!='fluxscope.gru.fp32.v1':raise ValueError('模型必须是兼容的 .flux.json GRU；不会自动转换 .pt')
    features=v.get('features')
    if not isinstance(features,list) or not features or any(not isinstance(x,str) or not x.strip() for x in features) or len(set(features))!=len(features):raise ValueError('模型输入声明无效')
    tensors=v.get('tensors',{})
    if not isinstance(tensors,dict) or not tensors or len(tensors)>64:raise ValueError('模型张量声明无效')
    for t in tensors.values():
        if not isinstance(t,dict):raise ValueError('模型张量声明无效')
        shape=t.get('shape');data=base64.b64decode(t.get('data',''),validate=True)
        if not isinstance(shape,list) or not 1<=len(shape)<=2 or any(type(x)!=int or not 1<=x<=16384 for x in shape):raise ValueError('模型张量维度无效')
        n=1
        for x in shape:n*=x
        if n*4!=len(data):raise ValueError('模型张量长度无效')
    shape=tensors.get('proj.0.weight',{}).get('shape',[])
    if len(shape)!=2 or shape[1]!=len(features):raise ValueError('模型输入维度不一致')
    return v
def check_data(path):
    if not 0<path.stat().st_size<=16*1024**2:raise ValueError('数据文件超过 16MiB')
    with path.open('r',encoding='utf-8-sig',newline='') as f:
        reader=csv.reader(f,delimiter='\t' if path.suffix.lower()=='.tsv' else ',')
        header=[x.strip() for x in next(reader,[])]
        if not header or any(not x.strip() for x in header) or len(set(header))!=len(header):raise ValueError('数据表头为空或重复')
        count=0
        for row in reader:
            if not row:continue
            if len(row)!=len(header):raise ValueError('数据列数不一致')
            count+=1
            if count*len(header)>1_000_000 or len(header)>512:raise ValueError('数据展开后超过 1000000 单元或 512 列')
            if count>MAX_ROWS:raise ValueError('首版 SD 数据最多 100000 行，请按独立序列分文件')
        if not count:raise ValueError('数据为空')
def prepare(output,data,models,scaler=None,kind='normalized'):
    output=Path(output).resolve()
    if output.exists():raise ValueError('输出目录已存在；请选择新目录，避免覆盖资源')
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=Path(tempfile.mkdtemp(prefix='.sd-pack-',dir=output.parent))
    resources=[]
    try:
        root=stage/'fluxscope';root.mkdir()
        def add(source,role):
            source=Path(source).resolve();size=source.stat().st_size
            if len(source.name.encode('utf-8'))>192:raise ValueError('文件显示名称超过 192 字节，请缩短源文件名')
            maximum={'dataset':16*1024**2,'model':32*1024**2,'scaler':1024**2}[role]
            if not 0<size<=maximum:raise ValueError('文件超过 SD 浏览器资源限制：'+source.name)
            before=digest(source)
            ext=('.tsv' if source.suffix.lower()=='.tsv' else '.csv') if role=='dataset' else '.flux.json' if role=='model' else '.json'
            resource_id=role+'-'+before[:48]
            path={'dataset':'datasets','model':'models','scaler':'scalers'}[role]+'/'+resource_id+ext
            dest=root/path;dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(source,dest)
            if digest(dest)!=before or digest(source)!=before:raise ValueError('准备期间源文件发生变化')
            if any(x['id']==resource_id for x in resources):return resource_id
            item={'id':resource_id,'name':source.name,'kind':role,'path':path,'bytes':size,'sha256':before}
            # IDs use a fixed 48-character hash prefix to stay within the device's 64-character bound.
            item['id']=role+'-'+before[:48]
            if role=='dataset':item['input_kind']=kind
            resources.append(item);return item['id']
        sid=None
        if scaler:
            if not 0<Path(scaler).stat().st_size<=1024**2:raise ValueError('scaler 超过 1MiB')
            value=json.loads(Path(scaler).read_text(encoding='utf-8-sig'))
            if not isinstance(value,dict) or not isinstance(value.get('offset'),dict) or not isinstance(value.get('scale'),dict):raise ValueError('scaler 必须包含 offset 和 scale')
            sid=add(scaler,'scaler')
        for path in data:
            path=Path(path)
            if path.suffix.lower() not in ('.csv','.tsv'):raise ValueError('首版 SD 数据使用 UTF-8 CSV 或 TSV')
            check_data(path);add(path,'dataset')
        for path in models:
            check_model(Path(path));rid=add(path,'model')
            if sid:
                next(x for x in resources if x['id']==rid)['scaler_id']=sid
        if not resources or len(resources)>128:raise ValueError('资源数量必须为 1–128')
        raw=json.dumps({'format':'fluxscope.sd.v1','resources':resources},ensure_ascii=False,indent=2)
        if len(raw.encode())>64*1024:raise ValueError('资源目录过大')
        (root/'manifest.json').write_text(raw,encoding='utf-8')
        (stage/'README.txt').write_text('将 fluxscope 文件夹复制到 SD 卡根目录。2GB 卡使用 FAT16 或 FAT32。不要复制外层文件夹。\n预测后可点“保存结果到 SD 卡”；取卡前点“弹出 SD 卡”。\n',encoding='utf-8')
        os.rename(stage,output)
        return resources
    finally:
        if stage.exists():shutil.rmtree(stage)
def main():
    p=argparse.ArgumentParser(description='准备 FluxScope SD 资源；原文件保留')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--data',type=Path,action='append',default=[])
    p.add_argument('--model',type=Path,action='append',default=[])
    p.add_argument('--scaler',type=Path)
    p.add_argument('--kind',choices=['normalized','raw'],default='normalized')
    a=p.parse_args()
    try:items=prepare(a.output,a.data,a.model,a.scaler,a.kind)
    except (ValueError,OSError,csv.Error) as e:p.exit(1,str(e)+'\n')
    print('已准备',len(items),'项资源：',a.output/'fluxscope')
if __name__=='__main__':main()
