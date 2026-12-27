"""Local durable project state; credentials never double as resource read tokens."""
import contextlib
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import sqlite3
import time

ROLES = {'view': 1, 'execute': 2, 'maintain': 3}
TERMINAL = ('completed', 'failed', 'cancelled', 'interrupted')


class ProjectError(ValueError):
    def __init__(self, code, status=400):
        super().__init__(code)
        self.status = status


def pack(value):
    try:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (ValueError, TypeError, RecursionError) as exc:
        raise ProjectError('PROJECT_JSON_INVALID') from exc
    if len(raw.encode()) > 2 * 1024 ** 2:
        raise ProjectError('PROJECT_JSON_LIMIT')
    return raw


def identity(value, prefix):
    if not isinstance(value, str) or not re.fullmatch(prefix + r'[a-f0-9]{32}', value):
        raise ProjectError('PROJECT_ID_INVALID')
    return value


def label(value, maximum=160):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ProjectError('PROJECT_NAME_INVALID')
    return value.strip()


def finite(value, lower, upper):
    if type(value) not in (float, int) or not math.isfinite(value) or not lower <= value <= upper:
        raise ProjectError('PROJECT_NUMBER_INVALID')
    return value


class Store:
    def __init__(self, directory, clock=time.time):
        self.path = Path(directory) / 'projects.sqlite3'
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        with self.db() as db:
            if db.execute('PRAGMA user_version').fetchone()[0] not in (0, 1):
                raise ProjectError('PROJECT_DATABASE_VERSION_UNSUPPORTED')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,revision INTEGER NOT NULL,document TEXT NOT NULL,created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS principals(id TEXT PRIMARY KEY,project TEXT NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL,digest TEXT UNIQUE NOT NULL,revoked INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS leases(project TEXT NOT NULL,resource TEXT NOT NULL,holder TEXT NOT NULL,nonce TEXT NOT NULL,expires REAL NOT NULL,PRIMARY KEY(project,resource));
                CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY,project TEXT NOT NULL,submit TEXT NOT NULL,intent TEXT NOT NULL,state TEXT NOT NULL,document TEXT NOT NULL,created REAL NOT NULL,UNIQUE(project,submit));
                CREATE TABLE IF NOT EXISTS items(batch TEXT NOT NULL,ordinal INTEGER NOT NULL,submission TEXT NOT NULL,request TEXT NOT NULL,run TEXT,state TEXT NOT NULL,error TEXT,PRIMARY KEY(batch,ordinal));
                CREATE TABLE IF NOT EXISTS documents(project TEXT NOT NULL,kind TEXT NOT NULL,id TEXT NOT NULL,revision INTEGER NOT NULL,document TEXT NOT NULL,PRIMARY KEY(project,kind,id));
                CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,project TEXT NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,object TEXT NOT NULL,time REAL NOT NULL);
                PRAGMA user_version=1;
            ''')

    @contextlib.contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA busy_timeout=10000')
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=FULL')
            # 512 MiB metadata ceiling; never evict scientific records or assets.
            db.execute('PRAGMA max_page_count=131072')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def event(self, db, project, actor, action, object_id):
        db.execute('INSERT INTO audit(project,actor,action,object,time) VALUES(?,?,?,?,?)',
                   (project, actor['id'], action, str(object_id)[:160], self.clock()))
        # Bounded metadata only; this never removes run, recording, asset or label data.
        db.execute('DELETE FROM audit WHERE seq < (SELECT COALESCE(MAX(seq),0)-10000 FROM audit)')

    def actor(self, credential=None, local=False):
        if local:
            return {'id': 'local-owner', 'role': 'maintain', 'project': None}
        if not isinstance(credential, str) or not re.fullmatch(r'[A-Za-z0-9_-]{40,128}', credential):
            raise ProjectError('PROJECT_AUTH_REQUIRED', 401)
        digest = hashlib.sha256(credential.encode()).hexdigest()
        with self.db() as db:
            row = db.execute('SELECT id,project,role FROM principals WHERE digest=? AND revoked=0', (digest,)).fetchone()
        if row is None:
            raise ProjectError('PROJECT_AUTH_REQUIRED', 401)
        return dict(row)

    def authorize(self, actor, project, role='view', db=None):
        identity(project, 'PRJ_')
        if actor.get('project') is not None:
            # Recheck revocation/role inside the operation's transaction, not just at HTTP entry.
            if db is None:
                with self.db() as conn:
                    return self.authorize(actor, project, role, conn)
            current = db.execute('SELECT project,role FROM principals WHERE id=? AND revoked=0', (actor['id'],)).fetchone()
            if current is None or current['project'] != project or ROLES.get(current['role'], 0) < ROLES[role]:
                raise ProjectError('PROJECT_FORBIDDEN', 403)
        elif actor.get('id') != 'local-owner':
            raise ProjectError('PROJECT_FORBIDDEN', 403)
        if db is not None and db.execute('SELECT 1 FROM projects WHERE id=?', (project,)).fetchone() is None:
            raise ProjectError('PROJECT_NOT_FOUND', 404)

    def projects(self, actor):
        with self.db() as db:
            if actor.get('project'):
                self.authorize(actor, actor['project'], db=db)
                rows = db.execute('SELECT * FROM projects WHERE id=?', (actor['project'],)).fetchall()
            else:
                rows = db.execute('SELECT * FROM projects ORDER BY created DESC LIMIT 200').fetchall()
            return [self.project_row(row) for row in rows]

    @staticmethod
    def project_row(row):
        return dict(json.loads(row['document']), id=row['id'], name=row['name'], revision=row['revision'], created_at=row['created'])

    def create(self, actor, name):
        if actor.get('id') != 'local-owner':
            raise ProjectError('PROJECT_FORBIDDEN', 403)
        project = 'PRJ_' + secrets.token_hex(16)
        with self.db(True) as db:
            if db.execute('SELECT COUNT(*) FROM projects').fetchone()[0] >= 200:
                raise ProjectError('PROJECT_COUNT_LIMIT')
            db.execute('INSERT INTO projects VALUES(?,?,?,?,?)', (project, label(name), 1, pack({'format': 'fluxscope.project.v1', 'assets': [], 'plans': []}), self.clock()))
            self.event(db, project, actor, 'project.create', project)
        return self.get(actor, project)

    def get(self, actor, project):
        with self.db() as db:
            self.authorize(actor, project, db=db)
            return self.project_row(db.execute('SELECT * FROM projects WHERE id=?', (project,)).fetchone())

    def update(self, actor, project, revision, document):
        from app.project_capsule import validate_manifest
        validate_manifest(document, embedded=False)
        raw = pack(document)
        with self.db(True) as db:
            self.authorize(actor, project, 'maintain', db)
            row = db.execute('SELECT revision,document FROM projects WHERE id=?', (project,)).fetchone()
            if type(revision) is not int or row['revision'] != revision:
                raise ProjectError('PROJECT_REVISION_CONFLICT', 409)
            if actor.get('project'):
                old = json.loads(row['document'])
                immutable = (set(old) | set(document)) - {'name', 'plans', 'notes'}
                if any(old.get(k) != document.get(k) for k in immutable):
                    raise ProjectError('PROJECT_RESOURCE_CONFIGURATION_LOCAL_ONLY', 403)
            db.execute('UPDATE projects SET name=?,revision=revision+1,document=? WHERE id=?', (label(document['name']), raw, project))
            self.event(db, project, actor, 'project.update', project)
        return self.get(actor, project)

    def members(self, actor, project):
        with self.db() as db:
            self.authorize(actor, project, 'maintain', db)
            return [dict(r) for r in db.execute('SELECT id,name,role,revoked FROM principals WHERE project=? ORDER BY rowid', (project,))]

    def grant(self, actor, project, name, role):
        if role not in ROLES:
            raise ProjectError('PROJECT_ROLE_INVALID')
        key, pid = secrets.token_urlsafe(36), secrets.token_hex(16)
        with self.db(True) as db:
            self.authorize(actor, project, 'maintain', db)
            if db.execute('SELECT COUNT(*) FROM principals WHERE project=? AND revoked=0', (project,)).fetchone()[0] >= 50:
                raise ProjectError('PROJECT_MEMBER_LIMIT')
            db.execute('INSERT INTO principals(id,project,name,role,digest) VALUES(?,?,?,?,?)', (pid, project, label(name), role, hashlib.sha256(key.encode()).hexdigest()))
            self.event(db, project, actor, 'member.grant', pid)
        return {'id': pid, 'name': name, 'role': role, 'credential': key}

    def revoke(self, actor, project, principal):
        with self.db(True) as db:
            self.authorize(actor, project, 'maintain', db)
            changed = db.execute('UPDATE principals SET revoked=1 WHERE project=? AND id=?', (project, principal)).rowcount
            if not changed:
                raise ProjectError('PROJECT_MEMBER_NOT_FOUND', 404)
            db.execute('DELETE FROM leases WHERE project=? AND holder=?', (project, principal))
            self.event(db, project, actor, 'member.revoke', principal)
        return {'revoked': principal}

    def lease(self, actor, project, resource, action, nonce=None, seconds=120):
        if not isinstance(resource, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', resource):
            raise ProjectError('PROJECT_RESOURCE_INVALID')
        if action not in ('acquire', 'renew', 'release', 'observe'):
            raise ProjectError('PROJECT_LEASE_ACTION')
        seconds = finite(seconds, 5, 600)
        with self.db(action != 'observe') as db:
            self.authorize(actor, project, 'view' if action == 'observe' else 'execute', db)
            row = db.execute('SELECT * FROM leases WHERE project=? AND resource=?', (project, resource)).fetchone()
            current = row is not None and row['expires'] > self.clock()
            match = current and row['holder'] == actor['id'] and secrets.compare_digest(str(nonce or ''), row['nonce'])
            if action == 'observe':
                return {'active': current, 'holder': row['holder'] if current else None, 'expires_at': row['expires'] if current else None}
            if action == 'acquire':
                if current:
                    raise ProjectError('PROJECT_CONTROL_BUSY', 409)
                nonce = secrets.token_hex(16)
                db.execute('INSERT OR REPLACE INTO leases VALUES(?,?,?,?,?)', (project, resource, actor['id'], nonce, self.clock() + seconds))
            elif not match:
                raise ProjectError('PROJECT_CONTROL_EXPIRED', 409)
            elif action == 'renew':
                db.execute('UPDATE leases SET expires=? WHERE project=? AND resource=?', (self.clock() + seconds, project, resource))
            else:
                db.execute('DELETE FROM leases WHERE project=? AND resource=?', (project, resource))
            self.event(db, project, actor, 'lease.' + action, resource)
        return {'active': action != 'release', 'nonce': nonce if action != 'release' else None, 'expires_at': self.clock() + seconds if action != 'release' else None}

    def require_lease(self, actor, project, resource, nonce, db=None):
        if db is None:
            with self.db() as conn:
                return self.require_lease(actor, project, resource, nonce, conn)
        self.authorize(actor, project, 'execute', db)
        row = db.execute('SELECT * FROM leases WHERE project=? AND resource=?', (project, resource)).fetchone()
        if row is None or row['expires'] <= self.clock() or row['holder'] != actor['id'] or not secrets.compare_digest(str(nonce or ''), row['nonce']):
            raise ProjectError('PROJECT_CONTROL_EXPIRED', 409)

    def audit(self, actor, project, after=0):
        if type(after) is not int or after < 0:
            raise ProjectError('PROJECT_CURSOR_INVALID')
        with self.db() as db:
            self.authorize(actor, project, db=db)
            return [dict(r) for r in db.execute('SELECT seq,actor,action,object,time FROM audit WHERE project=? AND seq>? ORDER BY seq LIMIT 100', (project, after))]

    def put_document(self, actor, project, kind, object_id, revision, document, verified=False):
        if kind not in ('label', 'instrument', 'layout', 'health', 'admission', 'alias') or not isinstance(object_id, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', object_id):
            raise ProjectError('PROJECT_DOCUMENT_INVALID')
        from app.project_analysis import validate_document
        if kind in ('admission', 'alias') and not verified:
            raise ProjectError('PROJECT_VERIFICATION_REQUIRED', 403)
        validate_document(kind, document)
        raw = pack(document)
        with self.db(True) as db:
            self.authorize(actor, project, 'maintain' if kind in ('instrument', 'health', 'admission', 'alias') else 'execute', db)
            row = db.execute('SELECT revision FROM documents WHERE project=? AND kind=? AND id=?', (project, kind, object_id)).fetchone()
            if type(revision) is not int or revision != (row['revision'] if row else 0):
                raise ProjectError('PROJECT_REVISION_CONFLICT', 409)
            if not row and db.execute('SELECT COUNT(*) FROM documents WHERE project=?', (project,)).fetchone()[0] >= 5000:
                raise ProjectError('PROJECT_DOCUMENT_LIMIT')
            db.execute('INSERT OR REPLACE INTO documents VALUES(?,?,?,?,?)', (project, kind, object_id, revision + 1, raw))
            self.event(db, project, actor, kind + '.update', object_id)
        return {'id': object_id, 'revision': revision + 1, 'document': document}

    def documents(self, actor, project, kind, after=''):
        with self.db() as db:
            self.authorize(actor, project, db=db)
            return [dict(id=r['id'], revision=r['revision'], document=json.loads(r['document'])) for r in db.execute('SELECT * FROM documents WHERE project=? AND kind=? AND id>? ORDER BY id LIMIT 100', (project, kind, after))]

    def document(self, actor, project, kind, object_id):
        with self.db() as db:
            self.authorize(actor, project, db=db)
            r = db.execute('SELECT * FROM documents WHERE project=? AND kind=? AND id=?', (project, kind, object_id)).fetchone()
            if r is None:
                raise ProjectError('PROJECT_DOCUMENT_NOT_FOUND', 404)
            return dict(id=r['id'], revision=r['revision'], document=json.loads(r['document']))
