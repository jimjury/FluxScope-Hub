"""Functional UI copy gate; technical labels and actual operational help remain allowed."""
from pathlib import Path
from html.parser import HTMLParser
import re

ROOT=Path(__file__).resolve().parents[1]
DECORATIVE_CLASS=re.compile(r'(^|[\s_-])(eyebrow|overline|kicker|guide[-_]number|decorative[-_]text)([\s_-]|$)',re.I)
DECORATIVE_COPY=re.compile(r'\b(?:INFERENCE OBSERVATORY|WORKSPACE\s*/\s*01|FROM OBSERVATION TO PREDICTION|READY TO OBSERVE|LIVE SIGNAL|CRYSTAL READOUT|INCOMING OBSERVATIONS|EXECUTION PROFILE|INPUT STREAM|INFERENCE ENGINE|LIVE OUTPUT|MODEL OUTPUT|WORKER RSS|PRIVATE SERVER|RESOURCE CENTER|BROWSER EDITION|CLOUD EDITION|Observe the process\. Understand the prediction\.)\b',re.I)
class CopyParser(HTMLParser):
    def __init__(self,path):
        super().__init__();self.path=path;self.errors=[];self.skip=0;self.script=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if DECORATIVE_CLASS.search(attrs.get('class','')):self.errors.append(f'{self.path}:{self.getpos()[0]} decorative class {attrs.get("class")}')
        if tag in ('script','style'):self.skip+=1
        if tag=='script':self.script=True
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.skip=max(0,self.skip-1)
        if tag=='script':self.script=False
    def handle_data(self,data):
        if (not self.skip or self.script) and DECORATIVE_COPY.search(data):self.errors.append(f'{self.path}:{self.getpos()[0]} {data.strip()}')
def main():
    pages=[*ROOT.glob('web/portal/*.html'),*ROOT.glob('runtime/site/*.html'),*ROOT.glob('runtime/web/*.html'),*ROOT.glob('firmware/main/*.html'),*ROOT.glob('cloud/*.html')]
    errors=[]
    for path in pages:
        p=CopyParser(path.relative_to(ROOT));p.feed(path.read_text(encoding='utf-8'));errors.extend(p.errors)
    # UI modules are discovered rather than restricting dynamic checks to two app.js files.
    # Workers and bundled bridges contain model/protocol terms, not page copy.
    scripts=sorted(p for base in ('web/portal','runtime/site','runtime/web','cloud','firmware/main')
                   for p in (ROOT/base).glob('*.js')
                   if not (p.name.endswith('-worker.js') or p.name=='bridge.js'))
    for path in scripts:
        text=path.read_text(encoding='utf-8')
        visible_source='\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('//'))
        match=DECORATIVE_COPY.search(visible_source)
        if match:errors.append(f'{path.relative_to(ROOT)} dynamic decorative copy: {match.group()}')
        if re.search(r"querySelector\(['\"]small['\"]\)\.textContent\s*=\s*sub\b",text):errors.append(f'{path.relative_to(ROOT)} duplicate status subtitle')
    for path in (ROOT/'desktop').glob('*.py'):
        # Inspect visible label literals, not protocol names or internal identifiers.
        for match in re.finditer(r'\btext\s*=\s*([\'"])(.*?)\1',path.read_text(encoding='utf-8')):
            if DECORATIVE_COPY.search(match.group(2)):errors.append(f'{path.relative_to(ROOT)} decorative label: {match.group(2)}')
    assert not errors,'\n'.join(errors)
    # Explicit user-requested removals: reject recurrence in static and dynamic copy.
    removed=('电脑直连云端（电脑有网时更快）','当前电脑浏览器中的','专业模式首次需运行电脑端 START.cmd。','不必上传文件。用模拟数据查看原始曲线，或运行示例模型对照真值。')
    for path in pages:
        source=path.read_text(encoding='utf-8')
        assert not any(copy in source for copy in removed),str(path)
    for edition in ('site','web'):
        source=(ROOT/'runtime'/edition/'app.js').read_text(encoding='utf-8')
        assert "'当前预测 · '" not in source and "total+' 个模型输入'" not in source,edition
        # Keep actual input mapping and prediction identity available.
        assert 'mainChart' in source and "main.label+' 的预测轨迹'" in source
        assert 'featureMapping' in source and 'featureCharts' in source
    sd=(ROOT/'runtime/site/sd-resources.js').read_text(encoding='utf-8')
    assert not any(copy in sd for copy in ('browser_note','sdHint','sdAvailability','sdSelection','请选择需要加载的数据和模型。','选择资源并加载到当前浏览器'))
    assert 'sdStatus' in sd and 'sdRemount' in sd and 'sdModelType' in sd
    network=(ROOT/'web/portal/network.html').read_text(encoding='utf-8')
    auth=(ROOT/'web/portal/campus.js').read_text(encoding='utf-8')
    assert not any(copy in network+auth for copy in ('学校','校园'))
    assert '网络认证' in network and '10 分钟' in network and '网络管理员' in network
    required={'web/portal/index.html','web/portal/network.html','web/portal/resources.html','web/portal/compute.html','web/portal/pc.html',
              'runtime/site/index.html','runtime/web/index.html','firmware/main/health.html','cloud/index.html'}
    actual={p.relative_to(ROOT).as_posix() for p in pages}
    assert required<=actual,'missing UI page(s): '+', '.join(sorted(required-actual))
    required_scripts={'runtime/site/app.js','runtime/web/app.js','web/portal/compute.js','web/portal/resources.js','web/portal/pc.js','web/portal/portal.js'}
    assert required_scripts<={p.relative_to(ROOT).as_posix() for p in scripts},'missing required UI scripts'
    # Mutation-style checks ensure static, CSS-class and inline-script detection stay active.
    for bad in ('<h1>LIVE SIGNAL</h1>', '<span class="eyebrow">x</span>', '<script>const label="LIVE OUTPUT";</script>'):
        parser=CopyParser('self-test');parser.feed(bad);assert parser.errors,bad
    parser=CopyParser('self-test');parser.feed('<p>CPU · RMSE · USB · 失败：HUB_TIMEOUT</p>');assert not parser.errors
    print(f'PASS: functional UI copy contract, {len(pages)} HTML pages, {len(scripts)} UI scripts and desktop labels')
if __name__=='__main__':main()
