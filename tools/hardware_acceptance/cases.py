"""Real portal actions; every case runs in a fresh browser context."""
from urllib.parse import urlsplit
import base64
import csv
import io
import json
import math
import secrets
import time
import zipfile

from .core import SkipCase, check, digest, fingerprint
from .fixtures import model_and_csv


def ready(page):
    page.wait_for_function('typeof S!=="undefined"&&!!window.FluxExperimentTools', polling=100, timeout=30000)


def tools(page, tab):
    if not page.locator('#experimentTools').is_visible():
        page.click('#experimentToolsOpen')
    page.click('[data-tool-tab="' + tab + '"]')


def close_tools(page):
    if page.locator('#experimentTools').is_visible():
        page.keyboard.press('Escape')


def import_model(page, label):
    close_tools(page)
    page.locator('[data-tab=assets]').click()
    if page.locator('#importExistingModel').is_visible():
        page.select_option('#importExistingModel', '')
    n = page.evaluate('S.catalog.weights.length')
    model, _ = model_and_csv(label)
    page.locator('#importModelName').fill(label)
    page.locator('#importWeightFile').set_input_files(
        {'name': label + '.flux.json', 'mimeType': 'application/json', 'buffer': model})
    page.click('#importModelBtn')
    page.wait_for_function('(n)=>S.catalog.weights.length===n+1', arg=n)
    return page.evaluate('S.catalog.weights.at(-1).id')


def select_weight(page, wid):
    close_tools(page)
    page.locator('[data-tab=studio]').click()
    mid = page.evaluate('(id)=>S.catalog.weights.find(w=>w.id===id)?.model_id', wid)
    check(mid, '构造模型不在本浏览器目录')
    page.select_option('#modelSelect', mid)
    page.select_option('#weightSelect', wid)


def setup_synthetic(ctx, page, run=False):
    ctx.open(page)
    ready(page)
    _, raw = model_and_csv()
    page.click('#chooseLocalData')
    page.click('#importProcessed')
    page.locator('#importDataFile').set_input_files(
        {'name': 'acceptance.csv', 'mimeType': 'text/csv', 'buffer': raw})
    page.click('#importDataBtn')
    page.wait_for_function('S.catalog.datasets.length===1')
    wid = import_model(page, 'Acceptance-A')
    select_weight(page, wid)
    configure_synthetic_truth(page)
    page.locator('#trustedModel').check()
    page.locator('#speedRange').press('End')
    if run:
        page.click('#startBtn')
        page.wait_for_function('S.points.length===128&&!S.active', timeout=30000)
        verify_synthetic(page)
    return wid


def configure_synthetic_truth(page):
    page.click('#openAdvanced')
    page.select_option('#timeColumn', 'time')
    page.locator('#targetMappings .truth-column').nth(0).select_option('truth_pressure')
    page.locator('#targetMappings .truth-factor').nth(0).fill('1')
    page.locator('#targetMappings .truth-column').nth(1).select_option('')
    page.locator('#warmup').fill('0')
    page.click('#closeAdvanced')


def verify_synthetic(page, run=None):
    if run:
        points = page.evaluate('(id)=>api("/api/events?id="+id).then(x=>x.points)', run)
    else:
        points = page.evaluate('S.points')
    check(len(points) == 128, '构造模型输出点数不符')
    check(all(abs(p['prediction'] - 2.5) < 1e-6 for p in points), '独立预期压力输出不符')
    errors = [2.5 - (2 if i % 2 == 0 else 4) for i in range(128)]
    check(math.isclose(math.sqrt(sum(e*e for e in errors)/128), math.sqrt(1.25)),
          '独立误差预期错误')
    # Compare the product's metrics as well as the actual predictions.
    summary = page.evaluate('(id)=>id?api("/api/run?id="+id).then(x=>x.summary):S.summary', run)
    metrics = summary.get('target_metrics', {}).get('pressure_hat', summary)
    check(math.isclose(metrics['RMSE'], math.sqrt(1.25), rel_tol=1e-6)
          and math.isclose(metrics['MAE'], 1, rel_tol=1e-6), '实际评分与独立预期不符')


def sd_ready(ctx, page):
    ctx.expect()(page.locator('#sdDialog')).to_have_attribute('aria-busy', 'false', timeout=60000)


