"""Loopback-only multi-instrument read bridge; four explicit, bounded sources."""
from collections import deque
import hashlib
import json
import threading
import time

from app import instruments
from app import diagnostics
from app.project_store import ProjectError, finite, identity, pack


class Manager:
    def __init__(self, allow_loopback=False, clock=time.monotonic, on_event=None):
        self.lock = threading.RLock()
        self.sessions = {}
        self.clock = clock
        self.allow_loopback = allow_loopback
        self.on_event = on_event

    @staticmethod
    def emit(session, code, fields=None):
        callback=session.get('emitter')
        if callback:
            try:callback(code,dict(fields or {},request_id=session['request_id']))
            except Exception:pass

    def view(self, session):
        return {'session_id': session['id'], 'source_id': session['profile']['source_id'], 'profile_name': session['profile']['name'],
                'profile_revision': session['profile']['revision'], 'state': session['state'], 'active': session['state'] in ('connecting', 'running', 'stopping'),
                'first_seq': session['lines'][0]['seq'] if session['lines'] else session['seq'], 'next': session['seq'], 'error': session['error'],
                'skipped_retained': session['skipped_retained'], 'elapsed_seconds': max(0, (session['ended'] if session['ended'] is not None else self.clock()) - session['started']), 'max_seconds': session['max_seconds'], 'request_id':session['request_id']}

    def status(self):
        with self.lock:
            return {'format': 'fluxscope.instrument-sessions.v1', 'sessions': [self.view(s) for s in self.sessions.values()], 'max_active': 4}

    def start(self, session_id, profile, connection, max_seconds=3600, accept_retained=False):
        identity(session_id, '')
        instruments.validate_profile(profile)
        if profile['protocol'] not in ('modbus-tcp', 'mqtt') or not isinstance(connection, dict) or set(connection) - {'host', 'port', 'tls', 'username', 'password'}:
            raise ProjectError('INSTRUMENT_CONNECTION_INVALID')
        finite(max_seconds, 1, 86400)
        if type(accept_retained) is not bool:
            raise ProjectError('INSTRUMENT_RETAINED_POLICY')
        host, port = instruments.destination(connection.get('host'), connection.get('port', 8883 if profile['protocol'] == 'mqtt' else 502), self.allow_loopback)
        if profile['protocol'] == 'mqtt':
            if type(connection.get('tls', True)) is not bool:
                raise ProjectError('INSTRUMENT_TLS_INVALID')
            for name in ('username', 'password'):
                if connection.get(name) is not None and (not isinstance(connection[name], str) or len(connection[name].encode()) > 1024):
                    raise ProjectError('INSTRUMENT_CREDENTIAL_INVALID')
            if not connection.get('tls', True) and any(connection.get(k) is not None for k in ('username', 'password')):
                raise ProjectError('INSTRUMENT_CREDENTIALS_REQUIRE_TLS')
        intent = hashlib.sha256(pack([profile, connection, max_seconds, accept_retained]).encode()).hexdigest()
        with self.lock:
            old = self.sessions.get(session_id)
            if old:
                if old['intent'] != intent:
                    raise ProjectError('INSTRUMENT_SESSION_CONFLICT', 409)
                return self.view(old)
            active = [s for s in self.sessions.values() if s['state'] in ('connecting', 'running', 'stopping')]
            if len(active) >= 4 or any(s['profile']['source_id'] == profile['source_id'] for s in active):
                raise ProjectError('INSTRUMENT_SOURCE_BUSY', 409)
            inactive = [sid for sid, s in self.sessions.items() if s not in active]
            while len(inactive) >= 8:
                self.sessions.pop(inactive.pop(0))
            now = self.clock()
            session = {'id': session_id, 'profile': json.loads(pack(profile)), 'intent': intent, 'state': 'connecting', 'seq': 0, 'lines': deque(maxlen=256),
                       'error': '', 'stop': threading.Event(), 'started': now, 'ended':None, 'last_read': now, 'max_seconds': max_seconds, 'skipped_retained': 0,
                       'request_id':diagnostics.REQUEST_ID.get(),'emitter':self.on_event,'failure_fields':{}}
            self.sessions[session_id] = session
            # Transient connection data is owned only by this worker, never its public status or files.
            thread = threading.Thread(target=self._run, args=(session, dict(connection, host=host, port=port), accept_retained), daemon=True, name='instrument-read')
            session['thread']=thread
            thread.start()
            return self.view(session)

    def _run(self, session, connection, accept_retained):
        profile, driver = session['profile'], None
        try:
            if profile['protocol'] == 'modbus-tcp':
                driver = instruments.Modbus(profile, connection['host'], connection['port'], allow_loopback=self.allow_loopback)
            else:
                driver = instruments.MQTT(profile, connection['host'], connection['port'], tls=connection.get('tls', True),
                                          username=connection.get('username'), password=connection.get('password'), allow_loopback=self.allow_loopback)
            connection.clear()
            driver.open()
            if hasattr(driver,'password'):driver.password,driver.username=None,None
            with self.lock:
                if session['stop'].is_set():
                    return
                session['state'] = 'running'
            self.emit(session,'INSTRUMENT_SOURCE_STARTED')
            while not session['stop'].is_set():
                with self.lock:
                    elapsed, silence = self.clock() - session['started'], self.clock() - session['last_read']
                if elapsed >= session['max_seconds']:
                    with self.lock:
                        session['state'], session['error'] = 'completed', 'INSTRUMENT_DURATION_REACHED'
                    break
                if silence > 30:
                    raise ProjectError('INSTRUMENT_OBSERVER_EXPIRED')
                value = driver.read(session['seq'])
                if value is None:
                    continue
                if value.get('retained') and not accept_retained:
                    with self.lock:
                        session['skipped_retained'] += 1
                    continue
                value['session_id'] = session['id']
                raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                if len(raw.encode()) > 8192:
                    raise ProjectError('INSTRUMENT_FRAME_LIMIT')
                with self.lock:
                    if session['stop'].is_set():
                        break
                    session['lines'].append({'seq': session['seq'], 'line': raw})
                    session['seq'] += 1
                if profile['protocol'] == 'modbus-tcp':
                    session['stop'].wait(profile.get('poll_seconds', 1))
        except Exception as error:
            code = str(error) if isinstance(error, ProjectError) else 'INSTRUMENT_READ_' + type(error).__name__
            with self.lock:
                session['state'], session['error'] = 'interrupted', code
                session['failure_fields']=diagnostics.exception_fields(error)
        finally:
            if driver:
                try:
                    driver.close()
                except OSError:
                    pass
                if hasattr(driver, 'password'):
                    driver.password, driver.username = None, None
            connection.clear()
            with self.lock:
                session['ended']=self.clock()
                if session['state'] in ('connecting', 'running', 'stopping'):
                    session['state'] = 'stopped' if session['stop'].is_set() else 'interrupted'
            self.emit(session,'INSTRUMENT_SOURCE_INTERRUPTED' if session['state']=='interrupted' else 'INSTRUMENT_SOURCE_STOPPED',session['failure_fields'])

    def read(self, session_id, after):
        identity(session_id, '')
        if type(after) is not int or after < 0:
            raise ProjectError('INSTRUMENT_CURSOR_INVALID')
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                raise ProjectError('INSTRUMENT_SESSION_EXPIRED', 410)
            first = session['lines'][0]['seq'] if session['lines'] else session['seq']
            if not first <= after <= session['seq']:
                raise ProjectError('INSTRUMENT_SAMPLE_GAP', 409)
            lines, size = [], 0
            for row in session['lines']:
                if row['seq'] < after:
                    continue
                length = len(row['line'].encode())
                if len(lines) >= 24 or size + length > 24000:
                    break
                lines.append(row); size += length
            session['last_read'] = self.clock()
            return dict(self.view(session), lines=lines, next=lines[-1]['seq'] + 1 if lines else after)

    def stop(self, session_id):
        identity(session_id, '')
        with self.lock:
            session = self.sessions.get(session_id)
            if session is None:
                raise ProjectError('INSTRUMENT_SESSION_EXPIRED', 410)
            if session['state'] in ('connecting', 'running'):
                session['state'] = 'stopping'
                session['stop'].set()
            return self.view(session)

    def shutdown(self):
        with self.lock:
            sessions=list(self.sessions.values())
            for s in sessions:
                if s['state'] in ('connecting','running'):
                    s['state']='stopping';s['stop'].set()
        for s in sessions:
            if s.get('thread') is not threading.current_thread():s['thread'].join(3)


manager = Manager()
