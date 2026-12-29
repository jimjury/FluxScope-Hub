"""Real browser smoke test with a local HTTP server; no user data or external assets."""
import base64
import csv
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
import re
from pathlib import Path
import struct
from threading import Thread
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


def ensure_mobile_control(page,selector):
    page.wait_for_function('!window.FluxWorkbenchLayout || !!document.body.dataset.workbenchLayout')
    page.evaluate('async()=>{await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}')
    if page.evaluate("!!window.FluxWorkbenchLayout && !document.body.classList.contains('mobile-layout')"):
        target=page.locator(selector).first
        if target.count() and target.evaluate("node=>!!node.closest('#plotExtras')") and page.locator('#plotMore').get_attribute('aria-expanded')!='true':
            page.locator('#plotMore').click()
        if target.count() and target.evaluate("node=>!!node.closest('.config-panel')") and not page.locator('.rail').is_visible():
            ensure_mobile_control(page,'[data-tab=studio]')
            page.locator('[data-tab=studio]').first.click()
        for parent in page.locator(selector).first.locator('xpath=ancestor::details').all():
            if not parent.evaluate('node=>node.open'):parent.locator(':scope>summary').click()
        return

    # Let viewport-driven DOM moves settle before choosing the mobile or desktop entry.
    page.evaluate('async()=>{await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))}')
    if not page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')"):return
    target=page.locator(selector).first
    # Follow visible mobile navigation; do not force clicks or bypass assertions.
    owner=target.evaluate("e=>e.closest('dialog')?(e.closest('dialog').getAttribute('aria-label')||'nested'):''") if target.count() else ''
    if owner=='nested':return
    for title in ('参数与连接','更多操作','图表工具'):
        dialog=page.get_by_role('dialog',name=title,exact=True)
        if dialog.is_visible() and owner!=title:
            dialog.get_by_role('button',name='关闭',exact=True).click()
    if target.count() and target.evaluate("e=>!!e.closest('.inputs-card')"):
        page.get_by_role('button',name='输入',exact=True).click()
    if target.is_visible():return
    if owner:
        if not page.get_by_role('dialog',name=owner,exact=True).is_visible():
            page.get_by_role('button',name={'参数与连接':'参数','更多操作':'更多','图表工具':'图表工具'}[owner],exact=True).click()
        group=target.evaluate("e=>e.closest('.parameter-section')?.dataset.parameter||''")
        if group:
            page.get_by_role('group',name='参数分组').get_by_role('button',name={'model':'模型','data':'数据','settings':'设置'}[group],exact=True).click()


def set_playback_speed(page,value):
    value={'0':'0','1':'0','2':'1','3':'2','4':'3','5':'3','6':'3'}.get(str(value),str(value))
    page.wait_for_function('!window.FluxWorkbenchLayout || !!document.body.dataset.workbenchLayout')
    selector='#mobileSpeed' if page.locator('#mobileSpeed').is_visible() else '#speedRange'
    ensure_mobile_control(page,selector)
    if selector=='#mobileSpeed':page.locator(selector).select_option(value)
    else:page.locator(selector).fill(value)


def select_data_view(page,value):
    # Closing an inspector can schedule history.back(); let that navigation finish
    # before making the next explicit view selection.
    page.wait_for_function("!history.state?.fluxscopeNavigation?.dialogs?.length && !document.querySelector('dialog[open]')")
    mobile=page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')")
    if mobile:page.get_by_role('button',name='参数',exact=True).click()
    ensure_mobile_control(page,'#inputKind')
    page.locator('#inputKind').select_option(value)
    if mobile:page.get_by_role('dialog',name='参数与连接',exact=True).get_by_role('button',name='关闭',exact=True).click()


def fixture(features=None, outputs=None, bias=None):
    features = features or ['speed','load','ambient','pressure']
    outputs = outputs or [dict(id='Temp',label='排气温度',unit='°C'),dict(id='Energy',label='能耗',unit='kWh',factor=2)]
    bias = bias or [24,3]
    n, o = len(features), len(outputs)
    arrays = {
        'proj.0.weight': ([1,n], [0]*n), 'proj.0.bias': ([1],[0]),
        'rnn.weight_ih_l0': ([3,1],[0,0,0]), 'rnn.weight_hh_l0': ([3,1],[0,0,0]),
        'rnn.bias_ih_l0': ([3],[0,0,0]), 'rnn.bias_hh_l0': ([3],[0,0,0]),
        'norm.0.weight': ([1,1],[0]), 'norm.0.bias': ([1],[0]),
        'head.0.weight': ([1,1],[0]), 'head.0.bias': ([1],[0]),
        'head.3.weight': ([o,1],[0]*o), 'head.3.bias': ([o],bias),
    }
    tensors = {k:dict(shape=shape,data=base64.b64encode(struct.pack('<'+'f'*len(v),*v)).decode()) for k,(shape,v) in arrays.items()}
    return dict(format='fluxscope.gru.fp32.v1', architecture='GRU', warmup=1,
                features=features, tensors=tensors, outputs=outputs)


def upload(page, selector, name, content, mime):
    page.locator(selector).set_input_files(dict(name=name,mimeType=mime,buffer=content.encode()))