def sd_open(ctx, page):
    if not page.locator('#sdDialog').is_visible():
        page.click('#sdOpen')
    sd_ready(ctx, page)


def restore_sd(ctx, page, before):
    sd_open(ctx, page)
    now = ctx.device.read('/api/sd/status')
    if before.get('ejected') and not now.get('ejected'):
        page.click('#sdEject')
        sd_ready(ctx, page)
    elif not before.get('ejected') and not now.get('mounted'):
        page.click('#sdRemount')
        sd_ready(ctx, page)
    now = ctx.device.read('/api/sd/status')
    check(not now.get('busy') and bool(now.get('ejected')) == bool(before.get('ejected')),
          'SD运行状态恢复失败')
    ctx.details['sd_final'] = {k: now.get(k) for k in ('mounted', 'ejected', 'busy')}
    ctx.dirty = False


def startup(ctx):
    for width in (375, 1440):
        with ctx.page('F01-' + str(width), width=width) as (page, _):
            page.route('**/app.js*', lambda r: r.fulfill(status=503, body='Synthetic unavailable script',
                                                       content_type='application/javascript'))
            ctx.open(page)
            ctx.expect()(page.locator('#workbenchLoading')).to_contain_text('加载失败')
            page.wait_for_timeout(9000)  # Includes at least one 8-second heartbeat.
            ctx.expect()(page.locator('#workbenchLoading')).to_contain_text('加载失败')
            if ctx.args.screenshots:
                page.screenshot(path=str(ctx.evidence.path / ('F01-' + str(width) + '-failed.png')))
            page.evaluate('sessionStorage.setItem("acceptance-marker","retained")')
            page.unroute('**/app.js*')
            page.reload(wait_until='domcontentloaded')
            ready(page)
            ctx.expect()(page.locator('#workbenchLoading')).to_have_count(0)
            check(page.evaluate('sessionStorage.getItem("acceptance-marker")') == 'retained',
                  '普通刷新丢失会话状态')
    return {'widths': [375, 1440], 'fault_injection': 'only app.js returns HTTP 503 in test browser'}


def queue(ctx):
    with ctx.page('F03') as (p, _):
        p.on('dialog', lambda d: d.accept() if '删除' in d.message or '移除' in d.message else d.dismiss())
        a = setup_synthetic(ctx, p)
        b = import_model(p, 'Acceptance-B')
        plans = {}
        for label, wid in [('A', a), ('B', b)]:
            select_weight(p, wid)
            configure_synthetic_truth(p)
            p.locator('#trustedModel').check()
            tools(p, 'plans')
            p.select_option('#savedPlan', '')
            p.locator('#planName').fill('Acceptance-' + label)
            for box in p.locator('#planModels input').all():
                box.uncheck()
            p.locator('#planModels input[value="' + wid + '"]').check()
            p.click('#savePlan')
            plans[label] = p.locator('#savedPlan').input_value()
            p.click('#enqueuePlan')
        select_weight(p, a)
        p.locator('[data-tab=assets]').click()
        p.click('#archiveImportedWeight')
        p.wait_for_function('(id)=>!S.catalog.weights.some(w=>w.id===id)', arg=a)
        tools(p, 'queue')
        p.select_option('#queuePolicy', 'stop')
        p.click('#queueStart')
        p.wait_for_function('!FluxExperimentTools.state.queue')
        rows = p.evaluate('FluxExperimentTools.state.jobs')
        check([x['status'] for x in rows] == ['failed', 'waiting'] and not rows[0].get('run'),
              '停止策略没有保留下一等待项或错误项创建了任务')
        check('连接中断' not in rows[0].get('error', ''), '本地资源错误被误报连接中断')
        p.click('#queueStart')
        p.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs[1].status==="completed"', timeout=30000)
        first = p.evaluate('FluxExperimentTools.state.jobs[1].run')
        verify_synthetic(p, first)
        p.locator('[data-retry="0"]').click()
        tools(p, 'plans')
        p.select_option('#savedPlan', plans['B'])
        p.click('#enqueuePlan')
        tools(p, 'queue')
        p.select_option('#queuePolicy', 'continue')
        p.click('#queueStart')
        p.wait_for_function('!FluxExperimentTools.state.queue&&FluxExperimentTools.state.jobs[2].status==="completed"', timeout=30000)
        rows = p.evaluate('FluxExperimentTools.state.jobs')
        check([r['status'] for r in rows] == ['failed', 'completed', 'completed'], '继续策略结果错误')
        check(not rows[0].get('run') and rows[2]['run'] != first, '出现重复/错误任务身份')
        verify_synthetic(p, rows[2]['run'])
        ctx.expect()(p.locator('#queueStop')).to_be_disabled()
        check(len(p.evaluate('api("/api/history")')) == 2, '实际执行次数不符')
    return {'synthetic_rows': 128, 'independent_RMSE': math.sqrt(1.25), 'successful_runs': 2}


