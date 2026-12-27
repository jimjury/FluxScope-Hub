"""Declarative read-only instrument profiles; calibration never alters model scalers."""
import ipaddress
import json
import math
import re
import socket
import ssl
import struct
import time
import uuid
from app.project_store import ProjectError, finite, label, pack

TYPES = {'u16': (1, 'H'), 'i16': (1, 'h'), 'u32': (2, 'I'), 'i32': (2, 'i'), 'f32': (2, 'f'), 'f64': (4, 'd')}


def validate_profile(p):
    if not isinstance(p, dict) or p.get('format') != 'fluxscope.instrument.v1' or p.get('protocol') not in ('serial-text', 'modbus-tcp', 'mqtt'):
        raise ProjectError('INSTRUMENT_FORMAT')
    if set(p)-{'format','name','source_id','revision','protocol','fields','unit_id','poll_seconds','topic'}:
        raise ProjectError('INSTRUMENT_PROFILE_FIELD_UNSUPPORTED')
    label(p.get('name'))
    label(p.get('source_id'), 128)
    if type(p.get('revision')) is not int or p['revision'] < 1:
        raise ProjectError('INSTRUMENT_REVISION')
    fields = p.get('fields')
    if not isinstance(fields, list) or not 1 <= len(fields) <= 16:
        raise ProjectError('INSTRUMENT_FIELDS')
    names = set()
    for f in fields:
        if not isinstance(f,dict) or set(f)-{'name','key','unit','calibrated_unit','type','address','function','byte_order','word_order','minimum','maximum','calibration'}:
            raise ProjectError('INSTRUMENT_FIELD_UNSUPPORTED')
        label(f.get('name'), 64)
        if f['name'] in names:
            raise ProjectError('INSTRUMENT_FIELD_DUPLICATE')
        names.add(f['name'])
        if not isinstance(f.get('unit', ''), str) or len(f.get('unit', '')) > 32:
            raise ProjectError('INSTRUMENT_UNIT')
        if 'key' in f:
            label(f['key'],64)
        if 'calibrated_unit' in f and (not isinstance(f['calibrated_unit'],str) or len(f['calibrated_unit'])>32):
            raise ProjectError('INSTRUMENT_UNIT')
        if p['protocol'] == 'modbus-tcp':
            if f.get('type') not in TYPES or type(f.get('address')) is not int or not 0 <= f['address'] <= 65536 - TYPES[f['type']][0] or f.get('function', 4) not in (3, 4) or f.get('byte_order', 'big') not in ('big', 'little') or f.get('word_order', 'big') not in ('big', 'little'):
                raise ProjectError('INSTRUMENT_READ_REGISTER')
        if 'minimum' in f:
            finite(f['minimum'], -1e300, 1e300)
        if 'maximum' in f:
            finite(f['maximum'], -1e300, 1e300)
        if 'minimum' in f and 'maximum' in f and f['minimum'] > f['maximum']:
            raise ProjectError('INSTRUMENT_RANGE')
        if 'calibration' in f:
            c = f['calibration']
            if not isinstance(c,dict) or set(c)-{'version','scale','offset'}:
                raise ProjectError('INSTRUMENT_CALIBRATION_INVALID')
            label(c.get('version'), 80)
            finite(c.get('scale', 1), -1e100, 1e100)
            finite(c.get('offset', 0), -1e100, 1e100)
    if p['protocol'] == 'modbus-tcp':
        if type(p.get('unit_id', 1)) is not int or not 1 <= p.get('unit_id', 1) <= 247:
            raise ProjectError('INSTRUMENT_UNIT_ID')
        finite(p.get('poll_seconds', 1), .1, 3600)
    if p['protocol'] == 'mqtt':
        topic = p.get('topic')
        if not isinstance(topic, str) or not topic or len(topic.encode()) > 512 or '\x00' in topic:
            raise ProjectError('INSTRUMENT_TOPIC')
        # MQTT wildcards are whole topic levels; bounded receive remains mandatory.
        levels = topic.split('/')
        if any('#' in v and (v != '#' or i != len(levels) - 1) or '+' in v and v != '+' for i, v in enumerate(levels)):
            raise ProjectError('INSTRUMENT_TOPIC')
    pack(p)
    return p