def many_signals(browser, port, width, errors):
    page = browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.set_default_timeout(8000)
    page.goto(f'http://127.0.0.1:{port}/')
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    names = [f'Sensor_{i}' for i in range(1, width+1)]
    outs = [dict(id='SOC', unit='%')] if width == 10 else [dict(id='SOH', unit='%'),dict(id='SOC',unit='%')]
    model = fixture(names, outs, [96] if width==10 else [92,64])
    upload(page,'#importWeightFile',f'{width}.flux.json',json.dumps(model),'application/json')
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记')
    columns = ['time',*names[:-1], 'Unique Tail Column', *(o['id'] for o in outs)]
    rows = [','.join(columns), *[','.join(str(v) for v in [r,*[i+10*r for i in range(1,width+1)],*[90]*len(outs)]) for r in range(140)]]
    upload(page,'#importDataFile',f'{width}.csv','\n'.join(rows),'text/csv')
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 140 行')
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    expect(page.locator('#readoutTitle')).to_have_text('当前预测');assert outs[0]['id'] in page.locator('#readoutTitle').get_attribute('title')
    if width==30:
        expect(page.locator('#extraTargets h3')).to_have_text('SOC 预测轨迹')
    page.wait_for_function('S.signalView.visible.length===Math.min(S.signalView.features.length,signalPageCapacity())')
    capacity=page.evaluate('signalPageCapacity()')
    expect(page.locator('#featureCharts canvas')).to_have_count(min(width,capacity))
    expect(page.locator('#startBtn')).to_be_disabled()
    expect(page.locator('#dataNote')).to_contain_text(names[-1])
    ensure_mobile_control(page,'#openAdvanced')
    page.locator('#openAdvanced').click()
    expect(page.locator('#featureMapping select')).to_have_count(width)
    ensure_mobile_control(page,f'select[data-feature="{names[-1]}"]')
    page.locator(f'select[data-feature="{names[-1]}"]').select_option('Unique Tail Column')
    ensure_mobile_control(page,'#closeAdvanced')
    page.locator('#closeAdvanced').click()
    expect(page.locator('#startBtn')).to_be_enabled()
    for _ in range((width-1)//capacity):
        page.locator('#signalNext').evaluate("el => el.scrollIntoView({block:'center'})")
        ensure_mobile_control(page,'#signalNext')
        page.locator('#signalNext').click()
    expect(page.locator('#signalPage')).to_have_text(f'{(width-1)//capacity+1} / {(width-1)//capacity+1} 页')
    expect(page.locator('#signalNext')).to_be_disabled()
    expect(page.locator('#featureCharts canvas')).to_have_count(width-capacity*((width-1)//capacity))
    search = page.locator('#signalSearch')
    search.fill('no such signal')
    expect(page.locator('#signalEmpty')).to_contain_text('没有匹配')
    expect(page.locator('#featureCharts canvas')).to_have_count(0)
    search.fill('unique tail')
    expect(page.locator('#featureCharts canvas')).to_have_count(1)
    expect(page.locator('#featureCharts')).to_contain_text(names[-1]+' ← Unique Tail Column')
    ensure_mobile_control(page,'.signal-pin')
    page.locator('.signal-pin').click()
    ensure_mobile_control(page,'#signalCompare')
    page.locator('#signalCompare').click()
    expect(page.locator('#featureCharts canvas')).to_have_count(1)
    ensure_mobile_control(page,'#signalBrowse')
    page.locator('#signalBrowse').click()
    expect(search).to_have_value('unique tail')
    search.clear()
    for index in range(3):
        while page.locator(f'.signal-pin[value="{index}"]').count()==0:
            ensure_mobile_control(page,'#signalNext')
            page.locator('#signalNext').click()
        ensure_mobile_control(page,f'.signal-pin[value="{index}"]')
        page.locator(f'.signal-pin[value="{index}"]').click()
    while page.locator('.signal-pin[value="3"]').count()==0:
        ensure_mobile_control(page,'#signalNext')
        page.locator('#signalNext').click()
    ensure_mobile_control(page,'.signal-pin[value="3"]')
    page.locator('.signal-pin[value="3"]').click()
    expect(page.locator('#toast')).to_contain_text('最多固定 4')
    ensure_mobile_control(page,'#signalCompare')
    page.locator('#signalCompare').click()
    expect(page.locator('#signalCompare')).to_contain_text('4/4')
    expect(page.locator('#featureCharts canvas')).to_have_count(4)
    ensure_mobile_control(page,'#trustedModel')
    page.locator('#trustedModel').check()
    set_playback_speed(page,'6')
    ensure_mobile_control(page,'#startBtn')
    page.locator('#startBtn').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    expect(page.locator('#pointCounter')).to_have_text('140')
    expect(page.locator('#featureCharts canvas')).to_have_count(4)
    expect(page.locator(f'#featureValue{width-1}')).to_have_text(str(width+1390))
    ensure_mobile_control(page,'#chartWindow')
    ensure_mobile_control(page,'#chartWindow');page.locator('#chartWindow').select_option('120')
    page.wait_for_function(f"document.getElementById('featureCanvas{width-1}')._chart.t0 === 21")
    page.locator(f'#featureCanvas{width-1}').evaluate("el => el.scrollIntoView({block:'center'})")
    ensure_mobile_control(page,f'#featureCanvas{width-1}')
    page.locator(f'#featureCanvas{width-1}').hover()
    expect(page.locator('#signalCursor')).to_contain_text('游标读数')
    assert int(page.locator(f'#featureValue{width-1}').inner_text()) < width+1390
    for w in (1440,800,390):
        page.set_viewport_size({'width':w,'height':900})
        # ResizeObserver can replace the canvas while the viewport is changing.
        # Assert the settled responsive state and geometry atomically, not a detached node.
        page.wait_for_function('''i => {
            const c=document.getElementById('featureCanvas'+i), r=c?.getBoundingClientRect();
            return document.documentElement.scrollWidth <= innerWidth+1
                && S.signalView.pageSize===signalPageCapacity()
                && S.signalView.mode==='compare'
                && document.querySelectorAll('#featureCharts canvas').length===4
                && !!r && r.width>100 && r.height>0;
        }''', arg=width-1)
        expect(page.locator('#signalCompare')).to_have_attribute('aria-pressed','true')
        expect(page.locator('#featureCharts canvas')).to_have_count(4)
    ensure_mobile_control(page,'#themeToggle')
    page.locator('#themeToggle').click()
    ensure_mobile_control(page,f'.signal-pin[value="{width-1}"]')
    page.locator(f'.signal-pin[value="{width-1}"]').click()
    expect(page.locator('#featureCharts canvas')).to_have_count(3)
    ensure_mobile_control(page,'#openResults')
    page.locator('#openResults').click()
    with page.expect_download() as download:
        ensure_mobile_control(page,'#downloadCsv')
        page.locator('#downloadCsv').click()
    row = list(csv.DictReader(io.StringIO(download.value.path().read_text(encoding='utf-8-sig'))))[-1]
    for i in range(1,width+1):
        assert float(row[f'input.{i}.Sensor_{i}']) == i+1390, (i,row)
    assert float(row[f'output.{outs[0]["id"]}.prediction']) == (96 if width==10 else 92)
    page.close()


def many_targets(browser, port, errors):
    page = browser.new_page(viewport={'width':390,'height':900})
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    ids = ['SOC','SOH','Energy','Heat','Torque','Power','Flow']
    outs = [dict(id=name,unit=unit) for name,unit in zip(ids,['%','%','kWh','°C','N·m','W','L/s'])]
    upload(page,'#importWeightFile','many.flux.json',json.dumps(fixture(['speed'],outs,[50,90,4,25,6,7,8])),'application/json')
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记')
    upload(page,'#importDataFile','many.csv','time,speed,SOC,SOH,Flow\n0,2,0,85,4\n1,3,48,89,7\n2,5,51,91,11\n','text/csv')
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 3 行')
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    expect(page.locator('#targetFocus option')).to_have_count(7)
    expect(page.locator('#extraTargets canvas')).to_have_count(3)
    ensure_mobile_control(page,'#openOtherTargets')
    page.locator('#openOtherTargets').click()
    page.locator('#targetNext').evaluate("el => el.scrollIntoView({block:'center'})")
    ensure_mobile_control(page,'#targetNext')
    page.locator('#targetNext').click()
    expect(page.locator('#targetPage')).to_have_text('2 / 2 页')
    expect(page.locator('#extraTargets').locator('h3').last).to_have_text('Flow 预测轨迹 · L/s')
    ensure_mobile_control(page,'#closeOtherTargets')
    page.locator('#closeOtherTargets').click()
    ensure_mobile_control(page,'#trustedModel')
    page.locator('#trustedModel').check()
    set_playback_speed(page,'6')
    ensure_mobile_control(page,'#startBtn')
    page.locator('#startBtn').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    expect(page.locator('#readoutTitle')).to_have_text('当前预测');assert 'SOC' in page.locator('#readoutTitle').get_attribute('title')
    # This scenario checks the declared-percent view; raw is now the initial view.
    ensure_mobile_control(page,'#targetDisplay');page.locator('#targetDisplay').select_option('declared')
    ensure_mobile_control(page,'#mainChart')
    page.locator('#mainChart').press('ArrowLeft')
    ensure_mobile_control(page,'#mainChart')
    page.locator('#mainChart').press('ArrowLeft')
    expect(page.locator('#targetInspect')).to_contain_text('真值 0 %')
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('Flow')
    expect(page.locator('#readoutTitle')).to_have_text('当前预测');assert 'Flow' in page.locator('#readoutTitle').get_attribute('title')
    expect(page.locator('#targetInspect')).to_contain_text('真值 4 L/s')
    expect(page.locator('#truthValue')).to_have_text('11 L/s')
    expect(page.locator('#rmseCaption')).to_have_text('已评分 2 点')
    expect(page.locator('#rmseValue')).to_have_text('2.24')
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('SOH')
    ensure_mobile_control(page,'#targetDisplay');page.locator('#targetDisplay').select_option('declared')
    expect(page.locator('#truthValue')).to_have_text('91 %')
    expect(page.locator('#rmseValue')).to_have_text('1')
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('Energy')
    expect(page.locator('#mainTruthLegend')).to_be_visible();expect(page.locator('#mainTruthLegend')).to_be_disabled()
    expect(page.locator('#rmseCaption')).to_have_text('已评分 0 点')
    page.wait_for_function('document.documentElement.scrollWidth <= innerWidth+1')
    ensure_mobile_control(page,'[data-tab=history]')
    page.locator('[data-tab=history]').click()
    ensure_mobile_control(page,'[data-load-run]')
    page.locator('[data-load-run]').first.click()
    expect(page.locator('#pointCounter')).to_have_text('3')
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('Flow')
    expect(page.locator('#mainTruthLegend')).to_be_visible()
    expect(page.locator('#rmseValue')).to_have_text('2.24')
    page.close()


def axis_and_display(browser, port, errors):
    page=browser.new_page(viewport={'width':390,'height':900},accept_downloads=True)
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    assert page.evaluate("document.getElementById('mainChart')._chart == null")
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    spec=[dict(id='SOC',label='SOC'),dict(id='Health',label='SOH',unit='%',factor=100),dict(id='Temp',unit='°C')]
    upload(page,'#importWeightFile','scales.flux.json',json.dumps(fixture(['load'],spec,[.75,.5,-.003])),'application/json')
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记')
    upload(page,'#importDataFile','axes.csv','time,load,cycle_km,SOC,Health,Temp\n0,1,10.25,0,0,-.009\n3,2,12.5,.5,50,-.002\n12,3,14.75,1,100,-.008\n','text/csv')
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 3 行')
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    expect(page.locator('#chartTime')).to_have_text('采样点序号')
    expect(page.locator('#chartAxis, #axisColumn')).to_have_count(0)
    expect(page.locator('#inputSignalNote')).to_have_count(0)
    if page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')"):
        page.get_by_role('button',name='图表工具',exact=True).click()
    else:
        page.locator('#plotMore').click()
    expect(page.locator('#chartWindow')).to_be_visible()
    ensure_mobile_control(page,'#chartWindow')
    ensure_mobile_control(page,'#chartWindow');page.locator('#chartWindow').select_option('all')
    expect(page.locator('#plotMore')).to_have_attribute('aria-expanded','false')
    ensure_mobile_control(page,'#trustedModel')
    page.locator('#trustedModel').check()
    set_playback_speed(page,'6')
    ensure_mobile_control(page,'#startBtn')
    page.locator('#startBtn').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    page.wait_for_function("document.getElementById('mainChart')._chart?.t0 === 1")
    page.wait_for_function("document.getElementById('mainChart')._chart?.high === 1")
    expect(page.locator('#lcdValue')).to_have_text('0.75')
    ensure_mobile_control(page,'#targetDisplay')
    page.locator('#targetDisplay').select_option('ratioPercent')
    expect(page.locator('#lcdValue')).to_have_text('75')
    expect(page.locator('#lcdUnit')).to_have_text('%')
    page.wait_for_function("document.getElementById('mainChart')._chart?.high === 100")
    ensure_mobile_control(page,'#mainChart')
    page.locator('#mainChart').press('ArrowLeft')
    expect(page.locator('#targetInspect')).to_contain_text('Index #2 · 预测 75 % · 真值 50 %')
    page.wait_for_function("document.getElementById('mainChart')._chart?.t1 === 3")
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('Health')
    expect(page.locator('#targetDisplay')).to_have_value('raw')
    expect(page.locator('#lcdValue')).to_have_text('0.5')
    expect(page.locator('#targetDisplay option[value=ratioPercent]')).to_have_count(0)
    ensure_mobile_control(page,'#targetDisplay')
    expect(page.locator('#targetDisplay option[value=asPercent]')).to_have_count(0)
    page.locator('#targetDisplay').select_option('declared')
    expect(page.locator('#lcdValue')).to_have_text('50')
    page.wait_for_function("document.getElementById('mainChart')._chart?.high === 100")
    ensure_mobile_control(page,'#targetDisplay')
    page.locator('#targetDisplay').select_option('raw')
    expect(page.locator('#lcdValue')).to_have_text('0.5')
    expect(page.locator('#lcdUnit')).to_have_text('')
    page.wait_for_function("document.getElementById('mainChart')._chart?.high === 1")
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('Temp')
    expect(page.locator('#targetDisplay option[value=asPercent]')).to_have_count(0)
    page.wait_for_function("document.getElementById('mainChart')._chart?.high === -0.002")
    ensure_mobile_control(page,'#targetFocus')
    page.locator('#targetFocus').select_option('SOC')
    expect(page.locator('#lcdValue')).to_have_text('75')
    ensure_mobile_control(page,'#openResults')
    page.locator('#openResults').click()
    with page.expect_download() as download:
        ensure_mobile_control(page,'#downloadCsv')
        page.locator('#downloadCsv').click()
    rows=list(csv.DictReader(io.StringIO(download.value.path().read_text(encoding='utf-8-sig'))))
    assert 'axis_x' not in rows[0]
    assert [float(x['time']) for x in rows]==[0,3,12]
    assert float(rows[-1]['output.SOC.prediction'])==.75
    assert float(rows[-1]['output.Health.prediction'])==50
    ensure_mobile_control(page,'#closeResults')
    page.locator('#closeResults').click()
    ensure_mobile_control(page,'[data-tab=history]')
    page.locator('[data-tab=history]').click()
    ensure_mobile_control(page,'[data-load-run]')
    page.locator('[data-load-run]').first.click()
    expect(page.locator('#pointCounter')).to_have_text('3')
    expect(page.locator('#chartTime')).to_have_text('采样点序号')
    if page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')"):page.get_by_role('button',name='输入',exact=True).click()
    page.wait_for_function("document.getElementById('featureCanvas0')._chart?.t1 === 3")
    if page.locator('body').evaluate("e=>e.classList.contains('mobile-layout')"):page.get_by_role('button',name='轨迹',exact=True).click()
    page.wait_for_function("document.getElementById('mainChart')._chart?.t1 === 3")
    page.wait_for_function('document.documentElement.scrollWidth <= innerWidth+1')
    page.close()


def chart_detail(browser, port, errors):
    page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{port}/')
    expect(page.locator('#chartZoomIn')).to_be_disabled()
    expect(page.locator('#floatChartTip')).to_be_disabled()
    expect(page.locator('#refreshChart')).to_be_disabled()
    buttons=page.locator('.primary-chart-tools button:not(#plotMore):not(#floatChartTip)')
    expect(buttons).to_have_count(6)
    assert buttons.evaluate_all("nodes=>nodes.every(n=>n.querySelector('svg')&&n.getAttribute('aria-label')&&n.getAttribute('title'))")
    for w in (1440,800,390):
        page.set_viewport_size({'width':w,'height':900})
        assert page.evaluate("Math.abs(document.querySelector('#chartHeading').getBoundingClientRect().top+document.querySelector('#chartHeading').offsetHeight/2-document.querySelector(document.body.classList.contains('mobile-layout')?'.mobile-plot-trigger':'#chartZoomIn').getBoundingClientRect().top-document.querySelector(document.body.classList.contains('mobile-layout')?'.mobile-plot-trigger':'#chartZoomIn').offsetHeight/2)<2")
    page.set_viewport_size({'width':1440,'height':900})
    assert page.locator('.chart-card .card-head #mainPredLegend').count()==1
    assert page.locator('#refreshChart svg path').nth(1).get_attribute('d').endswith('-.8 7')
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    fs=[f'raw_{i}' for i in range(1,6)]
    upload(page,'#importWeightFile','zoom.flux.json',json.dumps(fixture(fs,[dict(id='SOC',unit='%'),dict(id='SOH',unit='%')],[75,90])),'application/json')
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记')
    csv_text='time,'+','.join(fs)+',SOC,SOH\n'+'\n'.join(','.join(map(str,[r,*[r+i for i in range(1,6)],70,90])) for r in range(1200))
    upload(page,'#importDataFile','zoom.csv',csv_text,'text/csv')
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 1200 行')
    # Plot/PNG checks below explicitly use percent units rather than the new raw default.
    ensure_mobile_control(page,'[data-tab=studio]');page.locator('[data-tab=studio]').click();page.locator('#targetDisplay').select_option('declared')
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    ensure_mobile_control(page,'#trustedModel')
    page.locator('#trustedModel').check()
    set_playback_speed(page,'6')
    ensure_mobile_control(page,'#startBtn')
    page.locator('#startBtn').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    ensure_mobile_control(page,'#chartWindow')
    ensure_mobile_control(page,'#chartWindow');page.locator('#chartWindow').select_option('all')
    page.wait_for_function("document.getElementById('mainChart')._chart?.points.length === 1200")
    ensure_mobile_control(page,'#floatChartTip')
    ensure_mobile_control(page,'#floatChartTip');page.locator('#floatChartTip').click()
    expect(page.locator('#chartTip')).to_be_visible()
    expect(page.locator('#chartTipValues')).to_contain_text('Index #1200')
    ensure_mobile_control(page,'#dockChartTip')
    ensure_mobile_control(page,'#dockChartTip');page.locator('#dockChartTip').click()
    ensure_mobile_control(page,'#clearTargetCursor')
    page.locator('#clearTargetCursor').click()
    ensure_mobile_control(page,'#chartZoomSelect')
    ensure_mobile_control(page,'#chartZoomSelect');page.locator('#chartZoomSelect').click()
    expect(page.locator('#chartZoomSelect')).to_have_attribute('aria-pressed','true')
    main=page.locator('#mainChart')
    main.evaluate("el => el.scrollIntoView({block:'center'})")
    box=main.bounding_box()
    y=box['y']+box['height']/2
    page.mouse.move(box['x']+box['width']*.28,y)
    page.mouse.down()
    page.mouse.move(box['x']+box['width']*.53,y,steps=8)
    page.mouse.up()
    page.wait_for_function("document.getElementById('mainChart')._chart.points.length < 450")
    limit=main.evaluate("el=>el._chart.points.length")
    assert limit>200
    ensure_mobile_control(page,'#openOtherTargets')
    page.locator('#openOtherTargets').click()
    page.wait_for_function("document.getElementById('targetCanvas0')._chart?.points.length === document.getElementById('mainChart')._chart.points.length")
    assert page.locator('#targetCanvas0').evaluate("el=>el._chart.points.length")==limit
    ensure_mobile_control(page,'#closeOtherTargets')
    page.locator('#closeOtherTargets').click()
    expect(page.locator('#chartZoomNote')).to_contain_text('放大 1 级')
    raw5=page.locator('#featureCanvas0')
    assert raw5.evaluate("el=>el._chart.low===el._chart.points[0].features[0] && el._chart.high===el._chart.points.at(-1).features[0]")
    assert raw5.evaluate("el=>el._chart.t0===document.getElementById('mainChart')._chart.t0 && el._chart.pad.l>20")
    expect(page.locator('#mainPredLegend')).to_have_text('预测值')
    expect(page.locator('#mainTruthLegend')).to_have_text('真实值')
    expect(page.locator('#extraTargets .legend.pred').first).to_have_text('预测 · SOH')
    assert page.evaluate("""()=>{
      const a=document.querySelector('#mainPredLegend'),b=document.querySelector('#extraTargets .legend.pred');
      const key=e=>getComputedStyle(e,'::before').backgroundColor;
      const t=document.querySelector('#mainTruthLegend'),u=document.querySelector('#extraTargets .legend.truth');
      const truth=e=>getComputedStyle(e,'::before').borderTopColor;
      return key(a)!==key(b)&&truth(t)!==truth(u)&&key(a)!==truth(t)&&getComputedStyle(t,'::before').borderTopStyle==='dashed';
    }""")
    main.press('ArrowLeft')
    expect(page.locator('#targetInspect')).to_contain_text('预测 75 % · 真值 70 % · 误差 +5 %')
    assert page.locator('#targetInspect').bounding_box()['y']>=main.bounding_box()['y']+main.bounding_box()['height']-1
    page.wait_for_function("document.querySelector('#mainChart')._chart?.h === document.querySelector('#mainChart').clientHeight")
    page.evaluate("globalThis.baselineLayer = document.getElementById('mainChart')._base")
    main.press('ArrowLeft')
    page.wait_for_function("S.cursorRow === document.getElementById('mainChart')._chart.points.at(-3).row")
    assert main.evaluate("el=>el._base===globalThis.baselineLayer")
    pinned=page.evaluate("S.cursorRow")
    ensure_mobile_control(page,'#refreshChart')
    ensure_mobile_control(page,'#refreshChart');page.locator('#refreshChart').click()
    page.wait_for_function("document.getElementById('mainChart')._base !== baselineLayer")
    assert main.evaluate("el=>el._chart.points.length")==limit
    assert page.evaluate("S.cursorRow")==pinned
    ensure_mobile_control(page,'#floatChartTip')
    ensure_mobile_control(page,'#floatChartTip');page.locator('#floatChartTip').click()
    expect(page.locator('#chartTip')).to_be_visible()
    tip=page.locator('#chartTip'); grip=page.locator('#dragChartTip')
    left=tip.evaluate("el=>el.offsetLeft")
    bb=grip.bounding_box()
    page.mouse.move(bb['x']+bb['width']/2,bb['y']+bb['height']/2)
    page.mouse.down()
    page.mouse.move(bb['x']-75,bb['y']+40,steps=5)
    page.mouse.up()
    assert tip.evaluate("el=>el.offsetLeft")<left-30
    ensure_mobile_control(page,'#dockChartTip')
    ensure_mobile_control(page,'#dockChartTip');page.locator('#dockChartTip').click()
    expect(tip).to_be_hidden()
    expect(page.locator('#targetInspect')).to_contain_text('误差 +5')
    with page.expect_download() as image:
        ensure_mobile_control(page,'#saveChart')
        ensure_mobile_control(page,'#saveChart');page.locator('#saveChart').click()
    assert image.value.suggested_filename.endswith('_SOC_zoom.png')
    assert image.value.path().read_bytes().startswith(b'\x89PNG')
    ensure_mobile_control(page,'#chartZoomIn')
    ensure_mobile_control(page,'#chartZoomIn');page.locator('#chartZoomIn').click()
    page.wait_for_function(f"document.getElementById('mainChart')._chart.points.length < {limit}")
    expect(page.locator('#chartZoomNote')).to_contain_text('放大 2 级')
    ensure_mobile_control(page,'#chartZoomBack')
    ensure_mobile_control(page,'#chartZoomBack');page.locator('#chartZoomBack').click()
    page.wait_for_function(f"document.getElementById('mainChart')._chart.points.length === {limit}")
    ensure_mobile_control(page,'#chartZoomIn')
    ensure_mobile_control(page,'#chartZoomIn');page.locator('#chartZoomIn').click()
    expect(page.locator('#chartZoomNote')).to_contain_text('放大 2 级')
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button',name='图表工具',exact=True).click()
    expect(page.get_by_role('button',name='恢复全图',exact=True)).to_be_visible()
    ensure_mobile_control(page,'#chartZoomReset')
    ensure_mobile_control(page,'#chartZoomReset');page.locator('#chartZoomReset').click()
    page.wait_for_function("document.getElementById('mainChart')._chart.points.length === 1200")
    expect(page.locator('#chartZoomBack')).to_be_disabled()
    page.set_viewport_size({'width':1440,'height':900})
    page.wait_for_function("!document.body.classList.contains('mobile-layout') && document.getElementById('featureCharts').clientWidth>0 && S.signalView.pageSize===signalPageCapacity()")
    expect(page.locator('#featureCharts .signal-detail')).to_have_count(min(5,page.evaluate('signalPageCapacity()')))
    if page.get_by_role('button',name='放大 raw_5',exact=True).count()==0:
        ensure_mobile_control(page,'#signalSearch')
        page.locator('#signalSearch').fill('raw_5')
    page.get_by_role('button',name='放大 raw_5',exact=True).click()
    expect(page.locator('#signalDialog')).to_be_visible()
    expect(page.locator('#signalDetailTitle')).to_have_text('raw_5')
    expect(page.locator('#signalDetailValues')).to_contain_text('数值 1204')
    ensure_mobile_control(page,'#detailZoomIn')
    page.locator('#detailZoomIn').click()
    page.wait_for_function("document.getElementById('signalDetailCanvas')._chart.points.length === 600")
    assert main.evaluate("el=>el._chart.points.length")==1200
    with page.expect_download() as raw:
        ensure_mobile_control(page,'#saveSignalPlot')
        page.locator('#saveSignalPlot').click()
    assert raw.value.suggested_filename.endswith('_input_5.png')
    ensure_mobile_control(page,'#detailZoomIn')
    page.locator('#detailZoomIn').click()
    expect(page.locator('#detailZoomNote')).to_contain_text('放大 2 级')
    ensure_mobile_control(page,'#detailZoomReset')
    page.locator('#detailZoomReset').click()
    page.wait_for_function("document.getElementById('signalDetailCanvas')._chart.points.length === 1200")
    expect(page.locator('#detailZoomBack')).to_be_disabled()
    page.set_viewport_size({'width':390,'height':844})
    page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
    expect(page.locator('#signalDialog')).to_be_visible()
    ensure_mobile_control(page,'#closeSignalDialog')
    page.locator('#closeSignalDialog').click()
    expect(page.locator('#signalDialog')).to_be_hidden()
    assert main.evaluate('el=>el._chart.points.length')==1200
    page.close()


def file_pickers_and_raw_view(browser, port, errors):
    page = browser.new_page(viewport={'width':1440,'height':850},accept_downloads=True)
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    expect(page.locator('#weightNote')).to_contain_text('尚未选择模型')
    expect(page.locator('#dataSelect')).to_be_disabled()
    expect(page.locator('#inputKind option[value="normalized"]')).to_contain_text('处理数值')
    expect(page.locator('#transport')).to_be_visible()
    for tab in ('assets','history','guide'):
        ensure_mobile_control(page,f'[data-tab="{tab}"]')
        page.locator(f'[data-tab="{tab}"]').click()
        expect(page.locator('#transport')).to_be_hidden()
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    select_data_view(page,'raw')
    expect(page.locator('#rawStatus')).to_contain_text('选择原始数据')
    expect(page.locator('#chooseLocalModel')).to_be_hidden()
    ensure_mobile_control(page,'#chooseLocalData')
    page.locator('#chooseLocalData').click()
    with page.expect_file_chooser() as chooser:
        ensure_mobile_control(page,'#pickDataFile')
        page.locator('#pickDataFile').click()
    assert chooser.value.element.get_attribute('id')=='importDataFile'
    cols=['speed','load','ambient','pressure','L5','L6','L7','L8','group']
    body=','.join(cols)+'\n0,-400,101,3,4,5,6,7,A\n10,,201,3,4,5,6,7,B\n20,400,301,3,4,5,6,7,C\n'
    chooser.value.set_files(dict(name='本地原始.csv',mimeType='text/csv',buffer=body.encode()))
    assert page.locator('#importDataFile').evaluate('el=>el.files[0].name')=='本地原始.csv'
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 3 行')
    expect(page.locator('#dataSelect option:checked')).to_have_text('本地原始.csv')
    page.get_by_role('button',name='查看原始曲线',exact=True).click()
    expect(page.locator('#rawStatus')).to_contain_text('8 个数值列')
    expect(page.locator('#rawCharts canvas')).to_have_count(6)
    page.wait_for_function("document.getElementById('rawCanvas1')._chart?.points.length === 3")
    assert page.locator('#rawCanvas1').evaluate('c => c._chart.points.map(p=>p.features[0])') == [-400,None,400]
    ensure_mobile_control(page,'#rawNext')
    page.locator('#rawNext').click()
    expect(page.locator('#rawCharts canvas')).to_have_count(2)
    ensure_mobile_control(page,'#rawSearch')
    page.locator('#rawSearch').fill('pressure')
    expect(page.locator('#rawCharts canvas')).to_have_count(1)
    page.get_by_role('button',name='放大 pressure',exact=True).click()
    expect(page.locator('#signalDetailValues')).to_contain_text('数值 3')
    ensure_mobile_control(page,'#detailZoomIn')
    page.locator('#detailZoomIn').click()
    page.wait_for_function("document.getElementById('signalDetailCanvas')._chart?.points.length === 2")
    ensure_mobile_control(page,'#detailFull')
    page.locator('#detailFull').click()
    page.wait_for_function("document.getElementById('signalDetailCanvas')._chart?.points.length === 3")
    with page.expect_download() as preview:
        ensure_mobile_control(page,'#saveSignalPlot')
        page.locator('#saveSignalPlot').click()
    assert preview.value.suggested_filename=='FluxScope_preview_input_4.png'
    ensure_mobile_control(page,'#closeSignalDialog')
    page.locator('#closeSignalDialog').click()
    page.set_viewport_size({'width':390,'height':844})
    page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
    expect(page.locator('#transport')).to_be_hidden()
    expect(page.locator('#rawCharts canvas')).to_have_count(1)
    select_data_view(page,'normalized')
    expect(page.locator('#transport')).to_be_visible()
    page.set_viewport_size({'width':1440,'height':850})
    ensure_mobile_control(page,'#chooseLocalModel')
    page.locator('#chooseLocalModel').click()
    with page.expect_file_chooser() as chooser:
        ensure_mobile_control(page,'#pickModelFile')
        page.locator('#pickModelFile').click()
    assert chooser.value.element.get_attribute('id')=='importWeightFile'
    chooser.value.set_files(dict(name='wrong.pt',mimeType='application/octet-stream',buffer=b'not a browser model'))
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('请选择 .flux.json')
    ensure_mobile_control(page,'#chooseLocalModel')
    page.locator('#chooseLocalModel').click()
    with page.expect_file_chooser() as chooser:
        ensure_mobile_control(page,'#pickModelFile')
        page.locator('#pickModelFile').click()
    chooser.value.set_files(dict(name='test.flux.json',mimeType='application/json',buffer=json.dumps(fixture()).encode()))
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记')
    ensure_mobile_control(page,'[data-tab="studio"]')
    page.locator('[data-tab="studio"]').click()
    select_data_view(page,'normalized')
    expect(page.locator('#startBtn')).to_be_disabled()
    select_data_view(page,'raw')
    expect(page.locator('#rawPage')).to_be_visible()
    expect(page.locator('#transport')).to_be_hidden()
    expect(page.locator('#rawCharts canvas')).to_have_count(1)
    ensure_mobile_control(page,'#rawSearch')
    page.locator('#rawSearch').fill('')
    expect(page.locator('#rawCharts canvas')).to_have_count(6)
    page.close()


def batch_import(browser, port, errors):
    page = browser.new_page(viewport={'width':1440,'height':900})
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    expect(page.locator('#weightNote')).to_contain_text('尚未选择模型')
    ensure_mobile_control(page,'#chooseLocalData')
    page.locator('#chooseLocalData').click()
    with page.expect_file_chooser() as choose:
        ensure_mobile_control(page,'#pickDataFile')
        page.locator('#pickDataFile').click()
    assert choose.value.is_multiple()
    csv_ok=b'speed,load,ambient,pressure\n1,2,3,4\n'
    choose.value.set_files([dict(name='first.csv',mimeType='text/csv',buffer=csv_ok),
                            dict(name='second.csv',mimeType='text/csv',buffer=csv_ok),
                            dict(name='bad.json',mimeType='application/json',buffer=b'[1]')])
    expect(page.locator('#dataQueue li')).to_have_count(3)
    expect(page.locator('#dataNameField')).to_be_hidden()
    upload(page,'#importDataFile','from-another-folder.csv',csv_ok.decode(),'text/csv')
    expect(page.locator('#dataQueue li')).to_have_count(4)
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 3 个文件，1 个未登记')
    expect(page.locator('#dataQueue li>span')).to_have_text('bad.json')
    expect(page.get_by_role('button',name='移除 bad.json',exact=True)).to_be_visible()
    assert page.get_by_role('button',name='移除 bad.json',exact=True).locator('svg').count()==1
    expect(page.locator('#dataSelect option')).to_have_text(['first.csv','second.csv','from-another-folder.csv'])
    page.get_by_role('button',name='移除 bad.json').click()
    expect(page.locator('#dataQueue li')).to_have_count(0)
    ensure_mobile_control(page,'#chooseLocalModel')
    page.locator('#chooseLocalModel').click()
    with page.expect_file_chooser() as choose:
        ensure_mobile_control(page,'#pickModelFile')
        page.locator('#pickModelFile').click()
    assert choose.value.is_multiple()
    serialized=json.dumps(fixture()).encode()
    choose.value.set_files([dict(name='a.flux.json',mimeType='application/json',buffer=serialized),
                            dict(name='b.flux.json',mimeType='application/json',buffer=json.dumps(fixture(bias=[42,3])).encode()),
                            dict(name='unsupported.pt',mimeType='application/octet-stream',buffer=b'unsupported')])
    expect(page.locator('#architectureField')).to_be_hidden()
    expect(page.locator('#adapterField')).to_be_hidden()
    expect(page.locator('#modelQueue li')).to_have_count(3)
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记 2 个文件，1 个未登记')
    expect(page.locator('#modelSelect option')).to_have_text(['a','b'])
    expect(page.locator('#assetsPage')).not_to_contain_text('不上传至 GitHub')
    expect(page.locator('#assetsPage')).not_to_contain_text('不从 CSV 猜测')
    expect(page.locator('#assetsPage')).not_to_contain_text('不改变原始标签')
    for width in (1440,390):
        page.set_viewport_size({'width':width,'height':844})
        page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
        expect(page.locator('#transport')).to_be_hidden()
    ensure_mobile_control(page,'[data-tab=guide]')
    page.locator('[data-tab=guide]').click()
    text=page.locator('#guidePage').inner_text()
    assert all(word not in text for word in ['第一数据集','前31点','GRU/LSTM','A SMALL GUIDE'])
    expect(page.locator('#guidePage')).to_contain_text('由模型和适配器决定')
    ensure_mobile_control(page,'[data-tab=history]')
    page.locator('[data-tab=history]').click()
    expect(page.locator('#historyPage .eyebrow')).to_have_count(0)
    page.set_viewport_size({'width':1440,'height':900})
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    ensure_mobile_control(page,'#modelSelect')
    page.locator('#modelSelect').select_option(label='b')
    ensure_mobile_control(page,'#dataSelect')
    page.locator('#dataSelect').select_option(label='second.csv')
    ensure_mobile_control(page,'#trustedModel')
    page.locator('#trustedModel').check()
    set_playback_speed(page,'6')
    ensure_mobile_control(page,'#startBtn')
    page.locator('#startBtn').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    expect(page.locator('#lcdValue')).to_have_text('42')
    page.close()


def matching_file_metadata(browser, port, errors):
    page = browser.new_page()
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    select_data_view(page,'raw')
    with TemporaryDirectory() as root:
        for folder,value in [('first','100'),('second','900')]:
            path=Path(root)/folder/'cycle.csv'
            path.parent.mkdir()
            path.write_bytes(f'x\n{value}\n'.encode('ascii'))
            os.utime(path,(1700000000,1700000000))
            ensure_mobile_control(page,'#chooseLocalData')
            page.locator('#chooseLocalData').click()
            with page.expect_file_chooser() as chooser:
                ensure_mobile_control(page,'#pickDataFile')
                page.locator('#pickDataFile').click()
            chooser.value.set_files(path)
        ensure_mobile_control(page,'#importProcessed')
        page.locator('#importProcessed').click()
        with page.expect_file_chooser() as chooser:
            ensure_mobile_control(page,'#pickDataFile')
            page.locator('#pickDataFile').click()
        chooser.value.set_files(Path(root)/'first'/'cycle.csv')
        expect(page.locator('#dataQueue li')).to_have_count(1)
        ensure_mobile_control(page,'#importDataBtn')
        page.locator('#importDataBtn').click()
        expect(page.locator('#importDataResult')).to_contain_text('已登记 1 行')
        ensure_mobile_control(page,'#importRaw')
        page.locator('#importRaw').click()
        with page.expect_file_chooser() as chooser:
            ensure_mobile_control(page,'#pickDataFile')
            page.locator('#pickDataFile').click()
        expect(page.locator('#dataQueue li')).to_have_count(2)
        chooser.value.set_files(Path(root)/'first'/'cycle.csv')
        expect(page.locator('#dataSameName')).to_contain_text('发现同名')
        expect(page.locator('#dataQueue li')).to_have_count(3)
        ensure_mobile_control(page,'#importDataBtn')
        page.locator('#importDataBtn').click()
        expect(page.locator('#importDataResult')).to_contain_text('已登记 2 个文件，跳过 1 个重复文件')
        expect(page.locator('#dataSelect option')).to_have_text(['cycle.csv','cycle.csv（2）'])
        page.get_by_role('button',name='查看原始曲线',exact=True).click()
        for i in (100,900):
            if i==900:
                ensure_mobile_control(page,'#dataSelect')
                page.locator('#dataSelect').select_option(label='cycle.csv（2）')
            page.wait_for_function('v => document.querySelector("#rawCanvas0")?._chart?.points[0].features[0]===v',arg=i)
    page.close()


def online_demo(browser, port, errors):
    page = browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce')
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    expect(page).to_have_title('FluxScope')
    ensure_mobile_control(page,'#demoRaw');expect(page.locator('#demoCard')).to_be_visible()
    ensure_mobile_control(page,'#demoRaw')
    ensure_mobile_control(page,'#demoRaw');page.locator('#demoRaw').click()
    expect(page.locator('#inputKind')).to_have_value('raw')
    expect(page.locator('#rawStatus')).to_contain_text('96 行')
    expect(page.locator('#rawCharts canvas')).to_have_count(4)
    expect(page.locator('#transport')).to_be_hidden()
    select_data_view(page,'normalized')
    expect(page.locator('#dataSelect option:checked')).to_have_text('示例 · 处理数据')
    expect(page.locator('#transport')).to_be_visible()
    set_playback_speed(page,'6');ensure_mobile_control(page,'#demoRun')
    ensure_mobile_control(page,'#demoRun');page.locator('#demoRun').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    expect(page.locator('#mainTruthLegend')).to_be_visible()
    assert page.locator('#mainChart').evaluate('c=>new Set(c._chart.points.map(p=>p.prediction)).size')>40
    select_data_view(page,'raw')
    expect(page.locator('#rawPage')).to_be_visible()
    select_data_view(page,'normalized')
    expect(page.locator('#pointCounter')).to_have_text('96')
    assert '目标值' in page.locator('#readoutTitle').get_attribute('title')
    expect(page.locator('#featureCharts')).to_contain_text('特征 A')
    ensure_mobile_control(page,'#exitDemo')
    page.locator('#exitDemo').click()
    expect(page.locator('#pointCounter')).to_have_text('0')
    ensure_mobile_control(page,'#demoRaw');expect(page.locator('#demoCard')).to_be_visible()
    expect(page.locator('#modelSelect')).to_have_value('')
    page.set_viewport_size({'width':390,'height':844})
    page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
    page.close()


def persisted_workspace(pw, port, errors):
    url=f'http://127.0.0.1:{port}/'
    def browser_context(folder):
        return pw.chromium.launch_persistent_context(folder,executable_path=os.getenv('CHROME_EXECUTABLE') or None,
            args=['--no-sandbox'],viewport={'width':1440,'height':900},reduced_motion='reduce')
    with TemporaryDirectory() as folder:
        context=browser_context(folder)
        page=context.pages[0]
        page.on('pageerror',lambda error:errors.append(str(error)))
        # Upgrade a browser with archived results from the previous site release.
        page.goto(url+'favicon.svg')
        page.evaluate("""async () => await new Promise(resolve=>{
            const r=indexedDB.open('FluxScope-browser',1);
            r.onupgradeneeded=()=>r.result.createObjectStore('runs',{keyPath:'id'});
            r.onsuccess=()=>{const d=r.result,t=d.transaction('runs','readwrite');
                t.objectStore('runs').put({id:'RUN_20000101000000000_legacy',status:'completed',request:{model:{name:'旧档案',id:'legacy'},dataset_id:'legacy'},points:[]});
                t.oncomplete=()=>{d.close();resolve();};};
        })""")
        page.goto(url)
        seen=[];page.on('filechooser',lambda chooser:seen.append(chooser))
        ensure_mobile_control(page,'#chooseLocalData')
        page.locator('#chooseLocalData').click()
        expect(page.locator('#assetsPage')).to_be_visible()
        ensure_mobile_control(page,'#importRaw')
        page.locator('#importRaw').click()
        expect(page.locator('#importRaw')).to_have_attribute('aria-pressed','true')
        assert not seen
        with page.expect_file_chooser() as choose:
            ensure_mobile_control(page,'#pickDataFile')
            page.locator('#pickDataFile').click()
        choose.value.set_files(dict(name='raw.csv',mimeType='text/csv',buffer=b'x\n21\n23\n'))
        ensure_mobile_control(page,'#importDataBtn')
        page.locator('#importDataBtn').click()
        expect(page.locator('#importDataResult')).to_contain_text('已登记 2 行')
        ensure_mobile_control(page,'#importProcessed')
        page.locator('#importProcessed').click()
        upload(page,'#importDataFile','ready.csv','time,probe,Ref\n'+'\n'.join(f'{i},{i},30' for i in range(16)),'text/csv')
        ensure_mobile_control(page,'#importDataBtn')
        page.locator('#importDataBtn').click()
        expect(page.locator('#importDataResult')).to_contain_text('已登记 16 行')
        upload(page,'#importWeightFile','memo.flux.json',json.dumps(fixture(['sensor'],[dict(id='result',label='Ref')],[28])),'application/json')
        ensure_mobile_control(page,'#importModelBtn')
        page.locator('#importModelBtn').click()
        expect(page.locator('#importModelResult')).to_contain_text('已登记')
        ensure_mobile_control(page,'[data-tab=studio]')
        page.locator('[data-tab=studio]').click()
        ensure_mobile_control(page,'#openAdvanced')
        page.locator('#openAdvanced').click()
        expect(page.locator('#environmentInfo')).to_contain_text('计算在当前浏览器运行')
        ensure_mobile_control(page,'select[data-feature=sensor]')
        page.locator('select[data-feature=sensor]').select_option('probe')
        ensure_mobile_control(page,'#closeAdvanced')
        page.locator('#closeAdvanced').click()
        ensure_mobile_control(page,'#trustedModel')
        page.locator('#trustedModel').check()
        ensure_mobile_control(page,'#startBtn')
        page.locator('#startBtn').click()
        page.wait_for_function("S.points.length>0 && S.active")
        ensure_mobile_control(page,'#pauseBtn')
        page.locator('#pauseBtn').click()
        expect(page.locator('#pauseBtn')).to_contain_text('继续')
        ensure_mobile_control(page,'#stopBtn')
        page.locator('#stopBtn').click()
        expect(page.locator('#endRunDialog')).to_be_visible()
        page.get_by_role('button',name='取消',exact=True).click()
        expect(page.locator('#pauseBtn')).to_contain_text('继续')
        ensure_mobile_control(page,'#pauseBtn')
        page.locator('#pauseBtn').click()
        expect(page.locator('#pauseBtn')).to_contain_text('暂停')
        ensure_mobile_control(page,'#stopBtn')
        page.locator('#stopBtn').click()
        page.get_by_role('button',name='确认结束').click()
        expect(page.locator('#transportTitle')).to_contain_text('已结束')
        expect(page.locator('#pauseBtn')).to_be_disabled()
        assert 0<int(page.locator('#pointCounter').inner_text())<16
        blocked=page.evaluate("""async () => (await fetch('/api/control',{body:JSON.stringify({id:S.run,paused:false})})).ok""")
        assert not blocked
        set_playback_speed(page,'6')
        ensure_mobile_control(page,'#startBtn')
        page.locator('#startBtn').click()
        expect(page.locator('#transportTitle')).to_have_text('推理完成')
        expect(page.locator('#pointCounter')).to_have_text('16')
        context.close()
        context=browser_context(folder)
        page=context.pages[0]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(url)
        expect(page.locator('#dataSelect option:checked')).to_have_text('ready.csv')
        expect(page.locator('#weightSelect option:checked')).to_have_text('memo.flux.json')
        expect(page.locator('#trustedModel')).not_to_be_checked()
        ensure_mobile_control(page,'#openAdvanced')
        page.locator('#openAdvanced').click()
        expect(page.locator('select[data-feature=sensor]')).to_have_value('probe')
        ensure_mobile_control(page,'#closeAdvanced')
        page.locator('#closeAdvanced').click()
        ensure_mobile_control(page,'[data-tab=history]')
        page.locator('[data-tab=history]').click()
        expect(page.locator('#historyList')).to_contain_text('旧档案')
        expect(page.locator('[data-load-run]')).to_have_count(3)
        ensure_mobile_control(page,'[data-load-run]')
        page.locator('[data-load-run]').first.click()
        expect(page.locator('#pointCounter')).to_have_text('16')
        expect(page.locator('#lcdValue')).to_have_text('28')
        # Restored binary resources support a new run and raw preview, not only image playback.
        ensure_mobile_control(page,'#trustedModel')
        page.locator('#trustedModel').check()
        set_playback_speed(page,'6')
        ensure_mobile_control(page,'#startBtn')
        page.locator('#startBtn').click()
        expect(page.locator('#transportTitle')).to_have_text('推理完成')
        select_data_view(page,'raw')
        expect(page.locator('#rawStatus')).to_contain_text('raw.csv')
        page.wait_for_function("document.querySelector('#rawCanvas0')?._chart?.points.at(-1).features[0]===23")
        ensure_mobile_control(page,'[data-tab=assets]')
        page.locator('[data-tab=assets]').click()
        page.once('dialog',lambda d:d.accept())
        ensure_mobile_control(page,'#clearBrowserResources')
        page.locator('#clearBrowserResources').click()
        ensure_mobile_control(page,'[data-tab=history]')
        page.locator('[data-tab=history]').click()
        expect(page.locator('[data-load-run]')).to_have_count(4)
        context.close()


def refinement_design(browser, port, errors):
    page=browser.new_page(viewport={'width':1440,'height':900},reduced_motion='reduce')
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{port}/')
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    a=page.locator('#importDataCard').bounding_box()
    b=page.locator('#importModelCard').bounding_box()
    assert abs(a['height']-b['height'])<1 and abs(a['width']-b['width'])<1,(a,b)
    picks=[page.locator(card+' .dropzone').bounding_box() for card in ['#importDataCard','#importModelCard']]
    assert abs(picks[0]['y']-picks[1]['y'])<2 and abs(picks[0]['height']-picks[1]['height'])<2,picks
    for selector,card,picker in [('#importModelBtn',b,picks[1]),('#importDataBtn',a,picks[0])]:
        button=page.locator(selector).bounding_box()
        assert button['y']>=picker['y']+picker['height'] and button['y']+button['height']<=card['y']+card['height'],button
    ensure_mobile_control(page,'[data-tab=studio]')
    page.locator('[data-tab=studio]').click()
    set_playback_speed(page,'6');ensure_mobile_control(page,'#demoRun')
    ensure_mobile_control(page,'#demoRun');page.locator('#demoRun').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    ensure_mobile_control(page,'#targetDisplay')
    page.locator('#targetDisplay').select_option('ratioPercent')
    expect(page.locator('#lcdValue')).to_have_text('4128.925')
    expect(page.locator('#lcdUnit')).to_have_text('%')
    expect(page.locator('#inputSignalNote')).to_have_count(0)
    assert page.evaluate('S.signalValueNote')=='显示文件中的处理数值'
    assert page.locator('#featureCanvas1').evaluate("c=>c._chart.yScale.ticks.some(t=>t.label==='0'&&t.value===0)")
    assert page.evaluate("""()=>{
      const s=scaleLabels(1e-10,7e-9,4), n=scaleLabels(1e12,1e12+.005,4), p=scaleLabels(0,100,4);
      return s.ticks.every(t=>t.label!=='0'&&t.label.includes('e')) && n.base===1e12 &&
        n.ticks.length===5 && p.ticks.map(t=>t.label).join(',')==='100,75,50,25,0';
    }""")
    for w in (1440,800,390,320):
        page.set_viewport_size({'width':w,'height':900})
        page.wait_for_function("document.documentElement.scrollWidth<=innerWidth+1")
        page.wait_for_function("""()=>{
          const value=document.querySelector('#lcdValue'),unit=document.querySelector('#lcdUnit'),box=value.parentElement;
          const a=value.getBoundingClientRect(),b=unit.getBoundingClientRect(),c=box.getBoundingClientRect();
          return a.left>=c.left-1&&a.right<=c.right+1&&b.left>=c.left-1&&b.right<=c.right+1;
        }""")
    ensure_mobile_control(page,'#featureCharts .signal-detail')
    if page.evaluate('signalPageCapacity()')==1:
        page.locator('#signalNext').click()
        page.wait_for_function('S.signalView.visible[0].i===1')
        page.locator('#featureCharts .signal-detail').first.click()
    else:
        page.locator('#featureCharts .signal-detail').nth(1).click()
    page.wait_for_function('S.signalDetail.feature.i===1')
    expect(page.locator('#signalDialog')).to_be_visible()
    for id in ('detailFull','saveSignalPlot','detailZoomSelect','detailZoomIn','detailZoomBack','detailZoomReset'):
        node=page.locator('#'+id)
        assert node.get_attribute('title') and node.get_attribute('aria-label')
        expect(node.locator('svg')).to_have_count(1)
    page.wait_for_function("document.querySelector('#signalDetailCanvas')._chart?.yScale.ticks.some(t=>t.label==='0'&&t.value===0)")
    page.close()


def parquet_import(browser,port,errors):
    page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True,reduced_motion='reduce')
    page.on('pageerror',lambda error:errors.append(str(error)))
    requested=[];page.on('request',lambda req:requested.append(req.url))
    url=f'http://127.0.0.1:{port}/'
    page.goto(url)
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    for width in (1440,390):
        page.set_viewport_size({'width':width,'height':900})
        # Resize switches the real mobile workspace in a resize/RAF callback.
        # Measure all four boxes in one frame, after fonts/layout settle; do not mix modes.
        page.evaluate('async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}')
        for container, caption in (('#importDataCard .dropzone','#dataFileCaption'),('#importModelCard .dropzone','#modelFileCaption')):
            box,lbl,btn,txt=page.locator(container).evaluate('(e,caption)=>[e,e.querySelector(caption),e.querySelector(".picker-row button"),e.querySelector(".picker-row>span")].map(n=>{const r=n.getBoundingClientRect();return {x:r.x,width:r.width}})',caption)
            assert abs((btn['x']+txt['x']+txt['width'])/2-(box['x']+box['width']/2))<1.5
            assert abs(lbl['x']+lbl['width']/2-(box['x']+box['width']/2))<1.5
    assert not any(x.endswith('/parquet-worker.js') for x in requested)
    page.set_viewport_size({'width':1440,'height':900})
    expect(page.locator('#importDataFile')).to_have_attribute('accept',re.compile(r'\.parquet'))
    expect(page.locator('#dataImportHelp')).to_contain_text('Parquet')
    fixture_path=Path(__file__).resolve().parent/'fixtures/flat-parquet.json'
    blobs=json.loads(fixture_path.read_text())
    def select_file(name):
        return dict(name=name,mimeType='application/vnd.apache.parquet',buffer=base64.b64decode(blobs[name]))
    ensure_mobile_control(page,'#importRaw')
    page.locator('#importRaw').click()
    with page.expect_file_chooser() as chooser:
        ensure_mobile_control(page,'#pickDataFile')
        page.locator('#pickDataFile').click()
    chooser.value.set_files(select_file('raw-snappy.parquet'))
    expect(page.locator('#dataFileStatus')).to_have_text('已选 1 个文件')
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 3 行')
    page.get_by_role('button',name='查看原始曲线',exact=True).click()
    expect(page.locator('#rawCharts canvas')).to_have_count(2)
    page.wait_for_function("document.querySelector('#rawCanvas1')?._chart?.points.length===3")
    assert page.locator('#rawCanvas1').evaluate('c=>c._chart.points.map(x=>x.features[0])')==[37.5,None,41.5]
    ensure_mobile_control(page,'[data-tab=assets]')
    page.locator('[data-tab=assets]').click()
    ensure_mobile_control(page,'#importProcessed')
    page.locator('#importProcessed').click()
    page.locator('#importDataFile').set_input_files([select_file('ready-zstd.parquet'),select_file('ready-gzip.parquet'),
        dict(name='broken.parquet',mimeType='application/vnd.apache.parquet',buffer=b'invalid parquet')])
    ensure_mobile_control(page,'#importDataBtn')
    page.locator('#importDataBtn').click()
    expect(page.locator('#importDataResult')).to_contain_text('已登记 2 个文件，1 个未登记')
    expect(page.locator('#importDataResult')).to_contain_text('无法读取 Parquet')
    upload(page,'#importWeightFile','parquet-test.flux.json',json.dumps(fixture(['obs'],[dict(id='ref',label='Ref')],[33])),'application/json')
    ensure_mobile_control(page,'#importModelBtn')
    page.locator('#importModelBtn').click()
    expect(page.locator('#importModelResult')).to_contain_text('已登记')
    page.get_by_role('button',name='前往预测').click()
    ensure_mobile_control(page,'#dataSelect')
    page.locator('#dataSelect').select_option(label='ready-zstd.parquet')
    ensure_mobile_control(page,'#trustedModel')
    page.locator('#trustedModel').check()
    set_playback_speed(page,'6')
    ensure_mobile_control(page,'#startBtn')
    page.locator('#startBtn').click()
    expect(page.locator('#transportTitle')).to_have_text('推理完成')
    expect(page.locator('#lcdValue')).to_have_text('33')
    expect(page.locator('#truthValue')).to_have_text('40')
    ensure_mobile_control(page,'#openResults')
    page.locator('#openResults').click()
    with page.expect_download() as item:
        ensure_mobile_control(page,'#downloadCsv')
        page.locator('#downloadCsv').click()
    rows=list(csv.DictReader(io.StringIO(item.value.path().read_text(encoding='utf-8-sig'))))
    assert [float(r['input.1.obs']) for r in rows]==[0,21.25,39.75]
    page.reload()
    expect(page.locator('#dataSelect option:checked')).to_have_text('ready-zstd.parquet')
    select_data_view(page,'raw')
    expect(page.locator('#rawStatus')).to_contain_text('raw-snappy.parquet')
    expect(page.locator('#rawCharts canvas')).to_have_count(2)
    assert any(x.endswith('/parquet-worker.js') for x in requested)
    assert all(x.startswith(url) for x in requested)
    page.close()


def main():
    root=Path(__file__).resolve().parents[1]
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(root/'site')))
    Thread(target=server.serve_forever,daemon=True).start()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROME_EXECUTABLE') or None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
        errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(f'http://127.0.0.1:{server.server_port}/')
        expect(page.locator('#chartEmpty')).to_contain_text('导入数据和模型后开始')
        expect(page.locator('#chartEmpty')).not_to_contain_text('GRU')
        expect(page.locator('#chartHeading')).to_have_text('预测轨迹')
        ensure_mobile_control(page,'[data-tab="assets"]')
        page.locator('[data-tab="assets"]').click()
        upload(page,'#importWeightFile','dual.flux.json',json.dumps(fixture()),'application/json')
        ensure_mobile_control(page,'#importModelBtn')
        page.locator('#importModelBtn').click()
        expect(page.locator('#importModelResult')).to_contain_text('已登记')
        upload(page,'#importDataFile','four.csv','time,p,ambient,load,speed,Temp,Energy,extra\n0,3,4,5,6,24,0,\n1,6,7,8,9,22,4,\n2,3,4,5,6,26,6,\n','text/csv')
        ensure_mobile_control(page,'#importDataBtn')
        page.locator('#importDataBtn').click()
        expect(page.locator('#importDataResult')).to_contain_text('已登记 3 行')
        ensure_mobile_control(page,'[data-tab="studio"]')
        page.locator('[data-tab="studio"]').click()
        expect(page.locator('#startBtn')).to_be_disabled()
        expect(page.locator('#dataNote')).to_contain_text('pressure')
        ensure_mobile_control(page,'#openAdvanced')
        page.locator('#openAdvanced').click()
        expect(page.locator('#featureMapping select')).to_have_count(4)
        expect(page.locator('select[data-feature="speed"]')).to_have_value('speed')
        expect(page.locator('select[data-feature="pressure"]')).to_have_value('')
        ensure_mobile_control(page,'select[data-feature="pressure"]')
        page.locator('select[data-feature="pressure"]').select_option('load')
        expect(page.locator('#mappingStatus')).to_contain_text('不同')
        ensure_mobile_control(page,'select[data-feature="pressure"]')
        page.locator('select[data-feature="pressure"]').select_option('p')
        expect(page.locator('.target-binding[data-target="Temp"] select')).to_have_value('Temp')
        expect(page.locator('.target-binding[data-target="Energy"] select')).to_have_value('Energy')
        ensure_mobile_control(page,'.target-binding[data-target="Energy"] select')
        page.locator('.target-binding[data-target="Energy"] select').select_option('')
        ensure_mobile_control(page,'#closeAdvanced')
        page.locator('#closeAdvanced').click()
        expect(page.locator('#featureCharts canvas')).to_have_count(4)
        expect(page.locator('#signalControls')).to_be_hidden()
        expect(page.locator('#readoutTitle')).to_have_text('当前预测');assert '排气温度' in page.locator('#readoutTitle').get_attribute('title')
        expect(page.locator('#featureCharts')).to_contain_text('pressure ← p')
        # Exercise calibrated model units explicitly, preserving the original numerical checks.
        page.locator('#targetFocus').select_option('Energy');page.locator('#targetDisplay').select_option('declared');page.locator('#targetFocus').select_option('Temp')
        expect(page.locator('#extraTargets h3')).to_contain_text('能耗 预测轨迹 · kWh')
        ensure_mobile_control(page,'#trustedModel')
        page.locator('#trustedModel').check()
        set_playback_speed(page,'6')
        ensure_mobile_control(page,'#startBtn')
        page.locator('#startBtn').click()
        expect(page.locator('#transportTitle')).to_have_text('推理完成')
        expect(page.locator('#lcdValue')).to_have_text('24')
        expect(page.locator('#lcdUnit')).to_have_text('°C')
        expect(page.locator('#targetMetrics0')).to_contain_text('已评分 0 点')
        expect(page.locator('#targetMetrics0')).to_contain_text('预测 6 kWh')
        expect(page.locator('#rmseValue')).to_have_text('2')
        expect(page.locator('#mainTruthLegend')).to_be_visible()
        expect(page.locator('#mainTruthLegend')).to_be_visible()
        expect(page.locator('#targetTruthLegend0')).to_be_hidden()
        expect(page.locator('#targetSource0')).to_have_text('未绑定真值 · 仅预测')
        ensure_mobile_control(page,'#targetFocus')
        page.locator('#targetFocus').select_option('Energy')
        expect(page.locator('#readoutTitle')).to_have_text('当前预测');assert '能耗' in page.locator('#readoutTitle').get_attribute('title')
        expect(page.locator('#lcdValue')).to_have_text('6')
        expect(page.locator('#lcdUnit')).to_have_text('kWh')
        expect(page.locator('#rmseValue')).to_have_text('—')
        expect(page.locator('#mainTruthLegend')).to_be_visible()
        expect(page.locator('#mainTruthLegend')).to_be_disabled()
        ensure_mobile_control(page,'#openOtherTargets')
        page.locator('#openOtherTargets').click()
        expect(page.locator('#targetTruthLegend0')).to_be_visible()
        page.locator('#targetCanvas0').evaluate("el => el.scrollIntoView({block:'center'})")
        ensure_mobile_control(page,'#targetCanvas0')
        page.locator('#targetCanvas0').press('ArrowLeft')
        expect(page.locator('#targetMetrics0')).to_contain_text('Index #2')
        expect(page.locator('#targetMetrics0')).to_contain_text('预测 24 °C · 真值 22 °C')
        expect(page.locator('#targetInspect')).to_contain_text('Index #2 · 预测 6 kWh')
        ensure_mobile_control(page,'#targetCanvas0')
        page.locator('#targetCanvas0').press('Escape')
        expect(page.locator('#targetInspect')).to_be_hidden()
        expect(page.locator('#otherTargetsDialog')).not_to_be_visible()
        page.wait_for_function("document.getElementById('mainChart')._chart?.points.length === 3")
        assert page.locator('#mainChart').bounding_box()['height'] > 120
        with page.expect_download(timeout=8000) as image:
            ensure_mobile_control(page,'#saveChart')
            ensure_mobile_control(page,'#saveChart');page.locator('#saveChart').click()
        assert image.value.suggested_filename.endswith('_Energy.png')
        assert image.value.path().read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
        ensure_mobile_control(page,'#targetFocus')
        page.locator('#targetFocus').select_option('Temp')
        expect(page.locator('#rmseValue')).to_have_text('2')
        ensure_mobile_control(page,'#openResults')
        page.locator('#openResults').click()
        with page.expect_download() as downloaded:
            ensure_mobile_control(page,'#downloadCsv')
            page.locator('#downloadCsv').click()
        path=downloaded.value.path()
        rows=list(csv.DictReader(io.StringIO(path.read_text(encoding='utf-8-sig'))))
        assert len(rows)==3
        assert rows[1]['output.Temp.is_scored']=='true'
        assert rows[1]['output.Energy.is_scored']=='false'
        assert rows[1]['output.Energy.prediction']=='6'
        assert rows[1]['input.4.pressure']=='6'
        ensure_mobile_control(page,'#closeResults')
        page.locator('#closeResults').click()
        ensure_mobile_control(page,'[data-tab="history"]')
        page.locator('[data-tab="history"]').click()
        ensure_mobile_control(page,'[data-load-run]')
        page.locator('[data-load-run]').first.click()
        expect(page.locator('#extraTargets h3')).to_have_count(1)
        expect(page.locator('#targetMetrics0')).to_contain_text('预测 6 kWh')
        ensure_mobile_control(page,'#openOtherTargets')
        page.locator('#openOtherTargets').click()
        for w in (1440, 800, 390):
            page.set_viewport_size({'width':w,'height':900})
            page.wait_for_function("document.documentElement.scrollWidth <= innerWidth+1")
            assert page.locator('#targetCanvas0').bounding_box()['width']>100
        ensure_mobile_control(page,'#closeOtherTargets')
        page.locator('#closeOtherTargets').click()
        file_pickers_and_raw_view(browser, server.server_port, errors)
        batch_import(browser, server.server_port, errors)
        matching_file_metadata(browser, server.server_port, errors)
        online_demo(browser, server.server_port, errors)
        refinement_design(browser, server.server_port, errors)
        parquet_import(browser, server.server_port, errors)
        many_targets(browser, server.server_port, errors)
        axis_and_display(browser, server.server_port, errors)
        chart_detail(browser, server.server_port, errors)
        for width in (10, 30):
            many_signals(browser, server.server_port, width, errors)
        persisted_workspace(pw, server.server_port, errors)
        assert not errors,errors
        browser.close()
    server.shutdown()
    report=Path(__file__).resolve().parents[1]/'reports/BROWSER_VALIDATION.json'
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text(json.dumps({'status':'PASS','page_errors':errors,
        'coverage':['file_import','model_import','missing_and_zero_values','multi_target',
                    'unlabelled_prediction','raw_columns','parquet','demo','chart_cursor_zoom_export',
                    'adaptive_10_30_inputs','history_persistence','responsive_layout']}),encoding='utf-8')


if __name__=='__main__':
    main()