def initialization(ctx):
    with ctx.page('F04-init', width=375, height=812) as (p, _):
        p.add_init_script('''(()=>{const original=fetch;window.__held=false;let release;
        const gate=new Promise(r=>release=r);window.__release=release;let released=false;
        window.__releaseAll=()=>{released=true;release()};window.fetch=async(...args)=>{
        const response=await original(...args);const path=new URL(typeof args[0]==='string'?args[0]:args[0].url,location.href).pathname;
        if(path==='/api/device/status'&&!released){window.__held=true;await gate}return response}})()''')
        for attempt in range(2):
            if attempt:
                p.reload(wait_until='domcontentloaded')
            else:
                ctx.open(p, '/compute.html?job=' + '0'*32)
            p.wait_for_function('window.__held')
            for ident in ('resume', 'compute-token', 'connect-compute', 'node-select',
                          'node-probe', 'node-auto', 'forget-compute'):
                ctx.expect()(p.locator('#' + ident)).to_be_disabled()
            p.evaluate('window.__releaseAll()')
            p.wait_for_function('typeof initializing!=="undefined"&&!initializing')
            check(p.locator('#resume').is_disabled() == p.evaluate('busy||polling'),
                  '查询按钮与实际初始化/忙碌状态不一致')
            p.wait_for_function('!busy&&!polling', timeout=180000)
    return {'first_and_reload_locked': True, 'gate': 'delivery of actual device responses, all waiters released'}


def cloud_auth(ctx, page, job):
    if not ctx.secret:
        raise SkipCase('需要本机环境变量或不回显标准输入提供推理授权')
    check(isinstance(job, str) and len(job) == 32 and all(c in '0123456789abcdef' for c in job), '任务ID须为32位小写十六进制')
    ctx.open(page, '/compute.html?job=' + job)
    ctx.expect()(page.locator('#compute-token')).to_be_enabled(timeout=180000)
    page.locator('#compute-token').fill(ctx.secret)
    page.click('#connect-compute')
    ctx.expect()(page.locator('#connect-compute')).to_be_enabled(timeout=180000)
    check(page.evaluate('ready'), '推理授权尚未就绪')


def cloud_query(ctx):
    config = ctx.config.get('cloud', {})
    rows = config.get('soc_rows', 0)
    if not isinstance(rows, int) or rows <= 0:
        raise SkipCase('需要已完成SOC任务的独立预期行数 cloud.soc_rows')
    with ctx.page('F04-query') as (p, _):
        job = config['soc_job']
        cloud_auth(ctx, p, job)
        for i in range(2):
            if i:
                p.reload(wait_until='domcontentloaded')
                ctx.expect()(p.locator('#resume')).to_be_enabled(timeout=180000)
                check(p.locator('#compute-token').input_value() == ctx.secret, '同标签页授权没有恢复')
            p.click('#resume')
            p.wait_for_function('!!result&&!busy&&!polling', timeout=180000)
            check(p.evaluate('job') == job and p.evaluate('result.full_rows') == rows,
                  '查询的原任务或完整行数不符')
            check('请切换原节点' not in p.locator('#message').inner_text(), '初始化后仍误报节点错误')
    return {'queries': 2, 'expected_rows': rows, 'new_remote_runs': 0}


