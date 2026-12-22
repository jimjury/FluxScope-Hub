"""Single source for shared classification and task scope; --check never mutates files."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
COPIES={
    'runtime/browser/resource-catalog.js':['runtime/site/resource-catalog.js','runtime/web/resource-catalog.js','web/portal/resource-catalog.js'],
    'runtime/site/task-context.js':['runtime/web/task-context.js','runtime/browser/task-context.js'],
}

def sync(check=False):
    for source,targets in COPIES.items():
        raw=(ROOT/source).read_bytes()
        for target in targets:
            path=ROOT/target
            if check:
                if not path.is_file() or path.read_bytes()!=raw:raise ValueError('Shared UI differs: '+target)
            else:path.write_bytes(raw)

if __name__=='__main__':
    sync('--check' in sys.argv)
    print('PASS: shared resource UI sources and copies')