def sample(profile, values, seq, acquired=None, clock_domain=None, received=None):
    validate_profile(profile)
    raw, calibrated = {}, {}
    for field in profile['fields']:
        value = values.get(field.get('key', field['name']))
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ProjectError('INSTRUMENT_SAMPLE_INVALID')
        raw[field['name']] = value
        c = field.get('calibration', {})
        converted = value * c.get('scale', 1) + c.get('offset', 0)
        if not math.isfinite(converted):
            raise ProjectError('INSTRUMENT_CALIBRATION_OVERFLOW')
        calibrated[field['name']] = converted
    if type(seq) is not int or not 0 <= seq <= 9007199254740991:
        raise ProjectError('INSTRUMENT_SEQUENCE')
    if acquired is not None:
        finite(acquired, -1e15, 1e15)
        label(clock_domain, 128)
    return {'format': 'fluxscope.sample.v1', 'source_id': profile['source_id'], 'seq': seq, 'sample_time': acquired,
            'clock_domain': clock_domain if acquired is not None else None, 'receive_time': received if received is not None else time.monotonic(),
            'receive_clock': 'service.monotonic', 'values': raw, 'calibrated_values': calibrated, 'profile_revision': profile['revision'],
            'calibration_versions': {f['name']: f['calibration']['version'] for f in profile['fields'] if f.get('calibration')}}


def exact(sock, size):
    raw = bytearray()
    while len(raw) < size:
        part = sock.recv(size - len(raw))
        if not part:
            raise ProjectError('INSTRUMENT_DISCONNECTED')
        raw.extend(part)
    return bytes(raw)


def destination(host, port, allow_loopback=False):
    # Pair instruments explicitly by IP. No DNS rebinding or arbitrary URI schemes.
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ProjectError('INSTRUMENT_USE_PAIRED_IP') from exc
    if address.is_multicast or address.is_unspecified or address.is_link_local or address.is_loopback and not allow_loopback:
        raise ProjectError('INSTRUMENT_ADDRESS')
    if type(port) is not int or not 1 <= port <= 65535:
        raise ProjectError('INSTRUMENT_PORT')
    return str(address), port


class Modbus:
    def __init__(self, profile, host, port=502, timeout=2, allow_loopback=False):
        self.profile = validate_profile(profile)
        if profile['protocol'] != 'modbus-tcp':
            raise ProjectError('INSTRUMENT_PROTOCOL')
        self.target = destination(host, port, allow_loopback)
        self.timeout, self.transaction, self.sock = finite(timeout, .1, 10), 0, None

    def open(self):
        self.sock = socket.create_connection(self.target, self.timeout)
        self.sock.settimeout(self.timeout)
        return self

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def read(self, seq):
        if self.sock is None:
            raise ProjectError('INSTRUMENT_NOT_CONNECTED')
        values = {}
        for field in self.profile['fields']:
            count, fmt = TYPES[field['type']]
            self.transaction = (self.transaction + 1) & 0xffff
            unit, function = self.profile.get('unit_id', 1), field.get('function', 4)
            payload = struct.pack('>BBHH', unit, function, field['address'], count)
            self.sock.sendall(struct.pack('>HHH', self.transaction, 0, len(payload)) + payload)
            tx, protocol, size = struct.unpack('>HHH', exact(self.sock, 6))
            if tx != self.transaction or protocol != 0 or not 3 <= size <= 254:
                raise ProjectError('INSTRUMENT_MODBUS_HEADER')
            data = exact(self.sock, size)
            if data[0] != unit or data[1] != function or data[2] != 2 * count or len(data) != 3 + 2 * count:
                raise ProjectError('INSTRUMENT_MODBUS_RESPONSE')
            words = [data[i:i + 2] for i in range(3, len(data), 2)]
            if field.get('word_order', 'big') == 'little':
                words.reverse()
            if field.get('byte_order', 'big') == 'little':
                words = [w[::-1] for w in words]
            values[field['name']] = struct.unpack('>' + fmt, b''.join(words))[0]
        return sample(self.profile, values, seq)