def soh_history(ctx):
    cfg = ctx.config.get('cloud', {})
    n, name = cfg.get('soh_points', 0), cfg.get('soh_weight_name', '')
    if not isinstance(n, int) or n <= 0 or not name:
        raise SkipCase('需要本机填写原SOH预期点数和完整权重原名')
    with ctx.page('F02-reconnect') as (p, context):
        cloud_auth(ctx, p, cfg['soh_job'])  # New tab/context gets its own authorization.
        p.click('#resume')
        p.wait_for_url('**/fluxscope/?run=*&profile=soh', timeout=480000)
        p.wait_for_function('(n)=>window.sohProfile?.state?.received?.length===n', arg=n, timeout=60000)
        value = p.evaluate('({name:sohProfile.state.weight.name,selected:document.getElementById("weightSelect").selectedOptions[0].textContent,title:document.getElementById("weightSelect").title,models:S.catalog.models.length,weights:S.catalog.weights.length,canRun:sohProfile.state.canRun})')
        check(value['name'] == value['selected'] == value['title'] == name, '历史原权重名称不符')
        check(value['models'] == value['weights'] == 0 and not value['canRun'], '历史元信息错误授予执行能力')
        ctx.expect()(p.locator('#startBtn')).to_be_disabled()
        for width in (320, 375, 680, 768, 1024, 1440):
            p.set_viewport_size({'width': width, 'height': 900})
            check(p.evaluate('document.documentElement.scrollWidth<=innerWidth+1'), 'SOH布局横向溢出')
        p.set_viewport_size({'width': 375, 'height': 812})
        p.locator('.mobile-head-actions button', has_text='参数').click()
        ctx.expect()(p.locator('#weightSelect')).to_be_visible()
        p.keyboard.press('Escape')
        before = p.evaluate('({run:S.run,points:S.points,received:sohProfile.state.received})')
        failures = []
        p.on('requestfailed', lambda r: failures.append(1) if urlsplit(r.url).path == '/api/device/status' else None)
        context.set_offline(True)
        # Relative /api paths can be handled by the browser-local runtime.
        p.evaluate('async()=>{try{await fetch(new URL("/api/device/status",location.href).href)}catch{}}')
        notice = p.locator('.connection-feedback')
        ctx.expect()(notice).to_be_visible()
        retry = notice.get_by_role('button', name='重新连接', exact=True, include_hidden=True)
        retry.click()
        ctx.expect()(retry).to_be_enabled(timeout=30000)
        ctx.expect()(notice).to_be_visible()
        context.set_offline(False)
        retry.click()
        ctx.expect()(retry).to_be_enabled(timeout=90000)
        ctx.expect()(notice).not_to_be_visible()
        check(p.evaluate('({run:S.run,points:S.points,received:sohProfile.state.received})') == before,
              '恢复后原任务或完整结果变化')
        check(len(failures) >= 2 and not p.evaluate('S.active||sohProfile.state.active'),
              '没有实际穿过设备网络边界或发生重新执行')
    return {'prediction_points': n, 'full_snapshot_equal': True, 'new_remote_runs': 0,
            'original_name_sha256': digest(name.encode())}


def sd_state(ctx):
    ctx.require('sd-state')
    before = ctx.device.read('/api/sd/status')
    with ctx.page('F05') as (p, _):
        ctx.open(p)
        ctx.dirty = True
        try:
            sd_open(ctx, p)
            if not ctx.device.read('/api/sd/status').get('mounted'):
                p.click('#sdRemount')
                sd_ready(ctx, p)
            p.select_option('#sdData', '')
            p.select_option('#sdModel', '')
            ctx.expect()(p.locator('#sdLoad')).to_be_disabled()
            for selector in ('#sdData', '#sdModel'):
                values = p.locator(selector + ' option').evaluate_all('es=>es.map(e=>e.value).filter(Boolean)')
                if not values:
                    raise SkipCase('当前任务目录缺少数据或模型，无法完成单项选择验证')
                p.select_option(selector, values[0])
                ctx.expect()(p.locator('#sdLoad')).to_be_enabled()
                p.select_option(selector, '')
            p.click('#sdEject')
            sd_ready(ctx, p)
            ctx.expect()(p.locator('#sdRefresh')).to_be_disabled()
            p.click('#sdClose')
            p.reload(wait_until='domcontentloaded')
            sd_open(ctx, p)
            ctx.expect()(p.locator('#sdRefresh')).to_be_disabled()
            d = ctx.device.read('/api/sd/status')
            check(d.get('ejected') and not d.get('mounted'), '刷新隐式重新挂载已弹出的SD')
            p.click('#sdRemount')
            sd_ready(ctx, p)
            check(ctx.device.read('/api/sd/status').get('mounted'), '显式重新识别没有恢复挂载')
        finally:
            restore_sd(ctx, p, before)
    return {'none_disabled': True, 'data_and_model_only_enabled': True, 'explicit_recovery': True}


