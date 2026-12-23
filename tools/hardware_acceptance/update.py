"""One-shot trusted OTA using existing health-page controls, with a durable intent journal."""
from pathlib import Path
import json
import re
import time

from .core import SkipCase, check, digest, fingerprint


def reserve_journal(directory, device_id, version, commit):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ('ota-' + digest((device_id + ':' + commit).encode()) + '.json')
    # Exclusive creation is intentional. Unknown submissions are never automatically retried.
    with path.open('x', encoding='utf-8') as stream:
        json.dump({'schema': 1, 'target_version': version, 'target_commit': commit,
                   'state': 'INSTALL_INTENT_RECORDED', 'install_attempts': 1}, stream)
        stream.flush()
        __import__('os').fsync(stream.fileno())
    return path


def run_ota(ctx):
    from .cases import ready, check_assets
    ctx.require('ota')
    cfg = ctx.config.get('ota', {})
    version, commit = cfg.get('version', ''), cfg.get('commit', '')
    check(re.fullmatch(r'\d+\.\d+\.\d+', version) and re.fullmatch(r'[0-9a-f]{40}', commit),
          'OTA目标须有独立指定的版本和完整提交')
    if not ctx.config.get('assets'):
        raise SkipCase('OTA前需要目标正式网页包的可信资产摘要，避免安装后无法完成验证')
    before = ctx.device.read('/api/device/status')
    if before.get('version') == version and before.get('build_sha') == commit:
        raise SkipCase('已运行目标构建，不重复提交OTA')
    check(not before.get('busy') and not ctx.device.read('/api/sd/status').get('busy'), '设备/SD忙碌')
    trust = ctx.device.read('/api/device/ota/status')
    check(trust.get('ota_supported') and trust.get('ota_trust_ready') and not trust.get('busy'),
          '设备不具备空闲且可信的OTA条件')
    original = fingerprint(ctx.device)
    states, starts = [], []
    journal = None
    with ctx.page('OTA') as (cached, context):
        ctx.open(cached)
        ready(cached)
        cached.wait_for_function('!!window.FluxDeviceConnection?.verify', polling=100)
        health = context.new_page()
        def record_request(request):
            if request.url == ctx.device.base + '/api/device/ota/start':
                starts.append(request.post_data_json)
        health.on('request', record_request)
        def dialog(d):
            if d.message.startswith('确认同时安装已校验的固件和工作台网页'):
                d.accept()
            else:
                d.dismiss()
        health.on('dialog', dialog)
        started = time.monotonic()
        try:
            ctx.open(health, '/health.html')
            health.wait_for_function('(v)=>document.getElementById("device-version").textContent.includes(v)',
                                     arg=before['version'], polling=100, timeout=30000)
            # Initial health refresh can re-render button state while a check starts.
            # Observe the accepted GET (the existing check API) and actual terminal state.
            with health.expect_response(lambda r: r.url == ctx.device.base + '/api/device/ota/check'
                                         and r.request.method == 'GET', timeout=15000) as checked:
                health.click('#ota-check')
            check(checked.value.ok, '设备未接受OTA检查；不重提安装')
            deadline = time.monotonic() + 120
            while True:
                available = ctx.device.read('/api/device/ota/status')
                if available.get('state') in {'available', 'up-to-date', 'failed'}:
                    break
                check(time.monotonic() < deadline, 'OTA检查未在期限内完成')
                health.wait_for_timeout(500)
            check(available.get('state') == 'available' and available.get('latest_version') == version
                  and available.get('commit') == commit, '设备发现的签名更新不是指定目标')
            try:
                journal = reserve_journal(ctx.args.state_dir, ctx.args.expected_device_id, version, commit)
            except FileExistsError:
                raise SkipCase('该设备/目标已有安装意图记录；先人工核对设备与记录，不自动重提')
            health.click('#ota-install')  # Exactly one invocation. No retry around this call.
            deadline = time.monotonic() + ctx.args.ota_timeout
            confirmed = False
            while time.monotonic() < deadline:
                health.wait_for_timeout(1500)
                try:
                    device = ctx.device.read('/api/device/status')
                    state = ctx.device.read('/api/device/ota/status')
                except Exception:
                    continue
                snap = {k: state.get(k) for k in ('state', 'progress', 'pending_verify', 'phase_seconds')}
                snap['version'] = device.get('version')
                snap['elapsed_seconds'] = round(time.monotonic() - started, 3)
                key = (snap['state'], (snap.get('progress') or 0)//10, snap['version'])
                if not states or key != states[-1]['bucket']:
                    states.append({**snap, 'bucket': key})
                check(state.get('state') != 'failed', '设备报告OTA失败；保持原记录，不重复提交')
                if device.get('version') == version and device.get('build_sha') == commit:
                    if state.get('pending_verify'):
                        ctx.open(health, '/health.html')
                        continue
                    confirmed = True
                    ctx.expected_after = (version, commit)
                    journal.write_text(json.dumps({'schema': 1, 'target_version': version,
                        'target_commit': commit, 'state': 'CONFIRMED', 'install_attempts': 1}), encoding='utf-8')
                    break
            check(confirmed, '目标版本未在期限内确认；记录保持未知，禁止自动再次安装')
            check(starts == [{'version': version, 'commit': commit}], '安装请求不符合单次指定目标')
            check(fingerprint(ctx.device) == original, 'OTA后配置变化')
            # Capture THIS old page, not just the healthy update page.
            cached.reload(wait_until='domcontentloaded', timeout=25000)
            ready(cached)
            cached.wait_for_function('!!window.FluxDeviceConnection?.verify&&!document.getElementById("workbenchLoading")', polling=100, timeout=30000)
            check_assets(ctx, cached, ctx.config['assets'])
        finally:
            (ctx.evidence.path / 'OTA-states.json').write_text(json.dumps(states, indent=2), encoding='utf-8')
            ctx.details.update(install_requests=len(starts), journal_reserved=journal is not None)
            if ctx.args.screenshots:
                try:
                    health.screenshot(path=str(ctx.evidence.path / 'OTA-health.png'))
                except Exception:
                    pass
            health.close()
    return {'confirmed_version': version, 'confirmed_commit': commit, 'configuration_preserved': True,
            'old_browser_normal_reload': True, 'install_requests': 1}
