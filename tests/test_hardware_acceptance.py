"""Offline safety and reporting contracts. No test here needs or contacts a board."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import run_hardware_acceptance as runner
from hardware_acceptance.core import (CheckFailed, Device, Evidence, SkipCase, clean_error,
    digest, network_path, summarize, validate_base, validate_config, verify_identity)
from hardware_acceptance.fixtures import model_and_csv
from hardware_acceptance.update import reserve_journal


class Contracts(unittest.TestCase):
    def test_default_plan_never_initializes_transport_or_reads_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = runner.parser().parse_args(['--out', str(Path(tmp)/'plan')])
            with patch.object(runner, 'Context', side_effect=AssertionError('network initialized')), \
                 patch('getpass.getpass', side_effect=AssertionError('secret read')), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(runner.run(args), 0)
            report = json.loads((Path(tmp)/'plan/report.json').read_text(encoding='utf-8'))
            self.assertEqual(report['mode'], 'plan')
            self.assertEqual(report['summary']['counts']['PASS'], 0)
            self.assertTrue(all(x['status'] == 'SKIP' for x in report['cases']))

    def test_execute_without_exact_identity_is_rejected_before_transport(self):
        args = runner.parser().parse_args(['--execute', '--device-url', 'http://device.test'])
        with patch.object(runner, 'Context', side_effect=AssertionError('network initialized')):
            with self.assertRaises(CheckFailed):
                runner.run(args)

    def test_unknown_case_rejected(self):
        with self.assertRaises(CheckFailed):
            runner.run(runner.parser().parse_args(['--case', 'not-a-case']))

    def test_url_identity_and_redirect_boundaries(self):
        self.assertEqual(validate_base('http://device.test:8080/'), 'http://device.test:8080')
        for url in ('https://cloud.test', 'http://user:secret@device.test',
                    'http://device.test/path', 'http://device.test?key=x', 'file:///device'):
            with self.assertRaises(ValueError):
                validate_base(url)
        args = SimpleNamespace(expected_device_id='expected', expected_version='1.2.22',
                               expected_commit='a'*40)
        status = {'device_id': 'expected', 'version': '1.2.22', 'build_sha': 'a'*40, 'busy': False}
        verify_identity(status, args)
        for change in ({'device_id': 'wrong'}, {'build_sha': 'b'*40}, {'busy': True}):
            with self.assertRaises(CheckFailed):
                verify_identity({**status, **change}, args)
        with self.assertRaises(CheckFailed):
            Device('http://device.test').read('/api/cloud/connect')

    def test_config_rejects_credentials_and_path_traversal(self):
        for value in ({'cloud': {'compute_token': 'sentinel'}}, {'password': 'x'},
                      {'assets': {'../outside': 'a'*64}}, {'assets': {'a.js': 'bad'}}):
            with self.assertRaises(CheckFailed):
                validate_config(value)
        self.assertEqual(validate_config({'schema': 1, 'assets': {'fluxscope/app.js': 'a'*64}})['schema'], 1)

    def test_failure_skip_and_partial_are_distinct(self):
        self.assertEqual(summarize([{'status': 'PASS'}, {'status': 'SKIP'}])['status'], 'PARTIAL')
        self.assertEqual(summarize([{'status': 'FAIL'}, {'status': 'SKIP'}])['status'], 'FAIL')
        self.assertEqual(summarize([{'status': 'PASS'}])['status'], 'PASS')
        self.assertEqual(summarize([{'status': 'RUNNING'}])['status'], 'RUNNING')
        self.assertEqual(summarize([{'status': 'unrecognized'}])['status'], 'INCOMPLETE')
        self.assertEqual(summarize([])['status'], 'NOT_RUN')

    def test_network_evidence_does_not_copy_query_or_embedded_urls(self):
        self.assertEqual(network_path('http://private.test/api/jobs?token=sentinel'), '/api/jobs')
        self.assertEqual(network_path('blob:http://private.test/id'), 'blob:')
        self.assertEqual(network_path('data:application/json,private-data'), 'data:')

    def test_no_overwrite_and_no_secret_or_aria_dump_in_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'evidence'
            Evidence(path, 'plan', ['F01'])
            with self.assertRaises(FileExistsError):
                Evidence(path, 'plan', ['F01'])
        value = clean_error(RuntimeError('failed sentinel https://private.test/path\nARIA snapshot: private model'), ['sentinel'])
        self.assertNotIn('sentinel', value)
        self.assertNotIn('private', value)
        self.assertNotIn('ARIA', value)

    def test_unknown_ota_submission_cannot_be_reserved_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = reserve_journal(tmp, 'device', '1.2.23', 'b'*40)
            before = p.read_bytes()
            with self.assertRaises(FileExistsError):
                reserve_journal(tmp, 'device', '1.2.23', 'b'*40)
            self.assertEqual(before, p.read_bytes())
            self.assertNotIn('device', before.decode())

    def test_synthetic_fixture_has_independent_known_outputs(self):
        import base64
        import csv
        import struct
        model, raw = model_and_csv()
        m = json.loads(model)
        self.assertEqual(struct.unpack('<ff', base64.b64decode(m['tensors']['head.3.bias']['data'])), (2.5, -4))
        rows = list(csv.DictReader(io.StringIO(raw.decode())))
        self.assertEqual(len(rows), 128)
        self.assertEqual([float(r['truth_pressure']) for r in rows[:4]], [2, 4, 2, 4])

    def test_trusted_bundle_uses_production_validation_and_rejects_tampering(self):
        from ota_package import REQUIRED, build_bundle
        from hardware_acceptance.core import read_bundle_assets
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'source'
            for name in REQUIRED:
                p = source/name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b'synthetic asset')
            bundle = Path(tmp)/'web.bin'
            build_bundle(source, bundle)
            sha = digest(bundle.read_bytes())
            assets = read_bundle_assets(bundle, sha)
            self.assertTrue(assets)
            self.assertTrue(all(k.startswith('fluxscope/') and not k.endswith('.gz') for k in assets))
            with self.assertRaises(CheckFailed):
                read_bundle_assets(bundle, '0'*64)
            raw = bundle.read_bytes()
            bundle.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            with self.assertRaises(ValueError):
                read_bundle_assets(bundle, digest(bundle.read_bytes()))


class Orchestration(unittest.TestCase):
    def run_fixture(self, tmp, selected, functions, grants=(), dirty=False, wrong_identity=False):
        from hardware_acceptance import cases
        calls = []
        class FakeDevice:
            def read(self, path):
                calls.append(path)
                if path == '/api/device/status':
                    return {'device_id': 'wrong' if wrong_identity else 'fixture', 'version': '1.2.22',
                            'build_sha': 'a'*40, 'busy': False}
                return {'busy': False, 'pending_verify': False, 'mounted': True, 'ejected': False}
        class FakeContext:
            def __init__(self, args, config, evidence, secret):
                self.device, self.details, self.dirty = FakeDevice(), {}, False
                self.expected_after = (args.expected_version, args.expected_commit)
            def require(self, *permissions):
                if set(permissions) - set(grants):
                    raise SkipCase('explicit permission missing')
        args = ['--execute', '--device-url', 'http://fixture.test', '--expected-device-id', 'fixture',
                '--expected-version', '1.2.22', '--expected-commit', 'a'*40, '--out', str(Path(tmp)/'run')]
        for ident in selected:
            args += ['--case', ident]
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(runner, 'Context', FakeContext))
            for name, fn in functions.items():
                stack.enter_context(patch.object(cases, name, fn))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            code = runner.run(runner.parser().parse_args(args))
        return code, json.loads((Path(tmp)/'run/report.json').read_text(encoding='utf-8')), calls

    def test_preflight_identity_mismatch_blocks_all_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = self.run_fixture(tmp, ['F01'], {'startup': lambda _: self.fail('executed')}, wrong_identity=True)
            self.assertEqual(code, 2)
            self.assertEqual(report['verdict'], 'BLOCKED')
            self.assertEqual(report['cases'][0]['status'], 'SKIP')

    def test_absent_mutation_grant_never_calls_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = self.run_fixture(tmp, ['SD-write'], {'sd_write': lambda _: self.fail('write')})
            self.assertEqual(code, 3)
            self.assertEqual(report['cases'][0]['status'], 'SKIP')

    def test_partial_requirement_not_promoted_by_selected_subcase(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = self.run_fixture(tmp, ['F04-init'], {'initialization': lambda _: {}})
            self.assertEqual(code, 0)  # Selected case passed; requirement coverage remains explicit.
            self.assertEqual(report['requirements']['F04']['status'], 'PARTIAL')
            self.assertEqual(report['requirements']['F04']['not_selected_subcases'], ['F04-query'])

    def test_case_failure_is_kept_and_later_safe_case_runs(self):
        def fail(_):
            raise CheckFailed('deterministic fixture failure')
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = self.run_fixture(tmp, ['F01', 'F03'], {'startup': fail, 'queue': lambda _: {'ran': True}})
            self.assertEqual(code, 1)
            self.assertEqual([r['status'] for r in report['cases']], ['FAIL', 'PASS'])

    def test_dirty_cleanup_blocks_later_actions(self):
        def dirty(ctx):
            ctx.dirty = True
            raise CheckFailed('cleanup not confirmed')
        with tempfile.TemporaryDirectory() as tmp:
            code, report, _ = self.run_fixture(tmp, ['F01', 'F03'],
                {'startup': dirty, 'queue': lambda _: self.fail('continued after dirty cleanup')})
            self.assertEqual(code, 1)
            self.assertEqual(report['cases'][1]['status'], 'SKIP')
            self.assertEqual(report['final_state']['status'], 'FAIL')


if __name__ == '__main__':
    unittest.main()
