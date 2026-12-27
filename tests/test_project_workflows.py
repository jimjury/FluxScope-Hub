"""Independent behavior tests for new project data and service ownership contracts."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from app.project_store import Store, ProjectError
from app.durable_batch import Batches
from app import project_capsule as capsule, project_analysis as analysis


class Projects(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.now = 10000
        self.s = Store(self.tmp.name, lambda: self.now)
        self.owner = self.s.actor(local=True)
        self.p = self.s.create(self.owner, '真实实验原名称 · 任意输入')['id']

    def tearDown(self):
        self.tmp.cleanup()

    def test_roles_revocation_scope_and_no_resource_token_promotion(self):
        view_key = self.s.grant(self.owner, self.p, '观察者', 'view')
        execute_key = self.s.grant(self.owner, self.p, '实验员', 'execute')
        viewer = self.s.actor(view_key['credential'])
        operator = self.s.actor(execute_key['credential'])
        self.assertEqual(self.s.get(viewer, self.p)['name'], '真实实验原名称 · 任意输入')
        with self.assertRaises(ProjectError):
            self.s.grant(viewer, self.p, '意外提权', 'maintain')
        with self.assertRaises(ProjectError):
            self.s.lease(viewer, self.p, 'batch', 'acquire')
        other = self.s.create(self.owner, '另一项目')['id']
        with self.assertRaises(ProjectError):
            self.s.get(operator, other)
        with self.assertRaises(ProjectError):
            self.s.actor('resource-read-token-which-is-not-a-project-credential')
        self.s.revoke(self.owner, self.p, execute_key['id'])
        with self.assertRaises(ProjectError):
            self.s.get(operator, self.p)  # Existing in-memory actor must also be revoked.
        exported = json.dumps(self.s.audit(self.owner, self.p))
        self.assertNotIn(execute_key['credential'], exported)

    def test_lease_expiration_observation_and_atomic_competition(self):
        lease = self.s.lease(self.owner, self.p, 'batch', 'acquire', seconds=10)
        with self.assertRaises(ProjectError):
            self.s.lease(self.owner, self.p, 'batch', 'acquire')
        self.now += 11
        self.assertFalse(self.s.lease(self.owner, self.p, 'batch', 'observe')['active'])
        with self.assertRaises(ProjectError):
            self.s.lease(self.owner, self.p, 'batch', 'renew', lease['nonce'])
        newer = self.s.lease(self.owner, self.p, 'batch', 'acquire')
        with self.assertRaises(ProjectError):
            self.s.lease(self.owner, self.p, 'batch', 'release', lease['nonce'])
        self.assertTrue(self.s.lease(self.owner, self.p, 'batch', 'observe')['active'])
        self.s.lease(self.owner, self.p, 'batch', 'release', newer['nonce'])
        self.assertFalse(self.s.lease(self.owner, self.p, 'batch', 'observe')['active'])

    def test_revision_conflict_preserves_newer_document(self):
        a = {'format': 'fluxscope.project.v1', 'name': '新名称', 'assets': [], 'models': [], 'plans': []}
        self.s.update(self.owner, self.p, 1, a)
        with self.assertRaises(ProjectError):
            self.s.update(self.owner, self.p, 1, dict(a, name='旧异步覆盖'))
        self.assertEqual(self.s.get(self.owner, self.p)['name'], '新名称')

    def test_untrusted_admission_cannot_claim_passed(self):
        with self.assertRaises(ProjectError):
            self.s.put_document(self.owner, self.p, 'admission', 'new', 0, {'status': 'passed', 'weight_sha256': 'a'*64})


class DurableBatches(unittest.TestCase):
    def setUp(self):
        Projects.setUp(self)
        self.runs, self.calls, self.controls = {}, [], []
        self.engine = self.make_engine()
        self.lease = self.s.lease(self.owner, self.p, 'batch', 'acquire')['nonce']

    def tearDown(self):
        Projects.tearDown(self)

    def make_engine(self):
        def start(body):
            rid = 'RUN_submission_' + body['submission_id']
            if rid not in self.runs:
                self.calls.append(body['submission_id'])
                self.runs[rid] = {'id': rid, 'status': 'running'}
            return self.runs[rid]
        def control(rid, body):
            self.controls.append((rid, body))
            self.runs[rid]['status'] = 'stopped'
        return Batches(self.s, lambda actor, project, request: dict(request, resource_bindings=[{'sha256': 'a'*64}]), start, self.runs.get, control)

    def submit(self, **extra):
        return self.engine.submit(self.owner, self.p, {'submission_id': '1'*32, 'lease': self.lease, 'items': [{'name': '原方案A', 'request': {'model_id': 'm'}}, {'name': '原方案B', 'request': {'model_id': 'n'}}], **extra})

    def test_full_batch_outlives_browser_and_scheduler_restart(self):
        batch = self.submit()
        self.engine.tick()
        self.engine.tick()
        self.assertEqual(len(self.calls), 1)
        # Recreate scheduler as a new service process would; queued identity is on disk.
        self.s = Store(self.tmp.name, lambda: self.now)
        self.engine = self.make_engine()
        self.engine.tick()
        self.assertEqual(len(self.calls), 1)
        self.runs[next(iter(self.runs))]['status'] = 'completed'
        self.engine.tick()
        self.engine.tick()
        self.assertEqual(len(self.calls), 2)
        self.runs[list(self.runs)[1]]['status'] = 'completed'
        self.engine.tick()
        self.assertEqual(self.engine.get(self.owner, self.p, batch['id'])['state'], 'completed')

    def test_lost_reply_is_same_batch_and_distinct_intent_rejected(self):
        first = self.submit()
        self.assertEqual(self.submit()['id'], first['id'])
        with self.assertRaises(ProjectError):
            self.submit(failure_policy='continue')
        self.assertEqual(len(self.engine.list(self.owner, self.p)), 1)

    def test_cancel_before_submission_or_after_acceptance_never_restarts(self):
        batch = self.submit()
        self.engine.tick()  # Intent committed; executor not called yet.
        self.engine.change(self.owner, self.p, batch['id'], 'cancel')
        for _ in range(4):
            self.engine.tick()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.engine.get(self.owner, self.p, batch['id'])['state'], 'cancelled')

    def test_cancel_active_stops_original_and_never_starts_next(self):
        batch = self.submit()
        self.engine.tick()
        self.engine.tick()
        self.engine.change(self.owner, self.p, batch['id'], 'cancel')
        for _ in range(4):
            self.engine.tick()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(len(self.controls), 1)
        self.assertEqual(next(iter(self.runs.values()))['status'], 'stopped')

    def test_executor_committed_before_lost_response_is_queried(self):
        batch = self.submit()
        start = self.engine.start
        def lost(body):
            start(body)
            raise OSError('simulated lost response after commit')
        self.engine.start = lost
        self.engine.tick()
        self.engine.tick()
        self.engine.tick()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.engine.get(self.owner, self.p, batch['id'])['items'][0]['state'], 'running')

    def test_timed_and_paused_batch_requires_explicit_resume(self):
        batch = self.submit(not_before=self.now + 60)
        self.engine.tick()
        self.assertEqual(self.calls, [])
        self.engine.change(self.owner, self.p, batch['id'], 'pause')
        self.now += 120
        for _ in range(3):
            self.engine.tick()
        self.assertEqual(self.calls, [])
        self.engine.change(self.owner, self.p, batch['id'], 'resume')
        self.engine.tick()
        self.assertEqual(len(self.calls), 1)


class CapsuleAndAnalysis(unittest.TestCase):
    def test_json_numerical_declarations_keep_boolean_type_across_encoders(self):
        self.assertTrue(analysis.same_json({'a':1.0,'b':[1e-7]},{'a':1,'b':[.0000001]}))
        self.assertFalse(analysis.same_json({'a':1},{'a':True}))
        self.assertFalse(analysis.same_json({'a':0},{'a':False}))

    def packet(self):
        content = b'field_a,field_b\r\n1.2345678901234567,-2\r\n'
        sha = hashlib.sha256(content).hexdigest()
        manifest = {'format': 'fluxscope.project.v1', 'name': '真实名称不改', 'models': [], 'plans': [], 'assets': [{'id': 'data-original', 'name': '真实数据.csv', 'role': 'dataset', 'bytes': len(content), 'sha256': sha}]}
        return manifest, content

    def test_capsule_exact_bytes_missing_dependency_and_credentials(self):
        manifest, original = self.packet()
        raw = capsule.build(manifest, {'data-original': original})
        checked = capsule.inspect(raw)
        self.assertEqual(capsule.read_assets(raw, checked)['data-original'], original)
        bad = dict(manifest, token='never-export')
        with self.assertRaises(ProjectError):
            capsule.build(bad, {'data-original': original})
        with self.assertRaises(ProjectError):
            capsule.build(dict(manifest, plans=[{'body': {'weight_id': 'missing'}}]), {'data-original': original})
        with self.assertRaises(ProjectError):
            capsule.build(manifest, {'data-original': original.replace(b'1', b'2')})

    def test_zip_traversal_extra_and_digest_corruption_rejected(self):
        manifest, original = self.packet()
        good = capsule.build(manifest, {'data-original': original})
        for name in ('../outside', 'extra.bin'):
            buf = io.BytesIO(good)
            with zipfile.ZipFile(buf, 'a') as archive:
                archive.writestr(name, b'x')
            with self.assertRaises(ProjectError):
                capsule.inspect(buf.getvalue())
        self.assertEqual(manifest['assets'][0].get('chunks'), None)

    def test_health_missing_flat_rate_and_drift_are_independent(self):
        doc = {'format': 'fluxscope.health.v1', 'fields': {'field_a': {'minimum': 0, 'maximum': 10, 'flat_run': 3, 'max_rate': 2}}}
        report = analysis.quality([[1], [1], [1], [None], [20], [2]], ['field_a'], doc, [0, 1, 2, 3, 4, 5])['fields'][0]
        self.assertEqual(report['issues']['missing']['first_rows'], [3])
        self.assertEqual(report['issues']['flat_windows']['first_rows'], [0])
        self.assertEqual(report['issues']['above_range']['first_rows'], [4])
        self.assertEqual(report['issues']['rate_exceeded']['first_rows'], [5])
        self.assertEqual(report['drift']['state'], 'not_configured')
        doc['reference'] = {'sha256': 'a'*64, 'fields': {'field_a': {'edges': [0, 10], 'counts': [0, 60, 0]}}}
        self.assertEqual(analysis.quality([[5]]*60, ['field_a'], doc)['fields'][0]['drift']['state'], 'within_reference')
        self.assertEqual(analysis.quality([[50]]*60, ['field_a'], doc)['fields'][0]['drift']['state'], 'shifted')

    def test_derivative_alignment_and_sparse_identity_preserved(self):
        original = [{'x': 0, 'y': 2, 'key': 100}, {'x': 2, 'y': 8, 'key': 103}, {'x': 4, 'y': None, 'key': 108}, {'x': 6, 'y': 7, 'key': 200}]
        got = analysis.derive(original, {'op': 'derivative'})['points']
        self.assertEqual([p['y'] for p in got], [None, 3, None, None])
        self.assertEqual([p['key'] for p in got], [100, 103, 108, 200])
        self.assertEqual(original[1]['y'], 8)
        aligned = analysis.align([{'sample_time': 9, 'receive_time': 100}], -4)
        self.assertEqual(aligned['points'][0], {'sample_time': 9, 'receive_time': 100, 'aligned_time': 5})
        self.assertIsNone(aligned['uncertainty_seconds'])

    def test_reference_uses_supplied_expected_outputs_and_tolerance(self):
        r = {'id': 'RUN_test', 'status': 'completed', 'manifest': {'resources': [{'role': 'weight', 'sha256': 'a'*64},{'role':'dataset','sha256':'c'*64}]}, 'request': {'model': {'features': ['any'], 'outputs': [{'id': 'flow'}]}}, 'points': [{'row': 12, 'sample_key': 99, 'prediction': 1.125}]}
        ref = {'format': 'fluxscope.reference.v1', 'domain': 'stored_prediction', 'weight_sha256': 'a'*64, 'tolerances': {'flow': {'atol': .125}}, 'samples': [{'sample_key': 99, 'outputs': {'flow': 1}}]}
        ref['context']=analysis.reference_context(r)
        self.assertEqual(analysis.reference_check(r, ref)['status'], 'passed')
        template=analysis.reference_template(r)
        self.assertIsNone(template['samples'][0]['outputs']['flow'])
        r['request']['warmup']=10
        with self.assertRaises(ProjectError):analysis.reference_check(r,ref)
        del r['request']['warmup']
        ref['samples'][0]['outputs']['flow'] = 2
        self.assertEqual(analysis.reference_check(r, ref)['status'], 'failed')
        ref['weight_sha256'] = 'b'*64
        with self.assertRaises(ProjectError):
            analysis.reference_check(r, ref)

    def test_coverage_never_calls_unscored_or_untested_zero_error(self):
        cells = [{'model_id': 'm', 'dataset_id': 'a'}, {'model_id': 'm', 'dataset_id': 'b'}, {'model_id': 'm', 'dataset_id': 'c'}]
        records = [{'model_id': 'm', 'dataset_id': 'a', 'status': 'completed', 'RMSE': 0, 'scored': 20}, {'model_id': 'm', 'dataset_id': 'b', 'status': 'failed'}]
        result = analysis.coverage(cells, records)
        self.assertEqual([c['state'] for c in result['cells']], ['completed', 'failed', 'untested'])
        self.assertEqual([c['RMSE'] for c in result['cells']], [0, None, None])
        self.assertIsNone(result['aggregated_metrics'])


if __name__ == '__main__':
    unittest.main()
