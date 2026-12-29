"""Inline only the board's same-directory classic deferred entry assets.

Keep each script's own Script boundary, source bytes, strictness and order.
Workers and on-demand files remain normal assets. HTML/APIs retain their original
cache and authorization policy; no asset is fetched speculatively.
"""
from pathlib import Path
import re

SCRIPT=re.compile(r'<script defer src="\./([^"/?]+\.js)"></script>')
STYLE=re.compile(r'<link rel="stylesheet" href="\./([^"/?]+\.css)">')

def inline_entry(directory):
    directory=Path(directory)
    entry=directory/'index.html'
    text=entry.read_text(encoding='utf-8')
    scripts=[]
    def script(match):
        name=match.group(1)
        source=(directory/name).read_text(encoding='utf-8')
        if 'import.meta' in source:raise ValueError('Unexpected module entry: '+name)
        # HTML parser raw-text termination must be escaped in JS string literals.
        if 'document.currentScript' in source or re.search(r'</script',source,re.I):
            # Preserve URL-sensitive and raw-text sources as separate classic
            # scripts, at exactly their position in the original sequence.
            scripts.append('<script src="./'+name+'"></script>')
            return ''
        scripts.append('<script data-entry-source="'+name+'">\n'+source+'\n</script>')
        return ''
    def style(match):
        name=match.group(1);source=(directory/name).read_text(encoding='utf-8')
        if re.search(r'</style',source,re.I):raise ValueError('Unsafe style close: '+name)
        return '<style data-entry-source="'+name+'">\n'+source+'\n</style>'
    text=STYLE.sub(style,text)
    text=SCRIPT.sub(script,text)
    if not scripts:raise ValueError('No deferred entry scripts found')
    if text.count('</body>')!=1:raise ValueError('Unexpected entry body')
    # All original nodes exist before startup, and DOMContentLoaded still follows
    # every original script, as it did for the previous deferred script sequence.
    text=text.replace('</body>','\n'+'\n'.join(scripts)+'\n</body>')
    entry.write_text(text,encoding='utf-8')
    return len(scripts)
