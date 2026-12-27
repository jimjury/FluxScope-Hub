"""Stable, dependency-free client. Waiting never cancels a service-owned task."""
import hashlib
import ipaddress
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request


class APIError(RuntimeError):
    def __init__(self, code, status=0, task=None):
        super().__init__(code)
        self.status, self.task = status, task


class SubmissionUncertain(APIError):
    """Keep project + submission_id and query it; do not invent a new identity."""


class Client:
    def __init__(self, origin='http://127.0.0.1:8879', credential=None, timeout=30):
        import re
        if credential is not None and (not isinstance(credential,str) or re.fullmatch('[A-Za-z0-9_-]{40,128}',credential) is None):
            raise ValueError('Invalid project credential')
        u = urllib.parse.urlsplit(origin)
        if u.username or u.password or u.path not in ('', '/') or u.query or u.fragment or not u.hostname:
            raise ValueError('Use a service origin without a path or embedded credentials')
        self.loopback = u.hostname == 'localhost'
        try:
            self.loopback = self.loopback or ipaddress.ip_address(u.hostname).is_loopback
        except ValueError:
            pass
        if u.scheme != 'https' and not (u.scheme == 'http' and self.loopback):
            raise ValueError('Remote project credentials require HTTPS')
        if type(timeout) not in (int, float) or not 1 <= timeout <= 300:
            raise ValueError('Timeout must be 1–300 seconds')
        self.origin, self.credential, self.timeout = origin.rstrip('/'), credential, timeout
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
        self.session = None

    def _request(self, path, body=None, binary=False):
        headers = {'Accept': 'application/json'}
        if self.credential:
            headers['Authorization'] = 'Bearer ' + self.credential
        if body is not None:
            headers['Content-Type'] = 'application/json'
            if self.loopback and not self.credential:
                if self.session is None:
                    self.session = self._request('/api/bootstrap')['token']
                headers['X-Flux-Token'] = self.session
        data = json.dumps(body, ensure_ascii=False, allow_nan=False).encode() if body is not None else None
        try:
            request = urllib.request.Request(self.origin + path, data=data, headers=headers)
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(260 * 1024 ** 2 + 1)
                if len(raw) > 260 * 1024 ** 2:
                    raise APIError('PROJECT_RESPONSE_LIMIT')
                return raw if binary else json.loads(raw)
        except urllib.error.HTTPError as error:
            try:
                value = json.loads(error.read(65536))
                code = value.get('error', 'PROJECT_HTTP_ERROR')
            except (ValueError, UnicodeError):
                code = 'PROJECT_HTTP_ERROR'
            if error.code == 400:
                self.session = None
            raise APIError(code, error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise APIError('PROJECT_CONNECTION_' + type(error).__name__) from None

    @staticmethod
    def _project(project):
        import re
        if not isinstance(project, str) or re.fullmatch(r'PRJ_[a-f0-9]{32}', project) is None:
            raise ValueError('Invalid project ID')
        return '/api/projects/' + project

    def projects(self):
        return self._request('/api/projects')

    def create(self, name):
        return self._request('/api/projects', {'name': name})

    def project(self, project):
        return self._request(self._project(project))

    def find_submission(self, project, submission_id):
        import re
        if re.fullmatch('[a-f0-9]{32}', submission_id) is None:
            raise ValueError('Invalid submission ID')
        return self._request(self._project(project) + '/batches/submission/' + submission_id)

    def submit(self, project, items, name='批量实验', submission_id=None, not_before=0, after_batch=None, failure_policy='stop'):
        sid = submission_id or secrets.token_hex(16)
        base = self._project(project)
        payload = {'name': name, 'items': items, 'submission_id': sid, 'not_before': not_before,
                   'after_batch': after_batch, 'failure_policy': failure_policy}
        existing = self.find_submission(project, sid)
        if existing['found']:
            # The backend rechecks the original intent; a reused ID with other
            # parameters must fail instead of returning an unrelated old result.
            return self._request(base + '/batches', payload)
        lease = self._request(base + '/lease', {'resource': 'batch', 'action': 'acquire'})
        try:
            try:
                return self._request(base + '/batches', dict(payload, lease=lease['nonce']))
            except APIError as error:
                if error.status:
                    raise
                raise SubmissionUncertain('PROJECT_SUBMISSION_UNCONFIRMED', task={'project': project, 'submission_id': sid}) from None
        finally:
            try:
                self._request(base + '/lease', {'resource': 'batch', 'action': 'release', 'nonce': lease['nonce']})
            except APIError:
                pass  # Lease expires; an accepted batch remains owned by the service.

    def batch(self, project, batch):
        import re
        if re.fullmatch(r'BATCH_[a-f0-9]{32}', batch) is None:
            raise ValueError('Invalid batch ID')
        return self._request(self._project(project) + '/batches/' + batch)

    def control(self, project, batch, action):
        self.batch(project, batch)  # Validate identity and scope before the mutation.
        if action not in ('pause', 'resume', 'cancel', 'recover'):
            raise ValueError('Unsupported batch action')
        base=self._project(project)
        lease=self._request(base+'/lease',{'resource':'batch','action':'acquire'})
        try:
            return self._request(base + '/batches/' + batch + '/control', {'action': action,'lease':lease['nonce']})
        finally:
            try:self._request(base+'/lease',{'resource':'batch','action':'release','nonce':lease['nonce']})
            except APIError:pass

    def wait(self, project, batch, timeout=3600, poll_seconds=2, on_change=None):
        if timeout <= 0 or not .2 <= poll_seconds <= 300:
            raise ValueError('Invalid wait interval')
        deadline, previous = time.monotonic() + timeout, None
        while True:
            value = self.batch(project, batch)
            rendered = json.dumps(value, sort_keys=True)
            if on_change and rendered != previous:
                on_change(value)
            previous = rendered
            if value['state'] in ('completed', 'failed', 'cancelled', 'interrupted'):
                return value
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise APIError('PROJECT_WAIT_TIMEOUT_TASK_RETAINED', task={'project': project, 'batch_id': batch})
            time.sleep(min(poll_seconds, remaining))

    def events(self, project, run_id, offset=0):
        return self._request(self._project(project) + '/events?' + urllib.parse.urlencode({'id': run_id, 'offset': offset}))

    def record(self, project, run_id):
        packet = self._request(self._project(project) + '/record?' + urllib.parse.urlencode({'id': run_id}))
        if packet.get('format') != 'fluxscope.record-packet.v1' or hashlib.sha256(packet['record_json'].encode()).hexdigest() != packet['sha256']:
            raise APIError('PROJECT_RECORD_INTEGRITY')
        return json.loads(packet['record_json'])

    def capsule(self, project):
        return self._request(self._project(project) + '/capsule', binary=True)

    def documents(self,project,kind):
        if kind not in ('label','layout','health','instrument','admission','alias'):raise ValueError('Unsupported document kind')
        result=[];after=''
        while True:
            page=self._request(self._project(project)+'/'+kind+'?'+urllib.parse.urlencode({'after':after}));result.extend(page)
            if len(page)<100:return result
            if len(result)>=5000:return result
            after=page[-1]['id']

    def save_document(self,project,kind,object_id,revision,document,run_id=None):
        if kind not in ('label','layout','health','instrument'):raise ValueError('Use the verified admission API for this document')
        return self._request(self._project(project)+'/'+kind,{'id':object_id,'revision':revision,'document':document,**({'run_id':run_id} if run_id else {})})

    def analysis(self,project,operation,**parameters):
        if operation not in ('health','labels','derive','align','coverage'):raise ValueError('Unsupported analysis')
        return self._request(self._project(project)+'/analysis',dict(parameters,operation=operation))

    def reference_template(self,project,run_id):
        return self._request(self._project(project)+'/reference-template?'+urllib.parse.urlencode({'id':run_id}))

    def verify_reference(self,project,run_id,reference,object_id,revision=0):
        return self._request(self._project(project)+'/verify',{'id':object_id,'revision':revision,'run_id':run_id,'reference':reference})

    def recommend(self,project,name,weight_id,admission_id,object_id,revision=0):
        return self._request(self._project(project)+'/recommend',{'id':object_id,'revision':revision,'name':name,'weight_id':weight_id,'admission_id':admission_id})

    def instrument_start(self,profile,connection,session_id=None,max_seconds=3600):
        if not self.loopback or self.credential is not None:raise ValueError('Instrument pairing requires the loopback owner')
        return self._request('/api/instruments/session',{'action':'start','session_id':session_id or secrets.token_hex(16),'profile':profile,'connection':connection,'max_seconds':max_seconds})

    def instrument_samples(self,session_id,after=0):
        if not self.loopback or self.credential is not None:raise ValueError('Instrument access requires the loopback owner')
        return self._request('/api/instruments/samples?'+urllib.parse.urlencode({'session':session_id,'after':after}))

    def instrument_stop(self,session_id):
        if not self.loopback or self.credential is not None:raise ValueError('Instrument access requires the loopback owner')
        return self._request('/api/instruments/session',{'action':'stop','session_id':session_id})
