"""Execution gates, bounded reads and evidence shared by hardware cases."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
import gzip
import hashlib
import json
import re
import time


class SkipCase(Exception):
    pass


class CheckFailed(Exception):
    pass


def check(condition, message):
    if not condition:
        raise CheckFailed(message)


def digest(value):
    raw = value if isinstance(value, bytes) else json.dumps(value, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def validate_base(value):
    u = urlsplit(value)
    if (u.scheme != 'http' or not u.hostname or u.username or u.password
            or u.path not in ('', '/') or u.query or u.fragment):
        raise ValueError('设备入口须为无用户信息、路径及查询参数的 HTTP 根地址')
    _ = u.port  # Reject malformed ports before starting.
    return value.rstrip('/')


def validate_config(config):
    check(isinstance(config, dict), '配置须为 JSON 对象')
    def walk(value):
        if isinstance(value, dict):
            for k, v in value.items():
                check(not re.search('token|password|secret|credential', k, re.I),
                      '配置文件不得包含凭据字段；使用标准输入或环境变量')
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    walk(config)
    check(set(config) <= {'schema', 'cloud', 'sd', 'assets', 'ota'}, '未知配置分组')
    check(config.get('schema', 1) == 1, '不支持的配置版本')
    for path, sha in config.get('assets', {}).items():
        check(re.fullmatch(r'[A-Za-z0-9_./-]+', path) and '..' not in path
              and not path.startswith('/'), '非法资源路径')
        check(re.fullmatch(r'[0-9a-f]{64}', sha), '资源摘要须为 SHA256')
    return config


def summarize(rows):
    counts = {s: sum(r['status'] == s for r in rows) for s in ('PASS', 'FAIL', 'SKIP', 'RUNNING')}
    unknown = len(rows) - sum(counts.values())
    status = ('FAIL' if counts['FAIL'] else 'RUNNING' if counts['RUNNING'] else
              'INCOMPLETE' if unknown else 'PARTIAL' if counts['SKIP'] else
              'PASS' if rows else 'NOT_RUN')
    return {'status': status, 'counts': counts}


def clean_error(error, secrets=()):
    # Playwright errors can include an aria snapshot containing private names.
    value = str(error).splitlines()[0][:400] or type(error).__name__
    for secret in secrets:
        if secret:
            value = value.replace(secret, '[redacted]')
    return re.sub(r'https?://[^\s\]\)]+', '[endpoint]', value)


def network_path(url):
    parsed = urlsplit(url)
    return parsed.path[:240] if parsed.scheme in {'http', 'https'} else parsed.scheme + ':'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Device:
    """Only explicitly listed read APIs are accessible here."""
    READS = {'/api/device/status', '/api/sd/status', '/api/device/ota/status',
             '/api/device/servers', '/api/device/diagnostics'}

    def __init__(self, base, timeout=5):
        self.base = validate_base(base)
        self.timeout = timeout
        self.opener = build_opener(NoRedirect())

    def read(self, path):
        check(path in self.READS, '未许可的设备读取路径')
        with self.opener.open(Request(self.base + path, headers={'Cache-Control': 'no-cache'}),
                              timeout=self.timeout) as response:
            raw = response.read(262145)
        check(len(raw) <= 262144, '设备响应过大')
        value = json.loads(raw)
        check(isinstance(value, dict), '设备响应不是 JSON 对象')
        return value


def verify_identity(status, args):
    check(status.get('device_id') == args.expected_device_id, '设备身份不匹配，停止执行')
    check(status.get('version') == args.expected_version, '运行固件版本不匹配，停止执行')
    check(status.get('build_sha') == args.expected_commit, '运行构建不匹配，停止执行')
    check(not status.get('busy'), '设备忙碌，停止执行；不会自动等待后重试写入')


def fingerprint(device):
    d = device.read('/api/device/status')
    return digest({'servers': device.read('/api/device/servers'),
                   **{k: d.get(k) for k in ('device_id', 'usb_ip', 'usb_profile',
                                          'brightness', 'cloud_url')}})


class Evidence:
    def __init__(self, path, mode, selected):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=False)
        self.data = {'schema': 1, 'mode': mode, 'environment':
                     'actual_device_requested' if mode == 'execute' else 'offline_plan',
                     'started_utc': datetime.now(timezone.utc).isoformat(),
                     'cases': [], 'selected': selected}
        self.save()

    def save(self):
        self.data['summary'] = summarize(self.data['cases']) if self.data['cases'] else {
            'status': 'NOT_RUN', 'counts': {'PASS': 0, 'FAIL': 0, 'SKIP': 0}}
        tmp = self.path / 'report.json.tmp'
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(self.path / 'report.json')


class Context:
    def __init__(self, args, config, evidence, secret=''):
        self.args, self.config, self.evidence = args, config, evidence
        self.device = Device(args.device_url)
        self.secret = secret
        self.dirty = False
        self.details = {}
        self.permissions = set()
        self.expected_after = (args.expected_version, args.expected_commit)

    def require(self, *permissions):
        missing = set(permissions) - set(self.args.allow)
        if missing:
            raise SkipCase('未明确开启操作：' + ','.join(sorted(missing)))

    @contextmanager
    def page(self, case, width=1440, height=1000):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = getattr(pw, self.args.browser).launch()
            context = browser.new_context(viewport={'width': width, 'height': height})
            page = context.new_page()
            page.add_init_script('''window.__acceptanceScriptErrors=[];addEventListener('error',e=>{
            if(e.target?.tagName==='SCRIPT'&&__acceptanceScriptErrors.length<20)
            __acceptanceScriptErrors.push({path:new URL(e.target.src).pathname,state:document.readyState,
            loading_present:!!document.getElementById('workbenchLoading')})},true)''')
            page.set_default_timeout(15000)
            events, violations = [], []
            def safe_event(kind, url='', status=None):
                if len(events) < 500:
                    events.append({'kind': kind, 'path': network_path(url),
                                   **({'status': status} if status is not None else {})})
            page.on('request', lambda r: safe_event('request', r.url))
            page.on('requestfailed', lambda r: safe_event('requestfailed', r.url))
            def response_event(r):
                safe_event('response', r.url, r.status)
                if events and len(events) < 500:
                    events[-1]['cache_control'] = r.headers.get('cache-control', '')[:100]
                    events[-1]['content_type'] = r.headers.get('content-type', '')[:100]
                    events[-1]['content_encoding'] = r.headers.get('content-encoding', '')[:30]
            page.on('response', response_event)
            page.on('pageerror', lambda e: events.append({'kind': 'pageerror',
                'message': clean_error(e, [self.secret])}) if len(events) < 500 else None)
            # Routing disables Chromium HTTP cache. Cache-sensitive cases deliberately
            # use observation only and fixed restart/OTA actions, with no cloud credentials.
            cache_sensitive = case in {'RESTART', 'OTA'}
            def guard(route):
                request = route.request
                path = urlsplit(request.url).path
                if path == '/api/hub/jobs' and request.method == 'POST':
                    action = (request.post_data_json or {}).get('action')
                    if action not in {'catalog', 'status', 'result', 'full', 'context', 'list', 'node_info', 'sample'}:
                        violations.append('未许可的云任务操作')
                        route.abort()
                        return
                if request.method not in {'GET', 'HEAD'} and path.startswith('/api/'):
                    required = {'/api/sd/eject': 'sd-state', '/api/sd/remount': 'sd-state',
                                '/api/sd/results': 'sd-write', '/api/device/servers': 'server-config',
                                '/api/cloud/connect': 'server-config',
                                '/api/device/restart': 'restart',
                                '/api/device/ota/check': 'ota', '/api/device/ota/start': 'ota'}
                    safe = path in {'/api/session/heartbeat', '/api/hub/jobs'}
                    if not safe and required.get(path) not in self.permissions:
                        violations.append('未许可的设备写操作：' + path)
                        route.abort()
                        return
                route.continue_()
            if not cache_sensitive:
                context.route('**/api/**', guard)
            # A closed cached page and the health page need separate evidence.
            try:
                yield page, context
                check(not violations, '发现未许可的云任务请求，已在发送前阻止')
                check(not any(e['kind'] == 'pageerror' for e in events), '浏览器发生未捕获异常')
            finally:
                context.set_offline(False)
                try:
                    snapshot = page.evaluate('''()=>({path:location.pathname,visibility:document.visibilityState,
                    readyState:document.readyState,connectionModule:!!window.FluxDeviceConnection,
                    appState:typeof S,loadingPresent:!!document.getElementById('workbenchLoading'),
                    script_errors:window.__acceptanceScriptErrors||[],
                    navigation:performance.getEntriesByType('navigation').map(x=>({type:x.type,duration:x.duration,
                    domContentLoaded:x.domContentLoadedEventEnd,load:x.loadEventEnd,transferSize:x.transferSize}))})''')
                except Exception:
                    snapshot = {'unavailable': True}
                if self.args.screenshots:
                    try:
                        page.screenshot(path=str(self.evidence.path / (case + '.png')))
                    except Exception:
                        pass
                (self.evidence.path / (case + '-network.json')).write_text(
                    json.dumps({'events': events, 'violations': violations,
                                'page_state': snapshot,
                                'event_limit_reached': len(events) >= 500,
                                'http_cache_interception_disabled': cache_sensitive}, indent=2), encoding='utf-8')
                browser.close()

    def open(self, page, path='/fluxscope/index.html'):
        page.goto(self.device.base + path, wait_until='domcontentloaded', timeout=25000)

    def expect(self):
        from playwright.sync_api import expect
        return expect


def read_bundle_assets(path, expected_sha):
    """Extract only stable workbench assets after the production parser validates the bundle."""
    from ota_package import inspect_bundle
    import struct
    check(Path(path).stat().st_size <= 4*1024*1024, '网页包超过最大尺寸')
    raw = Path(path).read_bytes()
    check(re.fullmatch(r'[0-9a-f]{64}', expected_sha or '') and digest(raw) == expected_sha,
          '网页包与提供的可信摘要不符')
    inspect_bundle(raw)
    pos, result = 12, {}
    for _ in range(struct.unpack_from('>I', raw, 8)[0]):
        n, size = struct.unpack_from('>HI', raw, pos)
        sha = raw[pos + 6:pos + 38].hex()
        pos += 38
        name = raw[pos:pos+n].decode('ascii')
        pos += n + size
        if name.startswith('fluxscope/') and not name.endswith('.gz'):
            result[name] = sha
    return result
