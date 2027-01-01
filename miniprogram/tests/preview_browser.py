"""Browser approximation of shared WXML/Page code; NOT WeChat/Android acceptance."""
import json, os, hashlib, re
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT=Path(os.environ.get('MINI_EVIDENCE',str(Path(__file__).parents[1]/'artifacts')));OUT.mkdir(parents=True,exist_ok=True)
records=[]
def record(name,actual): records.append({'test':name,'status':'pass','actual':actual})
with sync_playwright() as p:
    browser=p.chromium.launch(channel=os.environ.get('MINI_BROWSER_CHANNEL','chrome'))
    page=browser.new_page(viewport={'width':375,'height':900},device_scale_factor=1)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto('http://127.0.0.1:8819');page.get_by_role('button',name='授权',exact=True).click()
    page.get_by_role('button',name='进入演示',exact=True).click();page.get_by_role('button',name='取消',exact=True).click()
    assert page.evaluate('preview.app.demo') is False
    page.get_by_role('button',name='进入演示',exact=True).click();page.get_by_role('button',name='确认',exact=True).click()
    assert page.evaluate('preview.app.demo') is True
    assert page.evaluate('preview.app.client.snapshot().resourceReady && preview.app.client.snapshot().computeReady')
    record('PREVIEW-demo-ready-without-real-network',{'resource':True,'compute':True})
    page.get_by_role('button',name='识别服务器',exact=True).click();page.get_by_text('服务器已识别，请核对归属后授权',exact=True).wait_for()
    page.get_by_label('管理器邀请码').fill('i'*32)
    page.get_by_role('button',name='申请配对',exact=True).click();page.get_by_role('button',name='确认',exact=True).click()
    page.get_by_text('已申请，请在管理器批准后检查',exact=True).wait_for()
    page.get_by_role('button',name='检查批准',exact=True).click();page.get_by_text('配对已批准，授权已载入',exact=True).wait_for()
    record('PREVIEW-01 mode cancel/confirm, server, pair, claim',{'demo':True,'resource':True,'compute':True})
    page.get_by_role('button',name='资源',exact=True).click();page.get_by_role('button',name='查询',exact=True).click();page.get_by_text('目录已更新',exact=True).wait_for()
    cards=page.locator('.grid>.card');assert cards.count()==2
    before=cards.first.bounding_box()['height']
    page.get_by_role('button',name='列表',exact=True).click()
    assert page.get_by_role('button',name='列表',exact=True).get_attribute('aria-pressed') == 'true'
    after=page.locator('.list>.card').first.bounding_box()['height'];assert after<before
    page.get_by_role('button',name=re.compile('^查看资源详情：')).first.click();page.get_by_text('资源详情',exact=True).wait_for();assert 'demo-long' in page.locator('#modal-body').inner_text();page.get_by_role('button',name='知道了',exact=True).click()
    record('PREVIEW-02 actual card/list density and details',{'cardHeight':before,'listHeight':after,'sameCount':2})
    page.get_by_role('button',name='任务',exact=True).click();page.get_by_role('button',name='刷新',exact=True).click();page.get_by_text('任务目录已更新',exact=True).wait_for()
    assert page.get_by_role('button',name='终止任务',exact=True).first.is_disabled()
    page.get_by_role('button',name='终止任务',exact=True).nth(1).click();page.get_by_role('button',name='取消',exact=True).click()
    assert page.get_by_role('button',name='终止任务',exact=True).nth(1).is_enabled()
    page.get_by_role('button',name='终止任务',exact=True).nth(1).click();page.get_by_role('button',name='确认',exact=True).click()
    page.get_by_text('终止请求已提交，请刷新核对最终状态',exact=True).wait_for()
    assert page.get_by_role('button',name='终止任务',exact=True).nth(1).is_disabled()
    assert page.get_by_role('button',name='下一页',exact=True).is_disabled()
    record('PREVIEW-03 terminal/running cancellation and final page',{'completedDisabled':True,'cancelNoChange':True,'confirmedStopping':True,'endPageDisabled':True})
    page.get_by_role('button',name='刷新',exact=True).click();page.get_by_text('已停止',exact=True).wait_for()
    record('PREVIEW-cancel-final-state-refresh',{'stopped':True})
    page.get_by_role('button',name='设备',exact=True).click();page.get_by_role('button',name='连接设备',exact=True).click();page.get_by_text('设备已识别，请登录',exact=True).wait_for();page.get_by_label('设备访问密码',exact=True).fill('abc123');page.get_by_role('button',name='登录设备',exact=True).click();page.get_by_text('设备登录已验证',exact=True).wait_for()
    assert page.get_by_role('button',name='登录设备',exact=True).is_disabled()
    assert page.get_by_text('已登录 · 设备热点',exact=True).is_visible()
    record('PREVIEW-04 device login and dependent action',{'loggedIn':True,'loginDisabled':True})
    # Fault injection approximates a platform-default rule; it is not a real
    # WeChat stylesheet or native-runtime pass. Specific shared controls must
    # retain their own natural width, type and disabled feedback under it.
    page.add_style_tag(content='main button:not([size="mini"]){width:184px;margin:16px auto;font-size:18px;font-weight:700;line-height:2.5}')
    page.get_by_role('button',name='授权',exact=True).click()
    custom=page.get_by_role('button',name='识别服务器',exact=True)
    measure=custom.evaluate('(e)=>({width:e.getBoundingClientRect().width,font:getComputedStyle(e).fontSize,weight:getComputedStyle(e).fontWeight,background:getComputedStyle(e).backgroundColor})')
    assert measure['width']<180 and measure['font']=='16px' and measure['weight']=='400',measure
    assert measure['background']=='rgb(30, 93, 139)',measure
    page.get_by_role('button',name='设备',exact=True).click()
    disabled=page.get_by_role('button',name='登录设备',exact=True).evaluate('(e)=>({disabled:e.disabled,background:getComputedStyle(e).backgroundColor,color:getComputedStyle(e).color})')
    assert disabled=={'disabled':True,'background':'rgb(240, 243, 245)','color':'rgb(105, 121, 135)'},disabled
    measure['disabledState']=disabled
    record('PREVIEW-native-button-default-rule-injection',measure)
    for width in [320,375,680,768,1024,1440]:
        page.set_viewport_size({'width':width,'height':950})
        for name in ['设备','资源','任务','授权']:
            page.get_by_role('button',name=name,exact=True).click()
            geometry=page.evaluate('''() => ({width:innerWidth,scroll:document.documentElement.scrollWidth,
              controls:[...document.querySelectorAll('main button,main input,main select')].filter(e=>e.getBoundingClientRect().width>0).map(e=>{const target=e.tagName==='INPUT'?e.closest('.input-shell'):e;return {name:e.textContent||e.id,w:target.getBoundingClientRect().width,h:target.getBoundingClientRect().height};}),
              cards:[...document.querySelectorAll('main .card')].map(e=>({w:e.clientWidth,s:e.scrollWidth}))})''')
            assert geometry['scroll']<=width+1,(width,name,geometry)
            assert all(c['h']>=44 and c['w']>=44 for c in geometry['controls']),(width,name,geometry)
            assert all(c['s']<=c['w']+1 for c in geometry['cards']),(width,name,geometry)
            collisions=page.evaluate('''()=>[...document.querySelectorAll('main .actions,main .row,main .toolbar')].flatMap(g=>{const a=[...g.children].map(e=>e.getBoundingClientRect());return a.flatMap((r,i)=>a.slice(i+1).filter(s=>r.width&&s.width&&Math.min(r.right,s.right)>Math.max(r.left,s.left)+.5&&Math.min(r.bottom,s.bottom)>Math.max(r.top,s.top)+.5).map(()=>true));})''')
            assert not collisions,(width,name,'overlapping actions')
            alignments=page.evaluate('''()=>({inputs:[...document.querySelectorAll('main .input-shell')].map(e=>{const a=e.getBoundingClientRect(),b=e.querySelector('input').getBoundingClientRect();return Math.abs((a.top+a.bottom-b.top-b.bottom)/2)}),labels:[...document.querySelectorAll('main .button-label')].map(e=>{const a=e.parentElement.getBoundingClientRect(),b=e.getBoundingClientRect();return Math.abs((a.top+a.bottom-b.top-b.bottom)/2)}),icons:[...document.querySelectorAll('main .action-icon')].map(e=>({ok:e.complete&&e.naturalWidth===81,w:e.getBoundingClientRect().width,h:e.getBoundingClientRect().height}))})''')
            assert all(x<=1 for x in alignments['inputs']+alignments['labels']),(width,name,alignments)
            page.wait_for_function("[...document.querySelectorAll('main .action-icon')].every(i=>i.complete && i.naturalWidth===81)")
            assert all(i['w']==16 and i['h']==16 for i in alignments['icons']),(width,name,alignments)
            geometry['alignment']=alignments
            record(f'PREVIEW-GEOMETRY-{width}-{name}',geometry)
            page.screenshot(path=str(OUT/f'{width}-{name}.png'),full_page=True)
    # Browser CSS zoom is supplementary; not the OS/WeChat font scale test.
    page.set_viewport_size({'width':1440,'height':950});page.evaluate("document.body.style.zoom='2'")
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    record('PREVIEW-200-percent-browser-zoom',{'noDocumentOverflow':True})
    page.screenshot(path=str(OUT/'zoom200.png'),full_page=True)
    assert not errors,errors
    record('PREVIEW-console',{'pageErrors':errors})
    touch=browser.new_page(viewport={'width':375,'height':900},has_touch=True,is_mobile=True)
    touch_errors=[];touch.on('pageerror',lambda e:touch_errors.append(str(e)))
    touch.goto('http://127.0.0.1:8819');touch.get_by_role('button',name='授权',exact=True).tap();touch.get_by_role('button',name='进入演示',exact=True).tap();touch.get_by_role('button',name='确认',exact=True).tap()
    touch.get_by_role('button',name='设备',exact=True).tap();touch.get_by_role('button',name='连接设备',exact=True).tap();touch.get_by_text('设备已识别，请登录',exact=True).wait_for();touch.screenshot(path=str(OUT/'touch375.png'),full_page=True)
    record('PREVIEW-touch-emulation',{'nativeAndroid':False,'tapNavigationAndDeviceProbe':True})
    touch.get_by_label('设备访问密码',exact=True).fill('abc123')
    touch.get_by_role('button',name='登录设备',exact=True).tap();touch.get_by_text('设备登录已验证',exact=True).wait_for()
    touch.get_by_role('button',name='刷新设备状态',exact=True).tap();touch.get_by_text('设备状态已更新',exact=True).wait_for()
    touch.get_by_role('button',name='断开',exact=True).tap();touch.get_by_role('button',name='取消',exact=True).tap()
    assert touch.get_by_text('已登录 · 设备热点',exact=True).is_visible()
    touch.get_by_role('button',name='断开',exact=True).tap();touch.get_by_role('button',name='确认',exact=True).tap()
    touch.get_by_text('设备已断开',exact=True).wait_for();assert touch.get_by_role('button',name='断开',exact=True).is_disabled()
    touch.get_by_role('button',name='任务',exact=True).tap();touch.get_by_role('button',name='设备',exact=True).tap()
    assert touch.get_by_role('button',name='断开',exact=True).is_disabled()
    record('PREVIEW-touch-disconnect-cancel-confirm-no-reconnect',{'pass':True})
    touch.get_by_role('button',name='扫码填入',exact=True).tap();touch.get_by_text('已取消扫码',exact=True).wait_for()
    assert touch.get_by_role('button',name='扫码填入',exact=True).is_enabled()
    assert not touch.evaluate('preview.app.client.device')
    record('PREVIEW-scan-cancel-preserves-disconnected-state',{'pass':True})
    # The 48px outer target must actually focus the centered 24px native input.
    shell=touch.locator('.input-shell').first;rect=shell.bounding_box()
    touch.touchscreen.tap(rect['x']+5,rect['y']+3)
    touch.wait_for_function("document.activeElement.id==='device-address'")
    record('PREVIEW-input-outer-target-focus',{'targetHeight':rect['height'],'focus':'device-address'})
    # Independent failure/recovery through real visible buttons.
    touch.get_by_role('button',name='资源',exact=True).tap()
    touch.evaluate("()=>{window.oldRequest=preview.app.client.net.wx.request;preview.app.client.net.wx.request=o=>{setTimeout(()=>o.success({statusCode:503,data:{error:'offline'}}),20);return{abort(){}}};}")
    touch.get_by_role('button',name='查询',exact=True).tap();touch.get_by_text('HTTP 503：请求未完成',exact=True).wait_for()
    assert touch.locator('.grid>.card').count()==0
    touch.evaluate('()=>{preview.app.client.net.wx.request=window.oldRequest;}')
    touch.get_by_role('button',name='查询',exact=True).tap();touch.get_by_text('目录已更新',exact=True).wait_for()
    assert touch.locator('.grid>.card').count()==2
    record('PREVIEW-resource-http-failure-explicit-retry',{'clearedOld':True,'recovered':2})
    touch.get_by_label('资源类型',exact=True).select_option('1');assert touch.locator('.grid>.card').count()==0
    touch.get_by_role('button',name='查询',exact=True).tap();touch.get_by_text('目录已更新',exact=True).wait_for()
    assert touch.evaluate('preview.page.data.groupIndex')==1
    record('PREVIEW-resource-group-change-query',{'group':'models'})
    # Hold a real visible query in flight: one local spinner, stable target,
    # disabled conflicting parameters, duplicate activation cannot send twice.
    touch.evaluate("()=>{window.busyCalls=0;window.fastRequest=preview.app.client.net.wx.request;preview.app.client.net.wx.request=o=>{window.busyCalls++;let task;window.releaseQuery=()=>{task=window.fastRequest(o)};return{abort(){window.releaseQuery=()=>{};if(task)task.abort()}}};}")
    target=touch.get_by_role('button',name='查询',exact=True);before=target.bounding_box();target.tap()
    touch.locator('.busy-indicator').wait_for();assert touch.locator('.busy-indicator').count()==1
    assert target.is_disabled() and touch.get_by_label('资源类型',exact=True).is_disabled()
    indicator=touch.locator('.busy-indicator').evaluate("e=>({w:getComputedStyle(e).width,h:getComputedStyle(e).height,slot:e.parentElement.getBoundingClientRect().width})");assert indicator=={'w':'16px','h':'16px','slot':16},indicator
    assert target.bounding_box()==before
    touch.evaluate("document.querySelector('button[aria-label=查询]').click()")
    assert touch.evaluate('window.busyCalls')==1, touch.evaluate('window.busyCalls')
    touch.evaluate('window.releaseQuery()')
    touch.get_by_text('目录已更新',exact=True).wait_for();assert touch.locator('.busy-indicator').count()==0
    touch.evaluate('()=>{preview.app.client.net.wx.request=window.fastRequest;}')
    record('PREVIEW-busy-local-indicator-lock-and-duplicate',{'calls':1,'graphic':16,'stableTarget':True})
    touch.get_by_role('button',name='任务',exact=True).tap()
    frame=touch.get_by_role('button',name='刷新',exact=True).evaluate("e=>({hit:e.getBoundingClientRect().width,visible:getComputedStyle(e,'::before').width,radius:getComputedStyle(e,'::before').borderRadius})")
    assert frame=={'hit':48,'visible':'32px','radius':'50%'},frame
    record('PREVIEW-refresh-visible-frame-independent-target',frame)
    touch.get_by_role('button',name='授权',exact=True).tap()
    touch.get_by_role('button',name='清除授权',exact=True).tap();touch.get_by_role('button',name='取消',exact=True).tap()
    assert touch.evaluate('preview.app.client.snapshot().resourceReady')
    touch.get_by_role('button',name='清除授权',exact=True).tap();touch.get_by_role('button',name='确认',exact=True).tap()
    touch.get_by_text('授权已清除',exact=True).wait_for();assert not touch.evaluate('preview.app.client.snapshot().resourceReady')
    touch.get_by_role('button',name='资源',exact=True).tap();assert touch.get_by_role('button',name='查询',exact=True).is_disabled()
    touch.get_by_role('button',name='任务',exact=True).tap();assert touch.get_by_role('button',name='刷新',exact=True).is_disabled()
    record('PREVIEW-auth-clear-cancel-confirm-scope-dependencies',{'pass':True})
    touch.get_by_role('button',name='授权',exact=True).tap();touch.get_by_role('button',name='退出演示',exact=True).tap();touch.get_by_role('button',name='确认',exact=True).tap()
    assert touch.evaluate('preview.app.demo') is False
    assert not touch.evaluate('preview.app.client.snapshot().resourceReady || preview.app.client.snapshot().computeReady')
    record('PREVIEW-exit-demo-no-live-auth',{'pass':True})
    assert not touch_errors,touch_errors
    record('PREVIEW-touch-console',{'pageErrors':touch_errors})
    browser.close()
summary={'kind':'shared-source DOM approximation + synthetic transport; not native WeChat or hardware','passed':len(records),'records':records,'screenshots':[{'file':f.name,'sha256':hashlib.sha256(f.read_bytes()).hexdigest()}for f in OUT.glob('*.png')]}
(OUT/'preview-results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(records),'screenshots':len(summary['screenshots'])}))
