"""Rasterize the project's local vector registry for native image/tabBar assets.
Build-only: use an independent Playwright environment; no runtime dependency.
"""
import base64,hashlib,json,os
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
registry=json.loads((ROOT/'scripts/icon-definitions.json').read_text(encoding='utf-8'))
out=ROOT/'src/assets/icons';out.mkdir(parents=True,exist_ok=True)
palette={'normal':'#335c77','active':'#1e5d8b','white':'#ffffff','danger':'#a12222'}
variants={name:['normal'] for name in registry['symbols']}
for name in ['device','folder','list','key','grid']:variants[name].append('active')
for name in ['device','link','key']:variants[name].append('white')
variants['stop'].append('danger')
records=[]
with sync_playwright() as p:
    browser=p.chromium.launch(channel=os.environ.get('MINI_BROWSER_CHANNEL','chrome'))
    page=browser.new_page(viewport={'width':81,'height':81},device_scale_factor=1)
    for name,tones in variants.items():
        for tone in tones:
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="81" height="81" viewBox="0 0 24 24" fill="none" stroke="{palette[tone]}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{registry["symbols"][name]}</svg>'
            uri='data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode()
            page.set_content(f'<style>html,body{{margin:0;width:81px;height:81px;background:transparent}}img{{display:block;width:81px;height:81px}}</style><img src="{uri}">')
            page.locator('img').screenshot(path=str(out/f'{name}-{tone}.png'),omit_background=True)
            raw=(out/f'{name}-{tone}.png').read_bytes()
            records.append({'file':f'{name}-{tone}.png','sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'width':81,'height':81})
    browser.close()
(ROOT/'scripts/icon-assets.json').write_text(json.dumps({'source':'icon-definitions.json','records':records},indent=2)+'\n',encoding='utf-8')
print(json.dumps({'assets':len(records),'bytes':sum(x['bytes']for x in records)}))
