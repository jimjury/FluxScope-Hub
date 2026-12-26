"""Generate PE metadata from the same component version and build SHA as the GUI."""
from pathlib import Path
import argparse
import os
import re


def write(component,revision=None):
    root=Path(__file__).resolve().parents[1]
    if component not in ('manager','pc','flasher'):raise ValueError('COMPONENT')
    version=(root/'desktop/versions'/component).read_text(encoding='ascii').strip()
    revision=revision or os.environ.get('GITHUB_SHA','development')
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version) or not re.fullmatch('[a-f0-9]{40}|development',revision):raise ValueError('BUILD_IDENTITY')
    numbers=tuple(map(int,version.split('.')))+(0,)
    body=f"""VSVersionInfo(ffi=FixedFileInfo(filevers={numbers!r},prodvers={numbers!r},mask=0x3f,flags=0x8,OS=0x40004,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[StringStruct('ProductName','FluxScope {component}'),StringStruct('ProductVersion','{version}'),StringStruct('FileVersion','{version}'),StringStruct('PrivateBuild','{revision}')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])"""
    path=root/'build'/(component+'-version.txt');path.parent.mkdir(parents=True,exist_ok=True);path.write_text(body,encoding='utf-8')
    return path


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('component');args=parser.parse_args();print(write(args.component))