def sd_import(ctx):
    ctx.require('sd-state')
    cfg = ctx.config.get('sd', {})
    if not cfg.get('model_id'):
        raise SkipCase('需要指定SD模型ID，不能猜测哪个模型适用于当前数据')
    before = ctx.device.read('/api/sd/status')
    with ctx.page('SD-import') as (p, _):
        ctx.open(p)
        ctx.dirty = True
        try:
            sd_open(ctx, p)
            if not ctx.device.read('/api/sd/status').get('mounted'):
                p.click('#sdRemount')
                sd_ready(ctx, p)
            for ident, value in cfg.get('filters', {}).items():
                check(ident in {'sdCollection', 'sdModelType', 'sdDatasetGroup', 'sdTemp',
                                'sdCondition', 'sdKind'}, '未知SD筛选项')
                p.select_option('#' + ident, value)
                sd_ready(ctx, p)
            p.select_option('#sdData', cfg['data_id'])
            p.select_option('#sdModel', '')
            p.click('#sdLoad')
            ctx.expect()(p.locator('#sdDialog')).not_to_be_visible(timeout=120000)
            check(p.evaluate('S.catalog.datasets.length===1&&S.catalog.weights.length===0'), '单独数据导入不正确')
            sd_open(ctx, p)
            p.select_option('#sdData', '')
            p.select_option('#sdModel', cfg['model_id'])
            p.click('#sdLoad')
            ctx.expect()(p.locator('#sdDialog')).not_to_be_visible(timeout=120000)
            check(p.evaluate('S.catalog.datasets.length===1&&S.catalog.weights.length===1'), '单独模型导入不正确')
            p.locator('#trustedModel').check()
            p.click('#openAdvanced')
            if cfg.get('truth_column'):
                p.locator('#targetMappings .truth-column').nth(0).select_option(cfg['truth_column'])
                p.locator('#targetMappings .truth-factor').nth(0).fill(str(cfg.get('truth_factor', 1)))
            p.locator('#maxPoints').fill('96')
            p.click('#closeAdvanced')
            p.locator('#speedRange').press('End')
            p.click('#startBtn')
            p.wait_for_function('S.points.length===96&&!S.active', timeout=60000)
            data = p.evaluate('({points:S.points,summary:S.summary})')
            pairs = [(x['prediction'], x['truth']) for x in data['points']
                     if x.get('is_scored') is not False and isinstance(x.get('truth'), (int, float))]
            check(pairs, '指定资源没有可评分的真实值')
            expected = math.sqrt(sum((a-b)**2 for a, b in pairs) / len(pairs))
            check(math.isclose(expected, data['summary']['RMSE'], rel_tol=1e-7, abs_tol=1e-9),
                  'SD模型结果的独立RMSE不符')
        finally:
            restore_sd(ctx, p, before)
    return {'rows': 96, 'separate_imports': True, 'independent_RMSE': True}


