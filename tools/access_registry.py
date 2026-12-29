"""Local administration and scoped client authorization. Never stores raw tokens."""
import contextlib
import hashlib
import ipaddress
import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

SCOPES = ('resource', 'compute')
STATES = {'pending', 'allowed', 'paused', 'blocked', 'reauthorize'}


class AccessError(Exception):
    def __init__(self, code, status=403):
        super().__init__(code)
        self.code, self.status = code, status


def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()


class Registry:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = Path(path), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        with self.db() as db:
            db.executescript('''
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS clients(id TEXT PRIMARY KEY,name TEXT NOT NULL,state TEXT NOT NULL,
              created REAL NOT NULL,last REAL,ip TEXT,peer TEXT,agent TEXT,version INTEGER NOT NULL DEFAULT 0,reason TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS credentials(id TEXT PRIMARY KEY,client TEXT NOT NULL,scope TEXT NOT NULL,
              digest TEXT UNIQUE NOT NULL,created REAL NOT NULL,expires REAL,revoked INTEGER NOT NULL DEFAULT 0,
              paused INTEGER NOT NULL DEFAULT 0,disconnected INTEGER NOT NULL DEFAULT 0,version INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS invitations(digest TEXT PRIMARY KEY,expires REAL NOT NULL,used INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS pairing(id TEXT PRIMARY KEY,client TEXT NOT NULL,secret TEXT NOT NULL,expires REAL NOT NULL,
              state TEXT NOT NULL,grants TEXT NOT NULL DEFAULT '{}');
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT,time REAL NOT NULL,
              client TEXT,scope TEXT,action TEXT NOT NULL,detail TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY,client TEXT,credential TEXT,scope TEXT NOT NULL,
              started REAL NOT NULL,ended REAL,status INTEGER,bytes INTEGER NOT NULL DEFAULT 0,ip TEXT,peer TEXT,
              agent TEXT,route TEXT NOT NULL,lease REAL NOT NULL,forwarded TEXT NOT NULL DEFAULT '',port INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS owners(job TEXT PRIMARY KEY,client TEXT NOT NULL,created REAL NOT NULL,run TEXT NOT NULL DEFAULT '');
            CREATE INDEX IF NOT EXISTS requests_lease ON requests(lease);
            CREATE INDEX IF NOT EXISTS requests_client ON requests(client,started);
            CREATE INDEX IF NOT EXISTS events_time ON events(time);
            ''')
            if 'port' not in {r[1] for r in db.execute('PRAGMA table_info(requests)')}:db.execute('ALTER TABLE requests ADD COLUMN port INTEGER NOT NULL DEFAULT 0')
            db.execute("INSERT OR IGNORE INTO settings VALUES('schema','1')")
            if db.execute("SELECT value FROM settings WHERE key='schema'").fetchone()[0] != '1':
                raise AccessError('ACCESS_SCHEMA', 503)

    @contextlib.contextmanager
    def db(self):
        with self.lock:
            conn = sqlite3.connect(self.path, timeout=3)
            conn.row_factory = sqlite3.Row
            try:
                conn.execute('PRAGMA foreign_keys=ON')
                conn.execute('BEGIN IMMEDIATE')
                yield conn
                conn.commit()
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    def event(self, db, client, scope, action, detail=''):
        db.execute('INSERT INTO events(time,client,scope,action,detail) VALUES(?,?,?,?,?)',
                   (self.clock(), client, scope, action, str(detail)[:256]))
        db.execute('DELETE FROM events WHERE seq <= (SELECT COALESCE(MAX(seq),0)-10000 FROM events)')

    def invite(self):
        value = secrets.token_urlsafe(24)
        with self.db() as db:
            db.execute('DELETE FROM invitations WHERE expires<? OR used=1', (self.clock(),))
            if db.execute('SELECT COUNT(*) FROM invitations').fetchone()[0] >= 32:
                raise AccessError('ACCESS_INVITATION_LIMIT', 429)
            expires = self.clock()+600
            db.execute('INSERT INTO invitations VALUES(?,?,0)', (digest(value), expires))
            self.event(db, None, None, 'invitation_created')
        return {'invitation': value, 'expires': expires}

    def pair(self, invitation, name, peer, agent=''):
        if not isinstance(invitation, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}', invitation):
            raise AccessError('ACCESS_INVITATION_INVALID', 401)
        if not isinstance(name, str) or not name.strip() or len(name) > 80 or any(ord(c)<32 for c in name):
            raise AccessError('ACCESS_NAME_INVALID', 400)
        with self.db() as db:
            now = self.clock()
            db.execute("UPDATE pairing SET state='expired' WHERE expires<=? AND state IN ('pending','approved')", (now,))
            row = db.execute('SELECT * FROM invitations WHERE digest=?', (digest(invitation),)).fetchone()
            if row is None or row['used'] or row['expires'] <= now:
                raise AccessError('ACCESS_INVITATION_INVALID', 401)
            if db.execute('SELECT COUNT(*) FROM clients').fetchone()[0]>=1000:raise AccessError('ACCESS_CLIENT_LIMIT',429)
            if db.execute("SELECT COUNT(*) FROM pairing WHERE state='pending'").fetchone()[0] >= 100:
                raise AccessError('ACCESS_PAIRING_LIMIT', 429)
            cid, pid, secret = 'CLI_'+secrets.token_hex(12), secrets.token_hex(16), secrets.token_urlsafe(32)
            db.execute('UPDATE invitations SET used=1 WHERE digest=?', (digest(invitation),))
            db.execute('INSERT INTO clients(id,name,state,created,ip,peer,agent) VALUES(?,?,?,?,?,?,?)',
                       (cid, name.strip(), 'pending', now, str(peer)[:64], str(peer)[:64], str(agent)[:256]))
            db.execute('INSERT INTO pairing(id,client,secret,expires,state) VALUES(?,?,?,?,?)',
                       (pid, cid, digest(secret), now+600, 'pending'))
            self.event(db, cid, None, 'pair_requested')
            return {'pairing': pid, 'claim_secret': secret, 'client': cid, 'expires': now+600}

    def grant(self, db, cid, scope, expires):
        if scope not in SCOPES or (expires is not None and
            (type(expires) not in (int,float) or not self.clock() < expires <= self.clock()+36500*86400)):
            raise AccessError('ACCESS_EXPIRY_INVALID', 400)
        # Replace only this scope, never the client's other authorization.
        db.execute('UPDATE credentials SET revoked=1,version=version+1 WHERE client=? AND scope=?', (cid, scope))
        token = ('fsr_' if scope == 'resource' else 'fsc_')+secrets.token_urlsafe(32)
        kid = 'KEY_'+secrets.token_hex(12)
        db.execute('INSERT INTO credentials(id,client,scope,digest,created,expires) VALUES(?,?,?,?,?,?)',
                   (kid, cid, scope, digest(token), self.clock(), expires))
        self.event(db, cid, scope, 'credential_issued', 'permanent' if expires is None else str(expires))
        return token

    def approve(self, cid, grants, expected):
        if not isinstance(grants, dict) or not grants or not set(grants).issubset(SCOPES):
            raise AccessError('ACCESS_SCOPE_INVALID', 400)
        with self.db() as db:
            c = self.current(db, cid, expected)
            p = db.execute("SELECT * FROM pairing WHERE client=? AND state='pending'", (cid,)).fetchone()
            if c['state'] != 'pending' or p is None or p['expires'] <= self.clock():
                raise AccessError('ACCESS_PAIRING_EXPIRED', 409)
            for scope, expires in grants.items():
                if scope not in SCOPES or (expires is not None and (type(expires) not in (int,float) or not self.clock()<expires<=self.clock()+36500*86400)):
                    raise AccessError('ACCESS_EXPIRY_INVALID', 400)
            db.execute("UPDATE pairing SET state='approved',grants=? WHERE id=?", (json.dumps(grants), p['id']))
            db.execute("UPDATE clients SET state='allowed',version=version+1 WHERE id=?", (cid,))
            self.event(db, cid, None, 'pair_approved')

    def claim(self, pid, secret):
        if not isinstance(pid,str) or not isinstance(secret,str) or not re.fullmatch('[a-f0-9]{32}',pid) or not re.fullmatch('[A-Za-z0-9_-]{43}',secret):
            raise AccessError('ACCESS_PAIRING_INVALID', 401)
        with self.db() as db:
            p = db.execute('SELECT * FROM pairing WHERE id=?', (pid,)).fetchone()
            if p is None or not secrets.compare_digest(p['secret'],digest(secret)):
                raise AccessError('ACCESS_PAIRING_INVALID', 401)
            if p['expires']<=self.clock():raise AccessError('ACCESS_PAIRING_EXPIRED', 410)
            if p['state']=='pending':return {'state':'pending'}
            if p['state']!='approved':raise AccessError('ACCESS_PAIRING_CONSUMED', 410)
            c=db.execute('SELECT * FROM clients WHERE id=?',(p['client'],)).fetchone()
            if c['state']!='allowed':raise AccessError('ACCESS_BLOCKED')
            grants=json.loads(p['grants'])
            tokens={s:self.grant(db,p['client'],s,e) for s,e in grants.items()}
            db.execute("UPDATE pairing SET state='claimed' WHERE id=?",(pid,))
            return {'state':'approved','client':p['client'],'tokens':tokens,'expires':grants}

    def current(self,db,cid,expected):
        c=db.execute('SELECT * FROM clients WHERE id=?',(cid,)).fetchone()
        if c is None:raise AccessError('ACCESS_CLIENT_MISSING',404)
        if type(expected) is not int or c['version']!=expected:raise AccessError('ACCESS_CHANGED',409)
        return c

    def change(self,cid,action,expected,scope=None,expires=None,reason=''):
        if scope is not None and scope not in SCOPES:raise AccessError('ACCESS_SCOPE_INVALID',400)
        if not isinstance(reason,str) or len(reason)>120:raise AccessError('ACCESS_REASON_INVALID',400)
        with self.db() as db:
            c=self.current(db,cid,expected)
            if action=='issue' and db.execute("SELECT 1 FROM pairing WHERE client=? AND state='approved' AND expires>?",(cid,self.clock())).fetchone():
                raise AccessError('ACCESS_AWAITING_CLAIM',409)
            if action=='block':
                if c['state']=='blocked':raise AccessError('ACCESS_STATE_INVALID',409)
                if not reason.strip():raise AccessError('ACCESS_REASON_REQUIRED',400)
                db.execute("UPDATE clients SET state='blocked',reason=? WHERE id=?",(reason.strip(),cid))
                db.execute('UPDATE credentials SET revoked=1,version=version+1 WHERE client=?',(cid,))
                db.execute("UPDATE pairing SET state='revoked' WHERE client=? AND state IN ('pending','approved')",(cid,))
            elif action=='unblock':
                if c['state']!='blocked':raise AccessError('ACCESS_STATE_INVALID',409)
                db.execute("UPDATE clients SET state='reauthorize' WHERE id=?",(cid,))
            elif action=='issue':
                if c['state'] in ('blocked','pending'):raise AccessError('ACCESS_STATE_INVALID',409)
                if scope is None:raise AccessError('ACCESS_SCOPE_INVALID',400)
                token=self.grant(db,cid,scope,expires)
                db.execute("UPDATE clients SET state='allowed' WHERE id=?",(cid,))
            elif action in ('pause','resume','revoke','disconnect','expiry'):
                if c['state']!='allowed' or scope is None:raise AccessError('ACCESS_STATE_INVALID',409)
                k=db.execute('SELECT * FROM credentials WHERE client=? AND scope=? AND revoked=0',(cid,scope)).fetchone()
                if k is None:raise AccessError('ACCESS_CREDENTIAL_MISSING',409)
                if action in ('pause','resume','disconnect') and k['expires'] is not None and k['expires']<=self.clock():
                    raise AccessError('ACCESS_EXPIRED',409)
                if action=='pause':
                    if k['paused']:raise AccessError('ACCESS_STATE_INVALID',409)
                    db.execute('UPDATE credentials SET paused=1,version=version+1 WHERE id=?',(k['id'],))
                elif action=='resume':
                    if not k['paused'] and not k['disconnected']:raise AccessError('ACCESS_STATE_INVALID',409)
                    db.execute('UPDATE credentials SET paused=0,disconnected=0,version=version+1 WHERE id=?',(k['id'],))
                elif action=='disconnect':db.execute('UPDATE credentials SET disconnected=1,version=version+1 WHERE id=?',(k['id'],))
                elif action=='revoke':db.execute('UPDATE credentials SET revoked=1,version=version+1 WHERE id=?',(k['id'],))
                else:
                    if k['expires'] is not None and k['expires']<=self.clock():raise AccessError('ACCESS_EXPIRED',409)
                    if expires is not None and (type(expires) not in (int,float) or not self.clock()<expires<=self.clock()+36500*86400):raise AccessError('ACCESS_EXPIRY_INVALID',400)
                    db.execute('UPDATE credentials SET expires=?,version=version+1 WHERE id=?',(expires,k['id']))
            else:raise AccessError('ACCESS_ACTION_INVALID',400)
            db.execute('UPDATE clients SET version=version+1 WHERE id=?',(cid,))
            self.event(db,cid,scope,action,reason)
            return {'token':token} if action=='issue' else {'ok':True}

    def set_policy(self,values,expected):
        if not isinstance(values,dict) or set(values)!=set(SCOPES) or any(type(v) is not bool for v in values.values()):raise AccessError('ACCESS_SETTING_INVALID',400)
        with self.db() as db:
            row=db.execute("SELECT value FROM settings WHERE key='policy_version'").fetchone();version=int(row[0]) if row else 0
            if expected!=version:raise AccessError('ACCESS_CHANGED',409)
            for scope,value in values.items():
                db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('strict_'+scope,str(int(value))))
                self.event(db,None,scope,'strict_enabled' if value else 'strict_disabled')
            db.execute("INSERT OR REPLACE INTO settings VALUES('policy_version',?)",(str(version+1),))

    def strict(self,scope,value=None):
        if scope not in SCOPES:raise AccessError('ACCESS_SCOPE_INVALID',400)
        with self.db() as db:
            if value is not None:
                if type(value) is not bool:raise AccessError('ACCESS_SETTING_INVALID',400)
                db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('strict_'+scope,str(int(value))))
                self.event(db,None,scope,'strict_enabled' if value else 'strict_disabled')
            row=db.execute('SELECT value FROM settings WHERE key=?',('strict_'+scope,)).fetchone()
            return row is not None and row[0]=='1'

    def authenticate(self,token,scope):
        if not isinstance(token,str) or not re.fullmatch('[A-Za-z0-9_-]{20,128}',token):return None
        with self.db() as db:
            row=db.execute('SELECT k.*,c.state FROM credentials k JOIN clients c ON c.id=k.client WHERE k.digest=?',(digest(token),)).fetchone()
            if row is None:
                if token.startswith(('fsr_','fsc_')):raise AccessError('ACCESS_UNAUTHORIZED',401)
                return None
            actor={k:row[k] for k in ('id','client','scope','version')}
            try:self.allowed(row,scope)
            except AccessError as e:
                e.actor=actor
                raise
            return actor

    def allowed(self,row,scope):
        if row is None:raise AccessError('ACCESS_REVOKED')
        if row['scope']!=scope:raise AccessError('ACCESS_SCOPE_DENIED')
        if row['state']=='blocked':raise AccessError('ACCESS_BLOCKED')
        if row['revoked']:raise AccessError('ACCESS_REVOKED')
        if row['state']!='allowed':raise AccessError('ACCESS_APPROVAL_REQUIRED')
        if row['expires'] is not None and row['expires']<=self.clock():raise AccessError('ACCESS_EXPIRED')
        if row['paused']:raise AccessError('ACCESS_PAUSED')
        if row['disconnected']:raise AccessError('ACCESS_DISCONNECTED')

    def validate(self,actor):
        if actor.get('legacy'):
            if self.strict(actor['scope']):raise AccessError('ACCESS_MANAGED_REQUIRED')
            return
        with self.db() as db:
            row=db.execute('SELECT k.*,c.state FROM credentials k JOIN clients c ON c.id=k.client WHERE k.id=?',(actor['id'],)).fetchone()
            self.allowed(row,actor['scope'])
            if row['version']!=actor['version']:raise AccessError('ACCESS_SESSION_CHANGED')

    def begin(self,actor,scope,peer,agent,route,forwarded='',port=0):
        try:peer=str(ipaddress.ip_address(peer))
        except ValueError:peer='unknown'
        # Never trust forwarding headers here. Loopback stays explicitly unidentified.
        hops=[]
        for value in str(forwarded).split(',')[-5:]:
            try:hops.append(str(ipaddress.ip_address(value.strip())))
            except ValueError:pass
        forwarded=', '.join(hops)
        rid=secrets.token_hex(16);now=self.clock()
        with self.db() as db:
            db.execute('UPDATE requests SET ended=lease,status=0 WHERE ended IS NULL AND lease<?',(now,))
            if actor and db.execute('SELECT COUNT(*) FROM requests WHERE credential=? AND ended IS NULL AND lease>?',(actor['id'],now)).fetchone()[0]>=10:raise AccessError('ACCESS_REQUEST_LIMIT',429)
            if db.execute('SELECT COUNT(*) FROM requests WHERE ended IS NULL AND lease>?',(now,)).fetchone()[0]>=100:raise AccessError('ACCESS_REQUEST_LIMIT',429)
            db.execute('INSERT INTO requests(id,client,credential,scope,started,ip,peer,agent,route,lease,forwarded,port) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                       (rid,actor['client'] if actor else None,actor['id'] if actor else None,scope,now,peer,peer,str(agent)[:256],route[:80],now+30,forwarded,port if type(port) is int and 0<=port<=65535 else 0))
            if actor:db.execute('UPDATE clients SET last=?,ip=?,peer=?,agent=? WHERE id=?',(now,peer,peer,str(agent)[:256],actor['client']))
            db.execute('DELETE FROM requests WHERE started<? OR (ended IS NOT NULL AND id NOT IN (SELECT id FROM requests ORDER BY started DESC LIMIT 10000))',(now-30*86400,))
        return rid

    def touch(self,rid,size=0,ended=None,status=0):
        with self.db() as db:
            if ended is None:db.execute('UPDATE requests SET bytes=bytes+?,lease=? WHERE id=?',(size,self.clock()+30,rid))
            else:db.execute('UPDATE requests SET bytes=bytes+?,lease=?,ended=?,status=? WHERE id=?',(size,self.clock(),self.clock(),status,rid))

    def bind_run(self,job,client,run):
        if not re.fullmatch('RUN_[A-Za-z0-9_-]{1,160}',run):raise AccessError('ACCESS_JOB_INVALID',400)
        with self.db() as db:db.execute('UPDATE owners SET run=? WHERE job=? AND client=?',(run,job,client))

    def owner(self,job):
        with self.db() as db:
            row=db.execute('SELECT client FROM owners WHERE job=?',(job,)).fetchone()
            return row[0] if row else None

    def owns(self,job,client,claim=False):
        with self.db() as db:
            row=db.execute('SELECT client FROM owners WHERE job=?',(job,)).fetchone()
            if row is None and claim:
                if db.execute('SELECT COUNT(*) FROM owners WHERE client=?',(client,)).fetchone()[0]>=1000:raise AccessError('ACCESS_JOB_LIMIT',429)
                db.execute('INSERT INTO owners(job,client,created) VALUES(?,?,?)',(job,client,self.clock()));return True
            return row is not None and row[0]==client

    def snapshot(self):
        with self.db() as db:
            clients=[dict(x) for x in db.execute('SELECT * FROM clients ORDER BY COALESCE(last,created) DESC LIMIT 1000')]
            credentials=[dict(x) for x in db.execute('SELECT id,client,scope,created,expires,revoked,paused,disconnected,version FROM credentials WHERE rowid IN (SELECT MAX(rowid) FROM credentials GROUP BY client,scope) ORDER BY created DESC')]
            requests=[dict(x) for x in db.execute('SELECT * FROM requests ORDER BY started DESC LIMIT 500')]
            events=[dict(x) for x in db.execute('SELECT * FROM events ORDER BY seq DESC LIMIT 500')]
            jobs=[dict(x) for x in db.execute('SELECT * FROM owners ORDER BY created DESC LIMIT 1000')]
            strict={s:db.execute('SELECT value FROM settings WHERE key=?',('strict_'+s,)).fetchone() for s in SCOPES}
            version=db.execute("SELECT value FROM settings WHERE key='policy_version'").fetchone()
            pairings={r['client']:r['expires'] for r in db.execute("SELECT client,expires FROM pairing WHERE state='pending'")}
            pairing_states={r['client']:{'state':r['state'],'expires':r['expires']} for r in db.execute("SELECT client,state,expires FROM pairing WHERE state IN ('pending','approved')")}
        return {'clients':clients,'credentials':credentials,'requests':requests,'events':events,'jobs':jobs,
                'policy_version':int(version[0]) if version else 0,'strict':{s:bool(v and v[0]=='1') for s,v in strict.items()},'pairings':pairings,'pairing_states':pairing_states,'updated':self.clock()}
