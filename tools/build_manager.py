"""Build only the controller into an EXE. No datasets, weights or private files."""
from pathlib import Path
import argparse
import hashlib
import os
import struct
import subprocess
import sys
from windows_version import write as version_file

ROOT=Path(__file__).resolve().parents[1]


def icon():
    path=ROOT/'tools/assets/manager.ico';path.parent.mkdir(exist_ok=True)
    size=64;pixels=bytearray()
    for y in range(size-1,-1,-1):
        for x in range(size):
            inside=4<=x<60 and 4<=y<60
            color=(22,57,70,255) if inside else (0,0,0,0)
            segments=[((13,43),(24,43)),((24,43),(33,20)),((33,20),(42,36)),((42,36),(53,36))]
            for (ax,ay),(bx,by) in segments:
                t=max(0,min(1,((x-ax)*(bx-ax)+(y-ay)*(by-ay))/((bx-ax)**2+(by-ay)**2)))
                if (x-ax-t*(bx-ax))**2+(y-ay-t*(by-ay))**2<=2.2**2:color=(94,227,207,255)
            r,g,b,a=color;pixels.extend((b,g,r,a))
    dib=struct.pack('<IIIHHIIIIII',40,size,size*2,1,32,0,len(pixels),0,0,0,0)+pixels+bytes(size*size//8)
    path.write_bytes(struct.pack('<HHH',0,1,1)+struct.pack('<BBBBHHII',size,size,0,0,1,32,len(dib),22)+dib)
    return path


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output-dir',type=Path,default=ROOT);options=parser.parse_args()
    output=options.output_dir.resolve();output.mkdir(parents=True,exist_ok=True)
    asset=icon()
    args=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onefile','--windowed',
          '--name','FluxScope-Manager','--icon',str(asset),'--paths',str(ROOT/'desktop'),'--paths',str(ROOT/'tools'),'--paths',str(ROOT/'runtime'),'--version-file',str(version_file('manager')),
          '--add-data',str(asset)+';assets','--distpath',str(output),
          '--workpath',str(ROOT/'build/manager'),'--specpath',str(ROOT/'build'),
          str(ROOT/'desktop/manager.py')]
    # Resolve native DLLs only from this interpreter and Windows, never from
    # unrelated applications (e.g. tools on the desktop session's PATH).
    base=Path(sys.base_prefix);windows=Path(os.environ.get('SystemRoot','C:/Windows'))
    env=dict(os.environ)
    env['PATH']=os.pathsep.join(str(p) for p in [Path(sys.executable).parent,base,base/'Library/bin',base/'DLLs',windows/'System32',windows])
    env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
    subprocess.run(args,cwd=ROOT,env=env,check=True,timeout=300)
    path=output/'FluxScope-Manager.exe'
    (ROOT/'reports/manager-exe.sha256').write_text(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.name+'\n',encoding='ascii')
    print('Built:',path.name,'Bytes:',path.stat().st_size)


if __name__=='__main__':main()
