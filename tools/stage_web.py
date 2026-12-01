from pathlib import Path
import shutil
root=Path(__file__).resolve().parents[1];out=root/'firmware/web_image'
if out.exists():shutil.rmtree(out)
shutil.copytree(root/'web/portal',out)
shutil.copytree(root/'runtime/site',out/'fluxscope',ignore=shutil.ignore_patterns('__pycache__','.nojekyll'))
print('Board web bundle bytes:',sum(p.stat().st_size for p in out.rglob('*') if p.is_file()))
