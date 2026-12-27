"""Real HTTP + SDK + production run registration, isolated from all user assets.

Workers are intentionally not spawned here; numerical execution is a separate gate.
"""
import hashlib
import os
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'runtime'), str(ROOT / 'tools')]
from app import server as S, storage
from sdk import Client, APIError


class ProjectAPI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for name in ('config', 'runs', 'library'):
            (self.root / name).mkdir()
        self.model = {'id': 'm', 'name': '原始流量模型', 'features': ['force', 'speed'], 'adapter': 'builtin', 'architecture': 'GRU', 'outputs': [{'id': 'load', 'label': '负载', 'unit': 'kN', 'factor': 1}]}
        (self.root / 'library/data.csv').write_bytes(b'force,speed,truth\r\n1,2,3\r\n2,4,6\r\n')
        (self.root / 'library/weight.pth').write_bytes(b'isolated non-executable registration fixture')
        self.catalog = {'models': [self.model], 'weights': [{'id': 'w', 'name': '真实原权重名', 'model_id': 'm', 'path': 'library/weight.pth', 'sha256': storage.sha(self.root / 'library/weight.pth')}],
                        'datasets': [{'id': 'd', 'name': '真实原数据名', 'path': 'library/data.csv', 'kind': 'normalized', 'columns': ['force', 'speed', 'truth'], 'rows': 2, 'target': 'truth'}]}
        storage.write_json(self.root / 'config/catalog.json', self.catalog)
        for replacement in (patch.object(S, 'ROOT', self.root), patch.object(storage, 'ROOT', self.root), patch.object(S, 'PROJECT_API', None), patch.object(S, 'MAINTENANCE', {'nonce':None,'until':0}), patch.object(S, 'snapshot'), patch.object(S, 'start_next_locked')):
            replacement.start()
            self.addCleanup(replacement.stop)
        self.server = S.LocalServer(('127.0.0.1', 0), S.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.origin = 'http://127.0.0.1:' + str(self.server.server_port)
        self.owner = Client(self.origin)
        self.project = self.owner.create('项目原始名称')
        self.pid = self.project['id']
        self.base = '/api/projects/' + self.pid
        doc = {'format': 'fluxscope.project.v1', 'name': self.project['name'], 'models': [self.model], 'plans': [], 'assets': [
            {'role': 'weight', 'id': 'w', 'name': '真实原权重名', 'bytes': (self.root / 'library/weight.pth').stat().st_size, 'sha256': storage.sha(self.root / 'library/weight.pth')},
            {'role': 'dataset', 'id': 'd', 'name': '真实原数据名', 'bytes': (self.root / 'library/data.csv').stat().st_size, 'sha256': storage.sha(self.root / 'library/data.csv')}]}
        self.owner._request(self.base, {'revision': 1, 'document': doc})
        self.body = {'model_id': 'm', 'weight_id': 'w', 'dataset_id': 'd', 'input_kind': 'normalized', 'mapping': {}, 'warmup': 0, 'sample_interval': 1, 'speed': 'max'}

    def member(self, role):
        value = self.owner._request(self.base + '/members', {'name': role, 'role': role})
        return value, Client(self.origin, value['credential'])

    def test_maintenance_reservation_blocks_new_work_and_expires_without_restart(self):
        state=self.owner._request('/api/maintenance');self.assertTrue(state['idle'])
        reservation=self.owner._request('/api/maintenance',{'action':'acquire'})
        request=dict(self.body,python=sys.executable,trusted_model=True,submission_id='c'*32)
        for route,body in [('/api/start',request),('/api/live/session',{'action':'start'}),('/api/instruments/session',{'action':'start'})]:
            with self.assertRaises(APIError) as held:self.owner._request(route,body)
            self.assertEqual(str(held.exception),'SERVICE_MAINTENANCE_RESERVED')
        with self.assertRaises(APIError):self.owner._request('/api/maintenance',{'action':'release','nonce':'old'})
        self.assertTrue(self.owner._request('/api/maintenance')['reserved'])
        self.owner._request('/api/maintenance',{'action':'release','nonce':reservation['nonce']})
        self.assertFalse(self.owner._request('/api/maintenance')['reserved'])
        S.MAINTENANCE.update(nonce='expired',until=0)
        self.assertFalse(self.owner._request('/api/maintenance')['reserved'])
        # Old active tasks outside the first history page must still block update.
        with patch.object(S,'active_worker',return_value=True):
            self.assertFalse(self.owner._request('/api/maintenance')['idle'])
            with self.assertRaises(APIError) as busy:self.owner._request('/api/maintenance',{'action':'acquire'})
            self.assertEqual(str(busy.exception),'SERVICE_TASKS_ACTIVE')

    def test_alias_proof_is_rechecked_and_lists_keep_full_proof_by_id(self):
        api=S.projects();owner=api.store.actor(local=True);weight=self.catalog['weights'][0]['sha256']
        proof={'status':'passed','weight_sha256':weight,'reference_sha256':'a'*64,'run_id':'RUN_fixture','checks':[{'passed':True}]*1000,'model_declaration':{k:self.model[k] for k in S.workflow.DECLARATION if k in self.model}}
        api.store.put_document(owner,self.pid,'admission','proof',0,proof,verified=True)
        api.store.put_document(owner,self.pid,'alias','preferred',0,{'name':'经确认原权重','admission_id':'proof','weight_id':'w','weight_sha256':weight},verified=True)
        rows=self.owner.documents(self.pid,'admission');self.assertEqual(rows[0]['document']['checks_count'],1000);self.assertNotIn('checks',rows[0]['document'])
        self.assertEqual(len(self.owner._request(self.base+'/admission/proof')['document']['checks']),1000)
        request=dict(self.body,python=sys.executable,trusted_model=True,project_ref={'id':self.pid,'alias_id':'preferred'})
        accepted=self.owner._request('/api/start',request)
        manifest=storage.read_json(self.root/'runs'/accepted['id']/'run-manifest.json')
        self.assertEqual(manifest['alias']['admission_revision'],1)
        api.store.put_document(owner,self.pid,'admission','proof',1,dict(proof,status='pending'),verified=True)
        with self.assertRaises(APIError) as stale:self.owner._request('/api/start',request)
        self.assertEqual(str(stale.exception),'PROJECT_ALIAS_NOT_VERIFIED')

    def test_prior_model_declaration_does_not_admit_changed_output_semantics(self):
        api=S.projects();owner=api.store.actor(local=True);weight=self.catalog['weights'][0]
        proof={'status':'passed','weight_sha256':weight['sha256'],'reference_sha256':'a'*64,'run_id':'RUN_reference','model_declaration':{k:self.model[k] for k in S.workflow.DECLARATION if k in self.model}}
        api.store.put_document(owner,self.pid,'admission','original',0,proof,verified=True)
        doc=api.store.get(owner,self.pid);api.store.update(owner,self.pid,doc['revision'],dict(doc,admission_required=True))
        self.assertEqual(api.admission_gate(self.pid,weight)['id'],'original')
        changed=json.loads(json.dumps(self.catalog));changed['models'][0]['outputs'][0]['unit']='N'
        storage.write_json(self.root/'config/catalog.json',changed)
        from app.project_store import ProjectError
        with self.assertRaisesRegex(ProjectError,'PROJECT_MODEL_NOT_VERIFIED'):api.admission_gate(self.pid,weight)
        self.assertEqual(storage.sha(self.root/weight['path']),weight['sha256'])

    def test_original_scaler_change_invalidates_reference_proof(self):
        api=S.projects();owner=api.store.actor(local=True)
        path=self.root/'library/scaler.json';path.write_text('{"scale":1}',encoding='utf-8')
        self.catalog['weights'][0]['scaler']='library/scaler.json';storage.write_json(self.root/'config/catalog.json',self.catalog)
        weight=self.catalog['weights'][0]
        proof={'status':'passed','weight_sha256':weight['sha256'],'reference_sha256':'a'*64,'run_id':'RUN_reference','scaler_sha256':storage.sha(path),'model_declaration':{k:self.model[k] for k in S.workflow.DECLARATION if k in self.model}}
        api.store.put_document(owner,self.pid,'admission','original',0,proof,verified=True)
        doc=api.store.get(owner,self.pid);api.store.update(owner,self.pid,doc['revision'],dict(doc,admission_required=True))
        self.assertEqual(api.admission_gate(self.pid,weight)['id'],'original')
        path.write_text('{"scale":2}',encoding='utf-8')
        from app.project_store import ProjectError
        with self.assertRaisesRegex(ProjectError,'PROJECT_MODEL_NOT_VERIFIED'):api.admission_gate(self.pid,weight)

    def test_preparation_failure_does_not_publish_half_an_accepted_run(self):
        request=dict(self.body,python=sys.executable,trusted_model=True,submission_id='d'*32)
        with patch.object(S,'snapshot',side_effect=OSError('controlled preparation failure')) as failed:
            with self.assertRaises(APIError):self.owner._request('/api/start',request)
            failed.assert_called_once()
        self.assertFalse((self.root/'runs'/('RUN_submission_'+'d'*32)).exists())
        self.assertEqual(list((self.root/'runs').glob('.prepare-*')),[])
        self.assertFalse(self.owner._request('/api/submission?id='+'d'*32)['found'])
        result=self.owner._request('/api/start',request)
        self.assertEqual(result['id'],'RUN_submission_'+'d'*32)
        self.assertTrue((self.root/'runs'/result['id']/'request.json').is_file())

    def test_disabled_weight_never_starts_after_waiting_in_executor_queue(self):
        batch=self.owner.submit(self.pid,[{'name':'queued','request':self.body}]);S.projects().tick();S.projects().tick()
        run=self.owner.batch(self.pid,batch['id'])['items'][0]['run_id'];self.assertIsNotNone(run)
        from app.project_store import ProjectError
        api=S.projects();api.store.put_document(api.store.actor(local=True),self.pid,'admission','disabled-fixture',0,{'status':'disabled','weight_sha256':self.catalog['weights'][0]['sha256']},verified=True)
        with patch.object(S.subprocess,'Popen') as child:
            with self.assertRaisesRegex(ProjectError,'PROJECT_MODEL_DISABLED'):S.queue_worker_locked(run)
            child.assert_not_called()

    def test_sdk_real_http_registers_frozen_runs_and_rejects_id_reuse(self):
        grant, operator = self.member('execute')
        items = [{'name': '方案A', 'request': self.body}, {'name': '方案B', 'request': self.body}]
        first = operator.submit(self.pid, items, submission_id='a'*32)
        self.assertEqual(operator.submit(self.pid, items, submission_id='a'*32)['id'], first['id'])
        with self.assertRaises(APIError) as conflict:
            operator.submit(self.pid, [{'name': '方案C', 'request': dict(self.body, warmup=1)}], submission_id='a'*32)
        self.assertEqual(conflict.exception.status, 409)
        S.projects().tick(); S.projects().tick()
        batch = operator.batch(self.pid, first['id'])
        run = batch['items'][0]['run_id']
        self.assertTrue(run.startswith('RUN_submission_'))
        actual = storage.read_json(self.root / 'runs' / run / 'run-manifest.json')
        self.assertEqual(actual['resources'][1]['sha256'], self.catalog['weights'][0]['sha256'])
        self.assertEqual(actual['batch']['project'], self.pid)
        self.assertEqual(len(list((self.root / 'runs').glob('RUN_*'))), 1)
        self.assertEqual(batch['items'][1]['state'], 'pending')
        operator.control(self.pid, first['id'], 'cancel')
        self.assertTrue(storage.read_json(self.root / 'runs' / run / 'control.json')['stop'])

    def test_http_scope_revocation_and_resource_changes_are_enforced(self):
        grant, viewer = self.member('view')
        self.assertEqual(viewer.project(self.pid)['name'], '项目原始名称')
        for route,body in [('/api/bootstrap',None),('/api/start',self.body),('/api/instruments/status',None)]:
            with self.assertRaises(APIError) as unscoped:
                viewer._request(route,body)
            self.assertEqual(unscoped.exception.status,403)
        with self.assertRaises(APIError) as denied:
            viewer.submit(self.pid, [{'name': 'forbidden', 'request': self.body}])
        self.assertEqual(denied.exception.status, 403)
        self.owner._request(self.base + '/revoke', {'id': grant['id']})
        with self.assertRaises(APIError) as revoked:
            viewer.project(self.pid)
        self.assertEqual(revoked.exception.status, 401)
        _, maintainer = self.member('maintain')
        document = maintainer.project(self.pid)
        changed = {k: v for k, v in document.items() if k not in ('id', 'revision', 'created_at')}
        changed['assets'] = []
        with self.assertRaises(APIError) as scope:
            maintainer._request(self.base, {'revision': document['revision'], 'document': changed})
        self.assertEqual(scope.exception.status, 403)
        _, operator = self.member('execute')
        for unsafe in (dict(self.body, python='arbitrary'), dict(self.body, dataset_id='unshared')):
            with self.assertRaises(APIError) as invalid:
                operator.submit(self.pid, [{'name': 'reject', 'request': unsafe}])
            self.assertEqual(invalid.exception.status, 403)
        self.assertEqual(list((self.root / 'runs').glob('RUN_*')), [])

    def test_empty_explicit_credential_is_rejected_and_real_gateway_retains_scope(self):
        import share_vm
        _, viewer=self.member('view')
        with self.assertRaises(ValueError):Client(self.origin,'')
        request=urllib.request.Request(self.origin+'/api/projects',data=b'{"name":"must not create"}',headers={'X-Project-Key':'','Content-Type':'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as rejected:urllib.request.urlopen(request,timeout=5)
        self.assertEqual(rejected.exception.code,401)
        with patch.object(share_vm,'ROOT',self.root),patch.dict(os.environ,{'HUB_INFERENCE_PORT':str(self.server.server_port)}):
            gateway=share_vm.ReadServer(('127.0.0.1',0),'r'*48,({'models':[],'weights':[],'datasets':[]},{}),runtime=self.root)
            threading.Thread(target=gateway.serve_forever,daemon=True).start()
            origin='http://127.0.0.1:'+str(gateway.server_port)
            try:
                client=Client(origin,viewer.credential)
                self.assertEqual(client.project(self.pid)['name'],'项目原始名称')
                with self.assertRaises(APIError) as denied:Client(origin,'r'*48).projects()
                self.assertEqual(denied.exception.status,401)
                with self.assertRaises(APIError) as denied:client._request(self.base+'/members',{'name':'escalation','role':'maintain'})
                self.assertEqual(denied.exception.status,403)
                payload={'action':'project_api','project_key':viewer.credential,'verb':'GET','route':self.base}
                request=urllib.request.Request(origin+'/api/jobs',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(request,timeout=5) as response:self.assertEqual(json.load(response)['id'],self.pid)
                payload['route']='/api/bootstrap'
                request=urllib.request.Request(origin+'/api/jobs',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                with self.assertRaises(urllib.error.HTTPError) as blocked:urllib.request.urlopen(request,timeout=5)
                self.assertEqual(blocked.exception.code,400)
            finally:
                gateway.shutdown();gateway.server_close()

    def test_capsule_preview_restore_and_repeated_import_preserve_original_bytes(self):
        raw = self.owner.capsule(self.pid)
        def upload(action, digest=None):
            headers = {'Content-Type': 'application/zip', 'X-Flux-Token': S.TOKEN}
            if digest:
                headers['X-Preview-SHA256'] = digest
            request = urllib.request.Request(self.origin + '/api/projects/capsule/' + action, data=raw, headers=headers)
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.load(response)
        preview = upload('preview')
        self.assertFalse((self.root / 'library/project_imports').exists())
        restored = upload('restore', preview['sha256'])
        again = upload('restore', preview['sha256'])
        self.assertEqual(restored['id'], again['id'])
        catalog = S.catalog()
        self.assertEqual(len(catalog['datasets']), 2)
        imported = next(d for d in catalog['datasets'] if d['id'].startswith('project/'))
        self.assertEqual((self.root / imported['path']).read_bytes(), (self.root / 'library/data.csv').read_bytes())
        self.assertEqual(imported['name'], '真实原数据名')
        self.assertEqual(self.owner.project(self.pid)['revision'], 2)

    def test_json_transfer_chunks_preserve_binary_and_explicit_scope(self):
        import base64
        raw=self.owner.capsule(self.pid)
        first=self.owner._request(self.base+'/capsule-prepare',{})
        second=self.owner._request(self.base+'/capsule-prepare',{})
        self.assertEqual(first['id'],second['id'])
        self.assertEqual(first['sha256'],hashlib.sha256(raw).hexdigest())
        parts=[];offset=0
        while offset<first['bytes']:
            page=self.owner._request(self.base+'/capsule-chunk?id='+first['id']+'&offset='+str(offset))
            part=base64.b64decode(page['chunk'],validate=True)
            self.assertEqual(hashlib.sha256(part).hexdigest(),page['sha256'])
            self.assertEqual(page['offset'],offset);self.assertEqual(page['next'],offset+len(part))
            parts.append(part);offset=page['next']
        self.assertEqual(b''.join(parts),raw)
        _,viewer=self.member('view')
        with self.assertRaises(APIError) as denied:viewer._request(self.base+'/capsule-chunk?id='+first['id']+'&offset=0')
        self.assertEqual(denied.exception.status,403)
        with self.assertRaises(APIError):self.owner._request(self.base+'/capsule-chunk?id='+first['id']+'&offset='+str(first['bytes']))

    def test_large_readonly_result_is_not_limited_by_metadata_document_budget(self):
        record={'id':'RUN_large_imported_fixture','status':'completed','request':{'model':self.model},'runtime':{},'summary':{'processed':18000,'scored':0},
                'points':[{'row':i,'features':[i+.123456789012345,-i-.000000123456789],'prediction':i*.125,'truth':None,'error':None,'sample_time':i*.1,'clock_domain':'fixture.relative.seconds','source_id':'synthetic-long-record'} for i in range(18000)]}
        self.owner._request('/api/workflow/import-result',{'record':record})
        packet=self.owner._request(self.base+'/record?id='+record['id'])
        self.assertGreater(len(packet['record_json'].encode()),2*1024**2)
        self.assertEqual(hashlib.sha256(packet['record_json'].encode()).hexdigest(),packet['sha256'])
        actual=json.loads(packet['record_json']);self.assertEqual(actual['points'][-1]['features'],record['points'][-1]['features'])
        transfer=self.owner._request(self.base+'/record-prepare',{'run_id':record['id']})
        self.assertEqual(transfer['sha256'],packet['sha256']);self.assertEqual(transfer['bytes'],len(packet['record_json'].encode()))

    def test_reference_and_labels_use_real_imported_terminal_record(self):
        record = {'id': 'RUN_isolated_reference', 'status': 'completed', 'request': {'model': self.model}, 'runtime': {}, 'summary': {'status': 'completed', 'processed': 2},
                  'manifest': {'resources': [{'role': 'weight', 'sha256': self.catalog['weights'][0]['sha256']}]},
                  'points': [{'row': 0, 'features': [1, 2], 'prediction': 3, 'truth': 3, 'error': 0, 'is_scored': True}, {'row': 1, 'features': [2, 4], 'prediction': 6, 'truth': 6, 'error': 0, 'is_scored': True}]}
        self.owner._request('/api/workflow/import-result', {'record': record})
        read = self.owner.record(self.pid, record['id'])
        self.assertEqual(read['points'][1]['prediction'], 6)
        transfer=self.owner._request(self.base+'/record-prepare',{'run_id':record['id']})
        import base64
        part=self.owner._request(self.base+'/record-chunk?id='+transfer['id']+'&offset=0')
        raw=base64.b64decode(part['chunk'],validate=True)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),transfer['sha256'])
        self.assertEqual(json.loads(raw)['points'][1]['prediction'],6)
        packet = self.owner._request(self.base + '/record?id=' + record['id'])
        document = {'format': 'fluxscope.label.v1', 'record_sha256': packet['content_sha256'],'source_format':'fluxscope.record-content.v1', 'category': '人工事件', 'axis': 'row', 'start': 1, 'end': 1, 'review': 'reviewed', 'truth': 6,'group':'','output_id':'load'}
        self.owner._request(self.base + '/label', {'id': 'label1', 'revision': 0, 'run_id': record['id'], 'document': document})
        result = self.owner._request(self.base + '/analysis', {'operation': 'labels', 'run_id': record['id']})
        self.assertEqual([p['row'] for p in result['candidates'][0]['points']], [1])
        self.assertFalse(result['training_started'])
        reference = {'format': 'fluxscope.reference.v1', 'domain': 'stored_prediction', 'weight_sha256': self.catalog['weights'][0]['sha256'], 'samples': [{'sample_key': 1, 'outputs': {'load': 6}}], 'tolerances': {'load': {'atol': 0}}}
        with self.assertRaises(APIError) as imported:
            self.owner._request(self.base + '/verify', {'id': 'reference1', 'revision': 0, 'run_id': record['id'], 'reference': reference})
        self.assertEqual(imported.exception.status,409)
        self.assertEqual(str(imported.exception),'PROJECT_REFERENCE_EXECUTION_REQUIRED')
        self.assertEqual(self.owner.events(self.pid, record['id'])['points'][0]['row'], 0)
        with self.assertRaises(APIError):
            self.owner.events(self.pid, record['id'], offset=2)


if __name__ == '__main__':
    unittest.main()
