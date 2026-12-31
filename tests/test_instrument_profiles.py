"""Real loopback protocol peers; these are not physical-instrument evidence."""
import copy
import json
from pathlib import Path
import socket
import struct
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from app.instruments import Modbus, MQTT, sample, validate_profile
from app.project_store import ProjectError


def exact(sock, count):
    raw = b''
    while len(raw) < count:
        part = sock.recv(count - len(raw))
        if not part:
            raise AssertionError('test peer closed before expected frame')
        raw += part
    return raw


class Profiles(unittest.TestCase):
    def profile(self, protocol='modbus-tcp'):
        return {'format': 'fluxscope.instrument.v1', 'name': '用户仪器模板', 'source_id': 'sensor-original-id', 'revision': 3, 'protocol': protocol, 'unit_id': 7,
                'fields': [{'name': 'force', 'unit': 'N', 'type': 'i16', 'address': 16, 'function': 3, 'calibration': {'version': 'calibration-original-v2', 'scale': 2, 'offset': 1}},
                           {'name': 'speed', 'unit': 'm/s', 'type': 'f32', 'address': 32, 'function': 4, 'word_order': 'little'}]}

    def peer(self, fn):
        server = socket.socket()
        server.bind(('127.0.0.1', 0)); server.listen(1); server.settimeout(3)
        errors = []
        def run():
            try:
                sock, _ = server.accept()
                with sock:
                    sock.settimeout(3)
                    fn(sock)
            except BaseException as exc:
                errors.append(exc)
            finally:
                server.close()
        thread = threading.Thread(target=run, daemon=True); thread.start()
        def check():
            thread.join(4)
            self.assertFalse(thread.is_alive(), 'protocol peer did not terminate')
            if errors:
                raise errors[0]
        self.addCleanup(check)
        return server.getsockname()[1]

    def test_modbus_only_reads_and_decodes_original_signed_and_word_order_values(self):
        seen = []
        def device(sock):
            for tx, function, address, count, payload in [(1, 3, 16, 1, b'\xff\xfe'), (2, 4, 32, 2, b'\0\0\xc1\x48')]:
                request = exact(sock, 12)
                self.assertEqual(request, struct.pack('>HHHBBHH', tx, 0, 6, 7, function, address, count))
                seen.append(function)
                body = bytes([7, function, len(payload)]) + payload
                sock.sendall(struct.pack('>HHH', tx, 0, len(body)) + body)
        port = self.peer(device)
        client = Modbus(self.profile(), '127.0.0.1', port, allow_loopback=True).open()
        try:
            got = client.read(9)
        finally:
            client.close()
        self.assertEqual(seen, [3, 4])
        self.assertEqual(got['values'], {'force': -2, 'speed': -12.5})
        self.assertEqual(got['calibrated_values'], {'force': -3, 'speed': -12.5})
        self.assertEqual(got['seq'], 9); self.assertIsNone(got['sample_time'])
        self.assertEqual(got['calibration_versions']['force'], 'calibration-original-v2')

    def test_write_register_profile_and_unpaired_destination_rejected(self):
        value = self.profile(); value['fields'][0]['function'] = 6
        with self.assertRaises(ProjectError):
            validate_profile(value)
        for host in ('http://host/path', '0.0.0.0', '224.0.0.1', '127.0.0.1'):
            with self.assertRaises(ProjectError):
                Modbus(self.profile(), host)

    @staticmethod
    def mqtt_packet(sock):
        header = exact(sock, 1)[0]; size, factor = 0, 1
        for _ in range(4):
            n = exact(sock, 1)[0]; size += (n & 127) * factor
            if not n & 128:
                return header, exact(sock, size)
            factor *= 128
        raise AssertionError('invalid client MQTT remaining length')

    def test_mqtt_real_subscribe_receives_declared_fields_with_both_clocks(self):
        p = self.profile('mqtt'); p['topic'] = 'lab/+'
        def broker(sock):
            kind, raw = self.mqtt_packet(sock)
            self.assertEqual(kind, 0x10); self.assertEqual(raw[:10], b'\0\4MQTT\4\2\0\x1e')
            sock.sendall(b'\x20\2\0\0')
            kind, raw = self.mqtt_packet(sock)
            self.assertEqual((kind, raw), (0x82, b'\0\1\0\5lab/+\0'))
            sock.sendall(b'\x90\3\0\1\0')
            raw = b'\0\5lab/a' + b'{"values":{"force":5,"speed":2},"sample_time":7.5,"clock_domain":"instrument.boot"}'
            self.assertLess(len(raw), 128)
            sock.sendall(bytes([0x31, len(raw)]) + raw)
            self.assertEqual(self.mqtt_packet(sock), (0xe0, b''))
        port = self.peer(broker)
        client = MQTT(p, '127.0.0.1', port, tls=False, allow_loopback=True).open()
        try:
            got = client.read(10)
        finally:
            client.close()
        self.assertEqual(got['values'], {'force': 5, 'speed': 2})
        self.assertEqual(got['sample_time'], 7.5); self.assertEqual(got['clock_domain'], 'instrument.boot')
        self.assertTrue(got['retained']); self.assertEqual(got['mqtt_qos'], 0)
        self.assertGreater(got['receive_time'], 0)

    def test_calibration_and_plaintext_credentials_do_not_touch_model_scaler(self):
        profile = self.profile('serial-text'); before = copy.deepcopy(profile)
        got = sample(profile, {'force': 0, 'speed': 4}, 0)
        self.assertEqual(profile, before); self.assertEqual(got['values']['force'], 0); self.assertEqual(got['calibrated_values']['force'], 1)
        p = self.profile('mqtt'); p['topic'] = 'lab/a'
        with self.assertRaises(ProjectError):
            MQTT(p, '192.168.1.5', tls=False, username='operator', password='private-test')
        with self.assertRaises(ProjectError):
            MQTT(p, '192.168.1.5', password='private-test')


if __name__ == '__main__':
    unittest.main()
