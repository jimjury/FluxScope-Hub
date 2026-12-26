"""Build the public offline documentation without dropping maintenance pages."""
import argparse
import html
from pathlib import Path
import posixpath
import re
import shutil
from urllib.parse import urlsplit, urlunsplit

import markdown

ROOT = Path(__file__).resolve().parents[1]
STYLE = 'body{font:16px/1.8 sans-serif;color:#173b30;max-width:1050px;margin:40px auto;padding:0 24px}img{max-width:100%;height:auto}table{border-collapse:collapse}td,th{padding:9px;border:1px solid #d5e2d8}pre{background:#f1f5f1;padding:16px;overflow:auto}a{color:#17694d}'


def offline_links(text, relative='USER_GUIDE_CN.md'):
    def replace(match):
        value = html.unescape(match.group(2))
        url = urlsplit(value)
        if not url.scheme and not url.netloc and url.path:
            local = posixpath.normpath(posixpath.join(posixpath.dirname(relative), url.path))
            if local.startswith('../'):
                repository_path = posixpath.normpath('docs/' + local)
                if not repository_path.startswith('../'):
                    value = urlunsplit(('https', 'github.com', '/jimjury/FluxScope-Hub/blob/main/' + repository_path, url.query, url.fragment))
            elif url.path.endswith('.md'):
                value = urlunsplit(('', '', url.path[:-3] + '.html', url.query, url.fragment))
        return match.group(1) + html.escape(value, quote=True) + match.group(3)
    return re.sub(r'(href=")([^"]*)(")', replace, text)


def build(output, docs=None):
    docs = Path(docs or ROOT / 'docs').resolve()
    output = Path(output).resolve()
    if output == docs or docs in output.parents or output in docs.parents:
        raise ValueError('Documentation source and output must not overlap')
    sources = sorted(docs.rglob('*'))
    for source in sources:
        if source.is_symlink() or not source.resolve().is_relative_to(docs):
            raise ValueError('Documentation sources must stay inside docs')
    if not (docs / 'USER_GUIDE_CN.md').is_file():
        raise ValueError('Missing USER_GUIDE_CN.md')
    output.mkdir(parents=True, exist_ok=True)
    for source in sources:
        target = output / source.relative_to(docs)
        if source.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if source.suffix.lower() != '.md':
            continue
        body = offline_links(markdown.markdown(source.read_text(encoding='utf-8'), extensions=['tables', 'fenced_code', 'toc']), source.relative_to(docs).as_posix())
        rendered = '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FluxScope 文档</title><style>' + STYLE + '</style><body>' + body + '</body></html>'
        target.with_suffix('.html').write_text(rendered, encoding='utf-8')
    guide = (output / 'USER_GUIDE_CN.html').read_text(encoding='utf-8')
    complete = (output / 'VALIDATION.json').is_file()
    appendix = '<h2>附录：自动化网页实际截图</h2><p>' + ('示例完整运行测试通过；非 ESP32 硬件测试。' if complete else '截图流程未全部通过，已有截图仅表示到达该步骤。') + '</p>'
    for shot in sorted((output / 'screenshots').glob('*.png')):
        appendix += '<figure><img src="screenshots/' + html.escape(shot.name, quote=True) + '" alt="实际网页截图"><figcaption>' + html.escape(shot.stem) + '</figcaption></figure>'
    (output / 'FluxScope_Manual_CN.html').write_text(guide.replace('</body>', appendix + '</body>'), encoding='utf-8')
    return output


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='guide-output')
    args = parser.parse_args()
    print(build(args.output))