def sd_write(ctx):
    ctx.require('sd-state', 'sd-write')
    before = ctx.device.read('/api/sd/status')
    saves = []
    with ctx.page('SD-write') as (p, _):
        def response(r):
            if urlsplit(r.url).path == '/api/sd/results' and r.request.method == 'POST':
                saves.append({**r.json(), 'request_sha': r.request.headers.get('x-content-sha256')})
        p.on('response', response)
        setup_synthetic(ctx, p, run=True)
        ctx.dirty = True
        try:
            sd_open(ctx, p)
            if not ctx.device.read('/api/sd/status').get('mounted'):
                p.click('#sdRemount')
                sd_ready(ctx, p)
            p.click('#sdEject')
            sd_ready(ctx, p)
            p.click('#sdClose')
            p.evaluate('''()=>{window.__acceptanceBodies=[];const original=XMLHttpRequest.prototype.send;
            XMLHttpRequest.prototype.send=function(body){if(body instanceof Blob){const item={};window.__acceptanceBodies.push(item);
            body.arrayBuffer().then(buffer=>{let s='';const a=new Uint8Array(buffer);for(let i=0;i<a.length;i+=8192)s+=String.fromCharCode(...a.subarray(i,i+8192));item.b64=btoa(s)})}return original.apply(this,arguments)}}''')
            p.click('#openResults')
            p.click('#sdSaveResult')
            sd_ready(ctx, p)
            ctx.expect()(p.locator('#sdStatus')).to_contain_text('已弹出')
            ctx.expect()(p.locator('#sdSaveAgain')).to_be_disabled()
            check(not saves and p.evaluate('S.points.length') == 128
                  and ctx.device.read('/api/sd/status').get('ejected'), '弹出状态下隐式写入或丢失结果')
            p.click('#sdRemount')
            sd_ready(ctx, p)
            p.click('#sdSaveAgain')
            sd_ready(ctx, p)
            ctx.expect()(p.locator('#sdStatus')).to_contain_text('结果已写入并通过校验')
            p.click('#sdSaveAgain')
            sd_ready(ctx, p)
            ctx.expect()(p.locator('#sdStatus')).to_contain_text('结果已写入并通过校验')
            p.wait_for_function('window.__acceptanceBodies.length===2&&window.__acceptanceBodies.every(x=>x.b64)')
            bodies = p.evaluate('window.__acceptanceBodies.map(x=>x.b64)')
            check(len(saves) == 2, '实际写入次数不符')
            for encoded, meta in zip(bodies, saves):
                payload = base64.b64decode(encoded)
                check(meta.get('ok') and meta['bytes'] == len(payload)
                      and meta['sha256'] == meta['request_sha'] == digest(payload), '单次写入独立校验失败')
                with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                    check(json.loads(archive.read('summary.json'))['processed'] == 128, '写卡摘要不符')
                    rows = list(csv.reader(io.StringIO(archive.read('predictions.csv').decode('utf-8-sig'))))
                    check(len(rows) == 129, '写卡CSV点数不符')
            check(saves[0]['path'] != saves[1]['path'], '重复保存覆盖已有结果')
        finally:
            # Persist only non-sensitive created paths, never ZIP bodies or real resources.
            ctx.details['created_results'] = [s.get('path') for s in saves]
            if p.locator('#sdDialog').is_visible():
                p.click('#sdClose')
            if p.locator('#closeResults').is_visible():
                p.click('#closeResults')
            restore_sd(ctx, p, before)
    return {'unique_result_files': 2, 'rows_each': 128, 'per_request_SHA_and_ZIP': True}


