#!/usr/bin/env python3
"""Default is an offline plan. Hardware operations always need --execute and exact identity."""
from pathlib import Path
import argparse
import getpass
import json
import os
import re
import sys
import time
import uuid

from hardware_acceptance.core import (Context, Evidence, SkipCase, check, clean_error,
    digest, read_bundle_assets, summarize, validate_base, validate_config, verify_identity)

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).parent / 'hardware_acceptance' / 'cases.json'


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute', action='store_true', help='明确授权按选定场景连接设备')
    p.add_argument('--device-url')
    p.add_argument('--expected-device-id')
    p.add_argument('--expected-version')
    p.add_argument('--expected-commit')
    p.add_argument('--case', action='append', dest='cases', help='可重复；默认列出/执行全部场景')
    p.add_argument('--allow', action='append', default=[],
                   choices=['sd-state', 'sd-write', 'server-config', 'restart', 'ota'])
    p.add_argument('--config', type=Path, help='不含凭据的本机JSON配置')
    p.add_argument('--out', type=Path, help='新建证据目录，禁止覆盖')
    p.add_argument('--browser', choices=['chromium', 'firefox', 'webkit'], default='chromium')
    p.add_argument('--screenshots', action='store_true', help='本机私有截图可能含原资源名称，勿公开上传')
    p.add_argument('--token-stdin', action='store_true', help='仅需要云任务时从不回显输入读取授权')
    p.add_argument('--web-bundle', type=Path, help='已校验的正式网页包，仅离线读取')
    p.add_argument('--web-bundle-sha256', help='来自可信正式清单的网页包SHA256')
    p.add_argument('--state-dir', type=Path, default=Path.home()/'.fluxscope-hardware-acceptance',
                   help='跨运行保存未知OTA意图，不能通过换目录绕过未知安装核对')
    p.add_argument('--ota-timeout', type=int, default=1200)
    p.add_argument('--list', action='store_true')
    return p


