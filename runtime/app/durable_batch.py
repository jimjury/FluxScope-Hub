"""Service-owned batches over the existing immutable, idempotent run executor."""
import hashlib
import json
import secrets
import re
from app.project_store import ProjectError, finite, identity, label, pack

RUN_TERMINAL = ('completed', 'stopped', 'failed', 'interrupted')


class Batches:
    def __init__(self, store, prepare, start, inspect, control):
        self.store, self.prepare, self.start, self.inspect, self.control = store, prepare, start, inspect, control

    def submit(self, actor, project, body):
        s = self.store
        s.authorize(actor, project, 'execute')
        submission = identity(body.get('submission_id'), '')
        items = body.get('items')
        if not isinstance(items, list) or not 1 <= len(items) <= 50:
            raise ProjectError('PROJECT_BATCH_LIMIT')
        policy = body.get('failure_policy', 'stop')
        if policy not in ('stop', 'continue'):
            raise ProjectError('PROJECT_BATCH_POLICY')
        when = finite(body.get('not_before', 0), 0, s.clock() + 366 * 86400)
        dependency = body.get('after_batch')
        if dependency is not None:
            identity(dependency, 'BATCH_')
        expected = {'items': items, 'failure_policy': policy, 'not_before': when, 'after_batch': dependency}
        intent = hashlib.sha256(pack(expected).encode()).hexdigest()
        with s.db() as db:
            old = db.execute('SELECT id,intent FROM batches WHERE project=? AND submit=?', (project, submission)).fetchone()
            if old:
                if old['intent'] != intent:
                    raise ProjectError('PROJECT_SUBMISSION_CONFLICT', 409)
                return self.get(actor, project, old['id'])
        s.require_lease(actor, project, 'batch', body.get('lease'))
        project_doc = s.get(actor, project)
        # Validate the whole batch before committing any executable item.
        prepared = []
        for item in items:
            if not isinstance(item, dict) or set(item)-{'name','request'} or not isinstance(item.get('request'), dict):
                raise ProjectError('PROJECT_BATCH_ITEM_INVALID')
            prepared.append({'name': label(item.get('name')), 'request': self.prepare(actor, project_doc, dict(item['request']))})
        bid = 'BATCH_' + secrets.token_hex(16)
        document = {'format': 'fluxscope.batch.v1', 'name': label(body.get('name', '批量实验')), 'not_before': when, 'after_batch': dependency, 'failure_policy': policy, 'owner': actor['id']}
        with s.db(True) as db:
            s.authorize(actor, project, 'execute', db)
            old = db.execute('SELECT id,intent FROM batches WHERE project=? AND submit=?', (project, submission)).fetchone()
            if old:
                if old['intent'] != intent:
                    raise ProjectError('PROJECT_SUBMISSION_CONFLICT', 409)
                bid = old['id']
            else:
                s.require_lease(actor, project, 'batch', body.get('lease'), db)
                if db.execute('SELECT COUNT(*) FROM batches').fetchone()[0] >= 5000:
                    raise ProjectError('PROJECT_BATCH_HISTORY_LIMIT')
                if db.execute("SELECT COUNT(*) FROM batches WHERE state IN ('scheduled','waiting','running','paused')").fetchone()[0] >= 100:
                    raise ProjectError('PROJECT_BATCH_CAPACITY')
                if dependency and not db.execute('SELECT 1 FROM batches WHERE project=? AND id=?', (project, dependency)).fetchone():
                    raise ProjectError('PROJECT_DEPENDENCY_NOT_FOUND')
                db.execute('INSERT INTO batches VALUES(?,?,?,?,?,?,?)', (bid, project, submission, intent, 'scheduled' if when > s.clock() else 'waiting', pack(document), s.clock()))
                for i, item in enumerate(prepared):
                    sid = hashlib.sha256((bid + ':' + str(i)).encode()).hexdigest()[:32]
                    req = dict(item['request'], submission_id=sid, batch_ref={'id': bid, 'ordinal': i, 'project': project, 'project_revision': project_doc['revision']})
                    db.execute('INSERT INTO items VALUES(?,?,?,?,?,?,?)', (bid, i, sid, pack({'name': item['name'], 'body': req}), None, 'pending', None))
                s.event(db, project, actor, 'batch.submit', bid)
        return self.get(actor, project, bid)

    def _row(self, db, project, batch):
        identity(batch, 'BATCH_')
        row = db.execute('SELECT * FROM batches WHERE project=? AND id=?', (project, batch)).fetchone()
        if row is None:
            raise ProjectError('PROJECT_BATCH_NOT_FOUND', 404)
        return row

    def get(self, actor, project, batch):
        with self.store.db() as db:
            self.store.authorize(actor, project, db=db)
            row = self._row(db, project, batch)
            items = []
            for item in db.execute('SELECT * FROM items WHERE batch=? ORDER BY ordinal', (batch,)):
                saved = json.loads(item['request'])
                items.append({'ordinal': item['ordinal'], 'name': saved['name'], 'submission_id': item['submission'], 'run_id': item['run'], 'state': item['state'], 'error': item['error']})
            return dict(json.loads(row['document']), id=batch, project=project, state=row['state'], items=items, created_at=row['created'])

    def list(self, actor, project, after=0):
        if type(after) is not int or after < 0:
            raise ProjectError('PROJECT_CURSOR_INVALID')
        with self.store.db() as db:
            self.store.authorize(actor, project, db=db)
            ids = [r[0] for r in db.execute('SELECT id FROM batches WHERE project=? ORDER BY created DESC,id LIMIT 50 OFFSET ?', (project, after))]
        return [self.get(actor, project, bid) for bid in ids]

    def change(self, actor, project, batch, action, lease=None, require_control=False):
        if action not in ('pause', 'resume', 'cancel', 'recover'):
            raise ProjectError('PROJECT_BATCH_ACTION')
        s = self.store
        with s.db(True) as db:
            s.authorize(actor, project, 'execute', db)
            if require_control:s.require_lease(actor,project,'batch',lease,db)
            row = self._row(db, project, batch)
            state = row['state']
            if action == 'cancel' and state == 'cancelled':
                return {'id': batch, 'state': state}
            if state in ('completed', 'failed', 'cancelled') or action == 'resume' and state != 'paused' or action == 'recover' and state != 'interrupted' or action == 'pause' and state not in ('scheduled', 'waiting', 'running'):
                raise ProjectError('PROJECT_BATCH_STATE', 409)
            if action == 'recover':
                # Recovery of an interrupted compute run must be explicitly completed
                # through the executor first; a batch never creates a replacement ID.
                interrupted = db.execute("SELECT run FROM items WHERE batch=? AND state='interrupted'", (batch,)).fetchall()
                if any(not r['run'] or (self.inspect(r['run']) or {}).get('status') == 'interrupted' for r in interrupted):
                    raise ProjectError('PROJECT_RECOVER_ORIGINAL_RUN_FIRST', 409)
                db.execute("UPDATE items SET state='running' WHERE batch=? AND state='interrupted'", (batch,))
            state = {'pause': 'paused', 'resume': 'waiting', 'cancel': 'cancelled', 'recover': 'waiting'}[action]
            db.execute('UPDATE batches SET state=? WHERE id=?', (state, batch))
            if action == 'cancel':
                db.execute("UPDATE items SET state='cancelled' WHERE batch=? AND state='pending'", (batch,))
            s.event(db, project, actor, 'batch.' + action, batch)
        # Intent is durable before contacting a worker; tick retries observing/stopping it.
        self.tick_one(batch)
        return self.get(actor, project, batch)

    def owns_run(self, actor, project, run):
        with self.store.db() as db:
            self.store.authorize(actor, project, db=db)
            return db.execute('SELECT 1 FROM items i JOIN batches b ON b.id=i.batch WHERE b.project=? AND i.run=?', (project, run)).fetchone() is not None

    def tick(self):
        with self.store.db() as db:
            ids = [r[0] for r in db.execute("SELECT id FROM batches WHERE state IN ('scheduled','waiting','running','cancelled') ORDER BY created LIMIT 100")]
        for bid in ids:
            self.tick_one(bid)

    def tick_one(self, bid):
        """Caller holds the executor's process/queue lock: one scheduler owns starts."""
        s = self.store
        with s.db() as db:
            row = db.execute('SELECT * FROM batches WHERE id=?', (bid,)).fetchone()
            if row is None:
                return
            items = [dict(r) for r in db.execute('SELECT * FROM items WHERE batch=? ORDER BY ordinal', (bid,))]
            doc, state = json.loads(row['document']), row['state']
        # Observe already accepted jobs even while a batch is paused/cancelled.
        for item in items:
            if item['state'] not in ('submitting', 'running'):
                continue
            rid = item['run'] or 'RUN_submission_' + item['submission']
            info = self.inspect(rid)
            if info is None:
                if state == 'cancelled':
                    with s.db(True) as db:
                        db.execute("UPDATE items SET state='cancelled' WHERE batch=? AND ordinal=?", (bid, item['ordinal']))
                    continue
                if state == 'paused':
                    continue
                # Same stable submission ID, after querying its original deterministic run path.
                req = json.loads(item['request'])['body']
                try:
                    info = self.start(req)
                    rid = info['id']
                except (ValueError, OSError, RuntimeError) as error:
                    info = self.inspect(rid)
                    if info is None:
                        # Keep detailed error at the existing run/service diagnostics; no paths/secrets here.
                        with s.db(True) as db:
                            code=str(error) if re.fullmatch('[A-Z0-9_]{1,100}',str(error)) else 'BATCH_START_' + type(error).__name__
                            db.execute("UPDATE items SET state='failed',error=? WHERE batch=? AND ordinal=?", (code, bid, item['ordinal']))
                        continue
            status = info.get('status', 'interrupted')
            if state == 'cancelled' and status not in RUN_TERMINAL:
                self.control(rid, {'stop': True})
            with s.db(True) as db:
                db.execute('UPDATE items SET run=?,state=?,error=? WHERE batch=? AND ordinal=?',
                           (rid, status if status in RUN_TERMINAL else 'running', None, bid, item['ordinal']))
        with s.db(True) as db:
            row = db.execute('SELECT * FROM batches WHERE id=?', (bid,)).fetchone()
            state = row['state']
            if state in ('paused', 'cancelled', 'completed', 'failed', 'interrupted'):
                return
            states = [r[0] for r in db.execute('SELECT state FROM items WHERE batch=? ORDER BY ordinal', (bid,))]
            if 'interrupted' in states:
                db.execute("UPDATE batches SET state='interrupted' WHERE id=?", (bid,))
                return
            if doc['failure_policy'] == 'stop' and any(v in ('failed', 'stopped') for v in states):
                db.execute("UPDATE batches SET state='failed' WHERE id=?", (bid,))
                return
            if 'running' in states or 'submitting' in states:
                return
            if all(v in RUN_TERMINAL or v == 'cancelled' for v in states):
                db.execute('UPDATE batches SET state=? WHERE id=?', ('failed' if any(v != 'completed' for v in states) else 'completed', bid))
                return
            if doc['not_before'] > s.clock():
                return
            if doc.get('after_batch'):
                dependency = db.execute('SELECT state FROM batches WHERE project=? AND id=?', (row['project'], doc['after_batch'])).fetchone()
                if not dependency or dependency['state'] != 'completed':
                    if dependency and dependency['state'] in ('failed', 'cancelled', 'interrupted'):
                        db.execute("UPDATE batches SET state='interrupted' WHERE id=?", (bid,))
                    return
            item = db.execute("SELECT ordinal FROM items WHERE batch=? AND state='pending' ORDER BY ordinal LIMIT 1", (bid,)).fetchone()
            if item:
                db.execute("UPDATE items SET state='submitting' WHERE batch=? AND ordinal=? AND state='pending'", (bid, item['ordinal']))
                db.execute("UPDATE batches SET state='running' WHERE id=?", (bid,))
        # The next tick performs the start, after the submission intent is fully committed.