def configuration(ctx):
    ctx.require('server-config')
    original = ctx.device.read('/api/device/servers')
    if any(n.get('name') == '临时自动验收' and n.get('url', '').startswith('https://acceptance-')
           and n.get('url', '').endswith('.invalid') for n in original.get('items', [])):
        raise SkipCase('发现前次临时验收节点，先按原报告核对恢复，不继续创建或自动删除')
    if original.get('count', 0) >= original.get('max', 8) or original.get('active', -1) < 0:
        raise SkipCase('需要一个原活动节点及一个空闲节点位；不会删除原节点腾空间')
    marker = 'https://acceptance-' + secrets.token_hex(6) + '.invalid'
    own = None
    with ctx.page('F06') as (p, _):
        ctx.dirty = True
        ctx.evidence.data['pending_cleanup'] = {'case': 'F06', 'temporary_marker': marker,
            'original_active_node': original['active'], 'original_nodes_sha256': digest(original)}
        ctx.evidence.save()
        p.on('dialog', lambda d: d.accept() if d.message == '删除选中的服务器配置？' else d.dismiss())
        try:
            ctx.open(p, '/health.html')
            ctx.expect()(p.locator('#server-list option')).to_have_count(original['count'] + 1)
            p.click('#server-new')
            p.locator('#server-name').fill('临时自动验收')
            p.locator('#server-url').fill(marker)
            p.locator('#server-token').fill(secrets.token_urlsafe(32))
            p.click('#server-save')
            ctx.expect()(p.locator('#server-message')).to_have_text('节点已保存')
            nodes = ctx.device.read('/api/device/servers')
            own = next(n['id'] for n in nodes['items'] if n['url'] == marker)
            ctx.open(p, '/network.html')
            p.locator('#url').fill(marker)
            p.locator('#token').fill('')
            p.click('#save')
            ctx.expect()(p.locator('#message')).to_have_text('操作已完成', timeout=30000)
            nodes = ctx.device.read('/api/device/servers')
            check(next(n for n in nodes['items'] if n['id'] == own)['has_token'], '同址空值保存清除了授权')
        finally:
            # Save may have succeeded even when its acknowledgement was lost.
            nodes = ctx.device.read('/api/device/servers')
            matches = [n['id'] for n in nodes['items'] if n['url'] == marker]
            check(len(matches) <= 1, '临时节点身份存在歧义，停止自动清理')
            if matches:
                own = matches[0]
                ctx.open(p, '/health.html')
                ctx.expect()(p.locator('#server-list')).to_be_visible()
                p.select_option('#server-list', str(original['active']))
                p.click('#server-select')
                ctx.expect()(p.locator('#server-message')).to_contain_text('已切换服务器')
                p.select_option('#server-list', str(own))
                p.click('#server-delete')
                ctx.expect()(p.locator('#server-message')).to_have_text('已删除节点')
            check(ctx.device.read('/api/device/servers') == original, '原节点配置未完整恢复')
            ctx.dirty = False
            ctx.evidence.data.pop('pending_cleanup', None)
            ctx.evidence.save()
    return {'same_address_blank_preserved': True, 'original_configuration_restored': True}


def check_assets(ctx, page, assets):
    check(assets, '缺少可信网页摘要')
    for path, sha in assets.items():
        raw = page.evaluate('async path=>{const r=await fetch(new URL(path,location.origin+"/").href,{cache:"no-cache"});if(!r.ok)throw Error("asset HTTP "+r.status);return Array.from(new Uint8Array(await r.arrayBuffer()))}', path)
        check(digest(bytes(raw)) == sha, '实际网页内容与可信摘要不符：' + path)


def assets(ctx):
    with ctx.page('ASSETS') as (p, _):
        ctx.open(p)
        ready(p)
        check_assets(ctx, p, ctx.config['assets'])
    return {'verified_assets': len(ctx.config['assets'])}


def restart(ctx):
    ctx.require('restart')
    original = fingerprint(ctx.device)
    uptime = ctx.device.read('/api/device/diagnostics').get('uptime_s')
    with ctx.page('RESTART') as (p, context):
        ctx.open(p)
        ready(p)
        control = context.new_page()
        control.on('dialog', lambda d: d.accept() if d.message.startswith('重启设备？') else d.dismiss())
        ctx.open(control, '/network.html')
        control.click('#restart')
        deadline, went_down, restored = time.monotonic() + 90, False, False
        while time.monotonic() < deadline:
            p.wait_for_timeout(1000)
            try:
                d = ctx.device.read('/api/device/status')
                current_uptime = ctx.device.read('/api/device/diagnostics').get('uptime_s')
                reset = isinstance(uptime, (int, float)) and isinstance(current_uptime, (int, float)) and current_uptime < uptime
                if (went_down or reset) and d.get('build_sha') == ctx.args.expected_commit:
                    restored = True
                    break
            except Exception:
                went_down = True
        check(restored, '未观测到实际重启后的目标设备恢复')
        check(fingerprint(ctx.device) == original, '正常重启改变了配置')
        timings = []
        for _ in range(3):
            start = time.monotonic()
            p.reload(wait_until='domcontentloaded')
            ready(p)
            p.wait_for_function('!!window.FluxDeviceConnection?.verify&&!document.getElementById("workbenchLoading")', polling=100, timeout=30000)
            timings.append(round(time.monotonic() - start, 3))
        if ctx.config.get('assets'):
            check_assets(ctx, p, ctx.config['assets'])
        control.close()
    return {'normal_restart_observed': True, 'configuration_preserved': True, 'ordinary_reload_seconds': timings}


def ota(ctx):
    from .update import run_ota
    return run_ota(ctx)
