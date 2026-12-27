"""Single source for shared classification and task scope; --check never mutates files."""
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
COPIES={
    'runtime/site/ui-theme.css':['runtime/web/ui-theme.css'],
    'runtime/site/workbench-layout.css':['runtime/web/workbench-layout.css'],
    'runtime/site/workbench-refinement.css':['runtime/web/workbench-refinement.css'],
    'runtime/site/workbench-layout.js':['runtime/web/workbench-layout.js'],
    'runtime/site/canvas-axis.js':['runtime/web/canvas-axis.js'],
    'runtime/site/correlation-core.js':['runtime/web/correlation-core.js'],
    'runtime/site/correlation-ui.js':['runtime/web/correlation-ui.js'],
    'runtime/site/correlation-worker.js':['runtime/web/correlation-worker.js'],
    'runtime/site/record-identity.js':['runtime/web/record-identity.js'],
    'runtime/site/analysis-plot.js':['runtime/web/analysis-plot.js'],
    'runtime/browser/project-core.js':['runtime/site/project-core.js','runtime/web/project-core.js'],
    'runtime/site/project-browser.js':['runtime/web/project-browser.js'],
    'runtime/site/project-ui.js':['runtime/web/project-ui.js'],
    'runtime/site/project-ui.css':['runtime/web/project-ui.css'],
    'runtime/site/instrument-ui.js':['runtime/web/instrument-ui.js'],
    'runtime/site/recording-ui.js':['runtime/web/recording-ui.js'],
    'runtime/site/task-profiles.js':['runtime/web/task-profiles.js'],
    'runtime/site/offline-report.js':['runtime/web/offline-report.js'],
    'runtime/site/submission.js':['runtime/web/submission.js'],
    'runtime/browser/workflow-core.js':['runtime/site/workflow-core.js','runtime/web/workflow-core.js'],
    'runtime/browser/bridge.js':['runtime/site/bridge.js'],
    'runtime/browser/gru-worker.js':['runtime/site/gru-worker.js'],
    'runtime/site/workflow-ui.js':['runtime/web/workflow-ui.js'],
    'runtime/site/sd-client.js':['runtime/web/sd-client.js'],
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
    helpers=(ROOT/'runtime/site/workspace-ui.js').read_text(encoding='utf-8').split('/* Shared action helpers: end */',1)[0]
    helper_path=ROOT/'web/portal/action-icons.js'
    if check:
        if not helper_path.is_file() or helper_path.read_bytes()!=helpers.encode('utf-8'):raise ValueError('Shared action helpers differ')
    else:helper_path.write_bytes(helpers.encode('utf-8'))
    # Keep a small non-inline fallback in existing script entries under strict CSP.
    fallback=(ROOT/'runtime/browser/action-icons-fallback.js').read_text(encoding='utf-8')
    begin,end='/* Shared icon fallback: begin */','/* Shared icon fallback: end */'
    for name in ('resources','mobile-history','mobile','compute'):
        entry=ROOT/'web/portal'/(name+'.js');content=entry.read_text(encoding='utf-8')
        actual=content[content.index(begin):content.index(end)+len(end)]
        expected=begin+'\n'+fallback+end
        if check:
            if actual!=expected:raise ValueError('Portal fallback differs: '+name)
        else:entry.write_bytes(content.replace(actual,expected).encode('utf-8'))
    source=(ROOT/'runtime/site/style.css').read_text(encoding='utf-8')
    path=ROOT/'web/portal/portal.css';text=path.read_text(encoding='utf-8')
    for begin,end in [('/* Shared close controls: begin */','/* Shared close controls: end */'),('/* Approved shared controls: begin */','/* Approved shared controls: end */')]:
        fragment=source[source.index(begin):source.index(end)+len(end)]
        actual=text[text.index(begin):text.index(end)+len(end)]
        if check:
            if actual!=fragment:raise ValueError('Shared control styles differ: web/portal/portal.css')
        else:text=text.replace(actual,fragment)
    if not check:path.write_bytes(text.encode('utf-8'))
    # Recovery/OTA health must remain usable when the filesystem web slot fails.
    health=ROOT/'firmware/main/health.html';content=health.read_text(encoding='utf-8')
    labeled=source[source.index('/* Shared labeled icons: begin */'):source.index('/* Shared labeled icons: end */')+len('/* Shared labeled icons: end */')]
    for begin,end,payload in [('/* Embedded shared action helpers: begin */','/* Embedded shared action helpers: end */',helpers),('/* Embedded labeled icon styles: begin */','/* Embedded labeled icon styles: end */',labeled)]:
        actual=content[content.index(begin):content.index(end)+len(end)]
        expected=begin+'\n'+payload+'\n'+end
        if check:
            if actual!=expected:raise ValueError('Embedded health helpers differ')
        else:content=content.replace(actual,expected)
    for begin,end,payload in [
        ('/* Embedded device design: begin */','/* Embedded device design: end */',(ROOT/'web/portal/device-design.css').read_text(encoding='utf-8')+'\n'+(ROOT/'web/portal/device-adapter.css').read_text(encoding='utf-8')),
        ('/* Embedded device shell: begin */','/* Embedded device shell: end */',(ROOT/'web/portal/device-shell.js').read_text(encoding='utf-8')),
    ]:
        actual=content[content.index(begin):content.index(end)+len(end)]
        expected=begin+'\n'+payload+'\n'+end
        if check:
            if actual!=expected:raise ValueError('Embedded health design differs: '+begin)
        else:content=content.replace(actual,expected)
    if not check:health.write_bytes(content.encode('utf-8'))


if __name__=='__main__':
    sync('--check' in sys.argv)
    print('PASS: shared resource UI sources and copies')