class MQTT:
    """MQTT 3.1.1 clean-session subscribe-only client, requested QoS0, 16KiB packets.

    Broker delivery is explicitly at-most-once. No retained state is treated as a
    new acquisition without its retained flag in the returned provenance.
    """
    def __init__(self, profile, host, port=8883, tls=True, username=None, password=None, timeout=2, allow_loopback=False):
        self.profile = validate_profile(profile)
        if profile['protocol'] != 'mqtt':
            raise ProjectError('INSTRUMENT_PROTOCOL')
        self.target = destination(host, port, allow_loopback)
        self.tls, self.username, self.password = tls, username, password
        if password is not None and username is None:
            raise ProjectError('INSTRUMENT_MQTT_USERNAME_REQUIRED')
        if not tls and (username is not None or password is not None):
            raise ProjectError('INSTRUMENT_CREDENTIALS_REQUIRE_TLS')
        self.timeout, self.sock = finite(timeout, .1, 10), None
        self.last_io = time.monotonic()
        self.ping_at = None

    @staticmethod
    def text(value):
        raw = value.encode('utf-8')
        if not raw or len(raw) > 1024 or b'\0' in raw:
            raise ProjectError('INSTRUMENT_MQTT_TEXT')
        return struct.pack('>H', len(raw)) + raw

    def send(self, kind, body=b''):
        size, encoded = len(body), bytearray()
        while True:
            digit = size % 128
            size //= 128
            encoded.append(digit | (128 if size else 0))
            if not size:
                break
        self.sock.sendall(bytes([kind]) + encoded + body)
        self.last_io = time.monotonic()

    def packet(self):
        kind = exact(self.sock, 1)[0]
        size, factor = 0, 1
        try:
            for _ in range(4):
                byte = exact(self.sock, 1)[0]
                size += (byte & 127) * factor
                if size > 16384:
                    raise ProjectError('INSTRUMENT_MQTT_PACKET_LIMIT')
                if not byte & 128:
                    return kind, exact(self.sock, size)
                factor *= 128
        except socket.timeout as exc:
            raise ProjectError('INSTRUMENT_MQTT_PARTIAL_TIMEOUT') from exc
        raise ProjectError('INSTRUMENT_MQTT_HEADER')

    def open(self):
        self.sock = socket.create_connection(self.target, self.timeout)
        self.sock.settimeout(self.timeout)
        try:
            if self.tls:
                self.sock = ssl.create_default_context().wrap_socket(self.sock, server_hostname=self.target[0])
            flags = 2 | (128 if self.username is not None else 0) | (64 if self.password is not None else 0)
            payload = self.text('fluxscope-' + uuid.uuid4().hex[:20])
            if self.username is not None:
                payload += self.text(self.username)
            if self.password is not None:
                payload += self.text(self.password)
            self.send(0x10, self.text('MQTT') + bytes([4, flags]) + struct.pack('>H', 30) + payload)
            if self.packet() != (0x20, b'\0\0'):
                raise ProjectError('INSTRUMENT_MQTT_CONNECT')
            self.send(0x82, b'\0\1' + self.text(self.profile['topic']) + b'\0')
            if self.packet() != (0x90, b'\0\1\0'):
                raise ProjectError('INSTRUMENT_MQTT_SUBSCRIBE')
            return self
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.sock is not None:
            try:
                self.send(0xe0)
            except OSError:
                pass
            self.sock.close()
            self.sock = None

    def read(self, seq):
        while True:
            try:
                kind, raw = self.packet()
            except socket.timeout:
                if self.ping_at is not None and time.monotonic() - self.ping_at > 10:
                    raise ProjectError('INSTRUMENT_MQTT_KEEPALIVE')
                if self.ping_at is None and time.monotonic() - self.last_io > 10:
                    self.send(0xc0)
                    self.ping_at = time.monotonic()
                return None
            if kind == 0xd0 and not raw:
                self.last_io = time.monotonic()
                self.ping_at = None
                continue
            if kind >> 4 != 3 or kind & 14 or len(raw) < 2:
                raise ProjectError('INSTRUMENT_MQTT_PUBLISH')
            n = struct.unpack('>H', raw[:2])[0]
            if not 0 < n <= len(raw) - 2:
                raise ProjectError('INSTRUMENT_MQTT_TOPIC')
            topic = raw[2:2 + n].decode('utf-8')
            requested = self.profile['topic'].split('/')
            actual = topic.split('/')
            if topic.startswith('$') and requested[0] in ('#', '+') or any(i >= len(actual) or part not in ('+', '#') and part != actual[i] for i, part in enumerate(requested) if part != '#') or requested[-1] != '#' and len(actual) != len(requested) or any(c in topic for c in ('\0', '#', '+')):
                raise ProjectError('INSTRUMENT_MQTT_UNEXPECTED_TOPIC')
            value = json.loads(raw[2 + n:].decode('utf-8'), parse_constant=lambda _: (_ for _ in ()).throw(ProjectError('INSTRUMENT_SAMPLE_INVALID')))
            if not isinstance(value, dict):
                raise ProjectError('INSTRUMENT_SAMPLE_INVALID')
            # Only JSON numeric fields declared by the profile enter the sample.
            result = sample(self.profile, value.get('values', value), seq, value.get('sample_time'), value.get('clock_domain'))
            source_seq=value.get('seq')
            if source_seq is not None:
                if type(source_seq) is int and 0<=source_seq<=9007199254740991:result['source_seq']=str(source_seq)
                elif isinstance(source_seq,str) and re.fullmatch('[0-9]{1,20}',source_seq):result['source_seq']=source_seq
                else:raise ProjectError('INSTRUMENT_SEQUENCE')
            result.update(topic=topic, retained=bool(kind & 1), mqtt_qos=0)
            return result