def value_at(data, path):
    for key in path.split('.'):
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def run(args):
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    selected = manifest['cases']
    if args.cases:
        check(set(args.cases) <= {x['id'] for x in selected}, '未知场景ID')
        selected = [x for x in selected if x['id'] in args.cases]
    if args.list:
        print(json.dumps(selected, ensure_ascii=False, indent=2))
        return 0
    config = validate_config(json.loads(args.config.read_text(encoding='utf-8-sig')) if args.config else {})
    if args.web_bundle:
        config['assets'] = read_bundle_assets(args.web_bundle, args.web_bundle_sha256)
    if args.execute:
        check(all((args.device_url, args.expected_device_id, args.expected_version, args.expected_commit)),
              '--execute须指定设备地址、预期身份、当前版本和完整提交')
        validate_base(args.device_url)
        check(re.fullmatch(r'\d+\.\d+\.\d+', args.expected_version)
              and re.fullmatch(r'[0-9a-f]{40}', args.expected_commit), '预期版本/提交格式错误')
        check(30 <= args.ota_timeout <= 3600, 'OTA等待上限须在30–3600秒')
    out = args.out or ROOT/'reports'/'hardware-acceptance'/(
        time.strftime('%Y%m%d-%H%M%S', time.gmtime()) + '-' + uuid.uuid4().hex[:8])
    evidence = Evidence(out, 'execute' if args.execute else 'plan', [x['id'] for x in selected])
    if not args.execute:
        evidence.data['cases'] = [{'id': s['id'], 'requirement': s['requirement'], 'status': 'SKIP',
            'reason': '未执行：离线计划，不连接设备', 'required_permissions': s['allow']} for s in selected]
        evidence.save()
        print('PLAN: 0 executed; report=' + str(evidence.path/'report.json'))
        return 0
    secret = ''
    if any(s.get('config', '').startswith('cloud.') and value_at(config, s['config']) for s in selected):
        secret = (getpass.getpass('Compute authorization (memory only): ') if sys.stdin.isatty()
                  else sys.stdin.readline()).strip() if args.token_stdin else os.environ.pop(
                      'FLUXSCOPE_ACCEPTANCE_COMPUTE_TOKEN', '').strip()
    ctx = Context(args, config, evidence, secret)
    blocked = False
    try:
        status = ctx.device.read('/api/device/status')
        verify_identity(status, args)
        sd = ctx.device.read('/api/sd/status')
        ota = ctx.device.read('/api/device/ota/status')
        check(not sd.get('busy') and not ota.get('busy') and not ota.get('pending_verify'),
              'SD/OTA忙碌或有待确认升级，停止执行')
        evidence.data['preflight'] = {'status': 'PASS', 'device_identity_sha256': digest(args.expected_device_id.encode()),
            'version': status['version'], 'commit': status['build_sha'], 'usb_profile': status.get('usb_profile')}
    except Exception as error:
        blocked = True
        evidence.data['preflight'] = {'status': 'FAIL', 'reason': clean_error(error, [secret])}
    if not blocked:
        from hardware_acceptance import cases
    for spec in selected:
        row = {'id': spec['id'], 'requirement': spec['requirement'], 'status': 'RUNNING'}
        evidence.data['cases'].append(row)
        evidence.save()
        start = time.monotonic()
        ctx.details = {}
        try:
            if blocked or ctx.dirty:
                raise SkipCase('预检未通过或原配置未确认恢复，停止后续操作')
            ctx.permissions = set(spec['allow'])
            ctx.require(*spec['allow'])
            if spec.get('config') and not value_at(config, spec['config']):
                raise SkipCase('缺少本机配置：' + spec['config'])
            verify_identity(ctx.device.read('/api/device/status'), args)
            result = getattr(cases, spec['method'])(ctx)
            row.update(status='PASS', result=result)
        except SkipCase as error:
            row.update(status='SKIP', reason=clean_error(error, [secret]))
        except Exception as error:
            row.update(status='FAIL', reason=clean_error(error, [secret]))
        finally:
            row.update(elapsed_seconds=round(time.monotonic()-start, 3), details=ctx.details)
            evidence.save()
            print(spec['id'] + ': ' + row['status'], flush=True)
    if not blocked:
        try:
            d = ctx.device.read('/api/device/status')
            check((d.get('version'), d.get('build_sha')) == ctx.expected_after, '收尾运行构建不符')
            sd, ota = ctx.device.read('/api/sd/status'), ctx.device.read('/api/device/ota/status')
            check(not d.get('busy') and not sd.get('busy') and not ota.get('pending_verify') and not ctx.dirty,
                  '收尾仍忙碌、升级待确认或配置未恢复')
            evidence.data['final_state'] = {'status': 'PASS', 'version': d['version'], 'commit': d['build_sha'],
                'sd': {k: sd.get(k) for k in ('mounted', 'ejected', 'busy')}, 'ota_pending_verify': False}
        except Exception as error:
            evidence.data['final_state'] = {'status': 'FAIL', 'reason': clean_error(error, [secret])}
    # A requirement with an unexecuted subcase is not recorded as fully passed.
    requirements = {}
    for row in evidence.data['cases']:
        requirements.setdefault(row['requirement'], []).append(row)
    evidence.data['requirements'] = {}
    for key, rows in requirements.items():
        missing = [s['id'] for s in manifest['cases'] if s['requirement'] == key and s['id'] not in {r['id'] for r in rows}]
        status = summarize(rows)['status']
        evidence.data['requirements'][key] = {'status': 'PARTIAL' if missing and status == 'PASS' else status,
                                             'not_selected_subcases': missing}
    evidence.data['verdict'] = ('BLOCKED' if blocked else 'FAIL' if
        evidence.data.get('final_state', {}).get('status') != 'PASS' else evidence.data['summary']['status'])
    evidence.save()
    print('REPORT: ' + str(evidence.path/'report.json'))
    if blocked:
        return 2
    if evidence.data['summary']['status'] == 'FAIL' or evidence.data.get('final_state', {}).get('status') != 'PASS':
        return 1
    return 3 if evidence.data['summary']['status'] == 'PARTIAL' else 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return run(args)
    except Exception as error:
        print('ERROR: ' + clean_error(error), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
