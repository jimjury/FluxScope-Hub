"""Build a source-only publication tree; experimental assets remain local."""
import json
import shutil
from datetime import datetime
from app.storage import CODE_ROOT, ROOT, VERSION, write_json


def build():
    # Use a fresh directory so stale private assets cannot enter a release.
    stage = ROOT / 'publish' / ('FluxScope_source_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    stage.mkdir(parents=True)
    for folder in ['app', 'models', 'web', 'docs', 'AGENT', 'browser']:
        for source in (CODE_ROOT / folder).rglob('*'):
            if source.is_file() and not {'__pycache__', 'node_modules'}.intersection(source.parts):
                target = stage / source.relative_to(CODE_ROOT)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(source), str(target))
    (stage / 'tools').mkdir()
    shutil.copy2(str(CODE_ROOT / 'tools/export_browser_model.py'), str(stage / 'tools/export_browser_model.py'))
    for name in ['README.md', 'main.py', 'START.cmd', 'requirements.txt', 'requirements-serial.txt', 'AGENTS.md']:
        if (CODE_ROOT/name).is_file():
            shutil.copy2(str(CODE_ROOT / name), str(stage / name))
    if not (stage/'README.md').exists():
        (stage/'README.md').write_text('FluxScope source edition\n\nInstall requirements.txt in your chosen Python environment, then run `python main.py serve`. Experimental resources must be imported separately.\n',encoding='utf-8')
    if not (stage/'START.cmd').exists():
        (stage/'START.cmd').write_text('@echo off\ncd /d "%~dp0"\npython main.py serve\n',encoding='utf-8')
    empty = {'version': VERSION, 'edition': 'browser-and-local-source', 'models': [], 'weights': [], 'datasets': []}
    write_json(stage / 'config/catalog.json', empty)
    site = stage / 'site'
    site.mkdir()
    for source in (CODE_ROOT / 'browser').glob('*.js'):
        shutil.copy2(str(source), str(site / source.name))
    html = (CODE_ROOT / 'web/index.html').read_text(encoding='utf-8')
    html = html.replace('href="/favicon.svg"', 'href="./favicon.svg"').replace('href="/style.css"', 'href="./style.css"')
    html = html.replace('src="/workspace-ui.js"', 'src="./workspace-ui.js"')
    for name in ['ui-theme.css','workbench-layout.css','workbench-refinement.css','workbench-layout.js','canvas-axis.js','correlation-core.js','correlation-ui.js','correlation-worker.js','resource-catalog.js','experiment-contract.js','task-context.js','task-profiles.js','task-profiles.css','experiment-tools.js','experiment-tools.css','workflow-core.js','offline-report.js','workflow-ui.js','sd-client.js','submission.js']:
        html=html.replace('/'+name,'./'+name)
    html=html.replace('src="/app.js"','src="./app.js"')
    html=html.replace('<script defer src="./experiment-contract.js">','<script defer src="./bridge.js"></script><script defer src="./experiment-contract.js">')
    (site / 'index.html').write_text(html, encoding='utf-8')
    for name in ['style.css', 'app.js', 'workspace-ui.js', 'favicon.svg','task-profiles.js','task-profiles.css','experiment-tools.js','experiment-tools.css','workflow-core.js','offline-report.js','workflow-ui.js','sd-client.js','submission.js']:
        shutil.copy2(str(CODE_ROOT / 'web' / name), str(site / name))
    if (CODE_ROOT / 'site/demo').is_dir():
        shutil.copytree(str(CODE_ROOT / 'site/demo'), str(site / 'demo'))
    for name in ['parquet-worker.js', 'parquet-licenses.txt']:
        if (CODE_ROOT / 'site' / name).is_file():
            shutil.copy2(str(CODE_ROOT / 'site' / name), str(site / name))
    write_json(site / 'catalog.json', empty)
    (site / '.nojekyll').write_text('', encoding='utf-8')
    assert not (stage / 'library').exists()
    result = {'stage': str(stage), 'weights': 0, 'datasets': 0,
              'files': sum(p.is_file() for p in stage.rglob('*')),
              'bytes': sum(p.stat().st_size for p in stage.rglob('*') if p.is_file())}
    write_json(ROOT / 'reports/PUBLICATION_BUILD.json', result)
    print(json.dumps(result))
    return stage
