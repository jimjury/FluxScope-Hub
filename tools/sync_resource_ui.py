"""Single source for shared classification and task scope; --check never mutates files."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
COPIES={
    'runtime/browser/resource-catalog.js':['runtime/site/resource-catalog.js','runtime/web/resource-catalog.js','web/portal/resource-catalog.js'],
    'runtime/site/task-context.js':['runtime/web/task-context.js','runtime/browser/task-context.js'],
    'runtime/site/app.js':['runtime/web/app.js'],
    'runtime/site/style.css':['runtime/web/style.css'],
    'runtime/site/workspace-ui.js':['runtime/web/workspace-ui.js'],
    'runtime/site/experiment-tools.js':['runtime/web/experiment-tools.js'],
    'runtime/site/experiment-tools.css':['runtime/web/experiment-tools.css'],
}

def sync(check=False):
    for source,targets in COPIES.items():
        raw=(ROOT/source).read_bytes()
        for target in targets:
            path=ROOT/target
            if check:
                if not path.is_file() or path.read_bytes()!=raw:raise ValueError('Shared UI differs: '+target)
            else:path.write_bytes(raw)
    begin='/* Shared close controls: begin */';end='/* Shared close controls: end */'
    source=(ROOT/'runtime/site/style.css').read_text(encoding='utf-8')
    fragment=source[source.index(begin):source.index(end)+len(end)]
    path=ROOT/'web/portal/portal.css';text=path.read_text(encoding='utf-8')
    actual=text[text.index(begin):text.index(end)+len(end)]
    if check:
        if actual!=fragment:raise ValueError('Shared close control styles differ: web/portal/portal.css')
    else:path.write_bytes(text.replace(actual,fragment).encode('utf-8'))

if __name__=='__main__':
    sync('--check' in sys.argv)
    print('PASS: shared resource UI sources and copies')
