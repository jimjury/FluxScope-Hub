"""Merge registered resources into a new SD folder, preserving inputs byte for byte.

The card/source folders are read only. Copy the resulting fluxscope folder to the
card yourself, merging folders; existing results are never generated or removed.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path, PurePosixPath

from sd_catalogs import write_catalogs


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for part in iter(lambda:f.read(1024*1024),b''):h.update(part)
    return h.hexdigest()


def inside(root,relative):
    p=PurePosixPath(relative)
    if p.is_absolute() or '..' in p.parts or '\\' in relative:
        raise ValueError('Invalid resource path')
    result=(root/relative).resolve()
    if root.resolve() not in result.parents:
        raise ValueError('Resource leaves the source folder')
    return result


def merge(sources,output):
    output=Path(output).resolve()
    if output.exists():raise ValueError('Use a new output folder')
    registered={};locations={};paths={}
    for source in sources:
        root=Path(source).resolve()
        if root==output or root in output.parents:raise ValueError('Output must be outside source folders')
        manifest=root/'manifest.json'
        if not manifest.is_file():manifest=root/'manifest-soh-addition.json'
        value=json.loads(manifest.read_text(encoding='utf-8-sig'))
        if value.get('format')!='fluxscope.sd.v1':raise ValueError('Unsupported manifest')
        pages=[value]
        for item in value.get('catalogs',[]):
            path=inside(root,item['path'])
            if path.stat().st_size!=item['bytes'] or digest(path)!=item['sha256']:raise ValueError('Catalog size or hash mismatch')
            page=json.loads(path.read_text(encoding='utf-8-sig'))
            if page.get('format')!='fluxscope.sd.v1' or page.get('catalogs'):raise ValueError('Invalid catalog page')
            pages.append(page)
        for page in pages:
            for item in page['resources']:
                path=inside(root,item['path']);rid=item['id'];key=item['path'].casefold()
                if not path.is_file() or path.stat().st_size!=item['bytes'] or digest(path)!=item['sha256']:raise ValueError('Resource size or hash mismatch')
                if rid in registered and registered[rid]!=item:raise ValueError('Conflicting resource ID')
                if key in paths and paths[key]!=rid:raise ValueError('Conflicting resource path')
                registered[rid]=item;locations[rid]=path;paths[key]=rid
    if not registered:raise ValueError('No resources')
    output.mkdir(parents=True)
    for rid,item in registered.items():
        dest=inside(output,item['path']);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(locations[rid],dest)
        if digest(dest)!=item['sha256']:raise ValueError('Copy checksum mismatch')
    write_catalogs(output,registered.values())
    return {'resources':len(registered),'bytes':sum(p.stat().st_size for p in output.rglob('*') if p.is_file()),'output':str(output)}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('sources',nargs='+',type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args();print(json.dumps(merge(a.sources,a.output),ensure_ascii=False))
