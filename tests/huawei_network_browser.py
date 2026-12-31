"""Android-shaped browser contract; synthetic device API, no hardware or cloud."""
import json,mimetypes,os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/huawei-network-browser';OUT.mkdir(parents=True,exist_ok=True)
with sync_playwright() as p:
    channel=os.environ.get('HUAWEI_BROWSER_CHANNEL')
    browser=p.chromium.launch(**({'channel':channel} if channel else {}))
    page=browser.new_page(viewport={'width':375,'height':812},is_mobile=True,has_touch=True,user_agent='Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 Chrome/159.0 Mobile Safari/537.36')
    errors=[];saves=[];transfers=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    def route(r):
        path=urlsplit(r.request.url).path
        if path.startswith('/api/blobs/') or path=='/api/jobs':transfers.append(path)
        if path=='/api/device/status':return r.fulfill(json=dict(version='1.2.3',build_sha='a'*40,usb_profile='rndis',wifi=True,cloud=True,cloud_url='https://192.0.2.10:8766',private_ca=True,device_id='SYNTHETIC-ANDROID-CLIENT'))
        if path=='/api/cloud/connect':saves.append(r.request.post_data_json);return r.fulfill(json={'ok':True})
        if path=='/api/hub/resources':return r.fulfill(json={'counts':dict(datasets=1,models=1,weights=1)})
        if path.startswith('/api/'):return r.fulfill(json={})
        file=ROOT/'web/portal'/path.lstrip('/')
        if file.is_file():return r.fulfill(body=file.read_bytes(),content_type=mimetypes.guess_type(file.name)[0] or 'application/octet-stream')
        return r.fulfill(status=404,body='not found')
    page.route('**/*',route);page.goto('http://192.168.10.1/network.html')
    page.get_by_text('导入华为云连接配置 / CA 证书',exact=True).click()
    page.locator('#clearCa').check()
    profile=dict(protocol=1,url='https://192.0.2.10:8766',token='a'*40,ca_pem='-----BEGIN CERTIFICATE-----\nSYNTHETIC-UI-ONLY\n-----END CERTIFICATE-----')
    page.locator('#profileFile').set_input_files(dict(name='synthetic-profile.json',mimeType='application/json',buffer=json.dumps(profile).encode()))
    expect(page.locator('#url')).to_have_value(profile['url']);expect(page.locator('#token')).to_have_value(profile['token'])
    expect(page.locator('#clearCa')).not_to_be_checked();expect(page.locator('#caPem')).to_have_value(profile['ca_pem'])
    for width in (320,375,680,768,1024,1440):
        page.set_viewport_size({'width':width,'height':900})
        geometry=page.locator('#caPem').evaluate("e=>{const r=e.getBoundingClientRect(),p=e.closest('article').getBoundingClientRect();return {font:parseFloat(getComputedStyle(e).fontSize),inside:r.left>=p.left&&r.right<=p.right,overflow:document.documentElement.scrollWidth>innerWidth+1}}")
        assert geometry['font']>=16 and geometry['inside'] and not geometry['overflow'],(width,geometry)
        assert page.locator('#clearCa').evaluate('e=>e.getBoundingClientRect().width<=24')
        assert page.locator('.ca-profile>summary').evaluate('e=>e.getBoundingClientRect().height>=48')
    page.set_viewport_size({'width':375,'height':812});page.screenshot(path=str(OUT/'android-ca-profile.png'),full_page=True)
    page.locator('#save').click();expect(page.locator('#token')).to_have_value('')
    assert saves[-1]['ca_pem']==profile['ca_pem'] and saves[-1]['token']==profile['token']
    page.locator('#clearCa').check();page.locator('#save').click();page.wait_for_function('document.querySelector("#save").disabled===false')
    assert saves[-1]['ca_pem']==''
    page.locator('#test').click();expect(page.locator('#cloudSummary')).to_contain_text('数据 1')
    assert not transfers and not errors,(transfers,errors)
    browser.close()
print('PASS: synthetic Android profile import, CA retain/clear, six-width geometry, save and explicit catalog test; no blob download or inference')
