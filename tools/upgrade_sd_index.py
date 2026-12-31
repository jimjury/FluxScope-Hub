"""Create an index-only ZIP for one verified SD resource tree; never modify the source."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from merge_sd_pack import digest, inside
from sd_catalogs import write_catalogs


def package(source, output):
    source,output=Path(source).resolve(),Path(output).resolve()
    if output.exists() or source==output or source in output.parents:
        raise ValueError('Use a new ZIP path outside the card source')
    manifest=source/'manifest.json'
    root=json.loads(manifest.read_text(encoding='utf-8-sig'))
    if root.get('format')!='fluxscope.sd.v1':raise ValueError('Unsupported SD manifest')
    resources={}
    pages=[root]
    for p in root.get('catalogs',[]):
        path=inside(source,p['path'])
        if path.stat().st_size!=p['bytes'] or digest(path)!=p['sha256']:raise ValueError('Catalog checksum mismatch')
        page=json.loads(path.read_text(encoding='utf-8-sig'))
        if page.get('format')!='fluxscope.sd.v1' or page.get('catalogs'):raise ValueError('Invalid SD page')
        pages.append(page)
    paths={}
    for page in pages:
        for row in page['resources']:
            path=inside(source,row['path']);key=row['path'].casefold()
            if row['id'] in resources and resources[row['id']]!=row:raise ValueError('Conflicting resource IDs')
            if key in paths and paths[key]!=row['id']:raise ValueError('Conflicting resource paths')
            resources[row['id']]=row;paths[key]=row['id']
    for row in resources.values():
        path=inside(source,row['path'])
        if not path.is_file() or path.stat().st_size!=row['bytes'] or digest(path)!=row['sha256']:raise ValueError('Source resource changed')
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='flux-sd-index-') as tmp:
        folder=Path(tmp)/'fluxscope';folder.mkdir()
        index=write_catalogs(folder,resources.values(),root.get('browser_note',''))
        with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED) as archive:
            for p in sorted(folder.rglob('*')):
                if p.is_file():archive.write(p,p.relative_to(folder.parent).as_posix())
            archive.writestr('使用说明.txt','此补丁只适用于生成它的同一套SD资源。先备份卡上的manifest.json和catalogs，再解压合并fluxscope到卡根目录。不要删除数据、权重和results。若卡内自行增删过资源，请用当前卡目录重新生成补丁。安全弹出电脑SD卡后插回设备，已弹卡时点击重新识别。\n')
        with zipfile.ZipFile(output) as archive:
            if archive.testzip():raise ValueError('ZIP verification failed')
    return {'resources':len(resources),'catalogs':len(index),'bytes':output.stat().st_size,'sha256':digest(output),'source_manifest_sha256':digest(manifest),'source_unchanged':True,'output':str(output)}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    print(json.dumps(package(a.source,a.output),ensure_ascii=False))
