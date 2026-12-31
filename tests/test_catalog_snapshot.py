"""Bounded complete directory, real authenticated HTTP and old-client fallback."""
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import gzip, json, sys, unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from resource_catalog import bounded_snapshot
from share_vm import ReadServer, canonical

TOKEN = 'synthetic-catalog-read-token-20261223'

def fixture_catalog():
    models = [{'id': 'm'+str(i), 'original_id': 'm'+str(i), 'name': '构造CNN' if i==9 else '构造GRU'+str(i), 'task_profile': {'id': 'soh' if i==9 else 'soc'}} for i in range(10)]
    datasets = [{'id': 'd'+str(i), 'name': '构造源NCM25 · 5 → 构造目标NCA25 · '+str(i+1) if i>=116 else '构造Panasonic · 25°C · 工况'+str(i+1), 'task_profile': {'id': 'soh' if i>=116 else 'soc'}, 'kind': 'normalized', 'files': {'path': {'sha256': 'a'*64, 'name': 'private-data.csv', 'size': 123}}} for i in range(446)]
    weights = [{'id': 'w'+str(i), 'name': '构造源NCM25 · 5 → 构造目标NCA25 · '+str(i-755) if i>=756 else '构造Panasonic · GRU · 25°C · 工况'+str(i+1), 'model_id': 'm9' if i>=756 else 'm0', 'files': {'path': {'sha256': 'b'*64, 'name': 'private-weight.pt', 'size': 321}}} for i in range(1086)]
    return {'datasets': datasets, 'models': models, 'weights': weights}

@contextmanager
def serving(catalog=None):
    server = ReadServer(('127.0.0.1', 0), TOKEN, (catalog or fixture_catalog(), {}))
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, 'http://127.0.0.1:'+str(server.server_port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

def read(base, query, authorized=True, encoding='identity'):
    headers = {'Accept-Encoding': encoding}
    if authorized:
        headers['Authorization'] = 'Bearer '+TOKEN
    with urlopen(Request(base+'/api/resources?'+query, headers=headers), timeout=10) as response:
        raw = response.read()
        assert int(response.headers['Content-Length']) == len(raw)
        if response.headers.get('Content-Encoding') == 'gzip':
            raw = gzip.decompress(raw)
        return json.loads(raw)

class CatalogSnapshot(unittest.TestCase):
    def test_exact_byte_boundary_and_multilingual_size(self):
        rows = [{'id':'x', 'name':'长名称→目标'}]
        expected = bounded_snapshot(rows, {'total':1}, canonical)
        self.assertIsNotNone(expected)
        self.assertEqual(bounded_snapshot(rows, {'total':1}, canonical, byte_limit=len(expected)), expected)
        self.assertIsNone(bounded_snapshot(rows, {'total':1}, canonical, byte_limit=len(expected)-1))
        self.assertEqual(json.loads(bounded_snapshot([], {'total':0}, canonical))['items'], [])

    def test_count_bound_precedes_encoding_and_byte_bound_stops_early(self):
        def forbidden(_):
            raise AssertionError('oversized count must not be serialized')
        self.assertIsNone(bounded_snapshot([{}]*5001, {}, forbidden))
        calls=[]
        def encode(value):
            calls.append(value)
            return canonical(value)
        self.assertIsNone(bounded_snapshot([{'name':'x'*1000}]*1000, {}, encode, byte_limit=200))
        self.assertEqual(len(calls), 2)

    def test_one_response_equals_every_legacy_part_and_preserves_names(self):
        with serving() as (server, base):
            full=read(base, 'view=index&part=0&bulk=1')
            self.assertTrue(full['bulk'])
            self.assertIsNone(full['next'])
            self.assertEqual(full['total'], 1542)
            self.assertEqual(full['items'], server.catalog_summaries)
            self.assertTrue(all('files' not in row for row in full['items']))
            old=[]
            for i in range(len(server.catalog_parts)):
                part=read(base, 'view=index&part='+str(i)+'&revision='+full['revision'])
                self.assertNotIn('bulk', part)
                self.assertLessEqual(len(part['items']), 200)
                old.extend(part['items'])
            self.assertEqual(old, full['items'])
            self.assertEqual(read(base, 'view=index&part=0&bulk=1', encoding='gzip'), full)

    def test_authentication_and_revision_checks_still_apply(self):
        with serving() as (server, base):
            with self.assertRaises(HTTPError) as error:
                read(base, 'view=index&part=0&bulk=1', authorized=False)
            self.assertEqual(error.exception.code, 401)
            with self.assertRaises(HTTPError) as error:
                read(base, 'view=index&part=0&bulk=1&revision='+'0'*64)
            self.assertEqual(error.exception.code, 409)
            unchanged=read(base, 'view=index&part=0&bulk=1&known_revision='+server.catalog_revision)
            self.assertTrue(unchanged['unchanged'])
            self.assertNotIn('items', unchanged)

    def test_excessive_count_and_long_unicode_payload_fall_back(self):
        for rows in ([{'id':str(i), 'name':'构造数据'+str(i)} for i in range(5001)],
                     [{'id':str(i), 'name':'长'*192, 'collection':'组'*192} for i in range(1200)]):
            with serving({'datasets':rows, 'models':[], 'weights':[]}) as (server, base):
                self.assertIsNone(server.catalog_snapshot)
                part=read(base, 'view=index&part=0&bulk=1')
                self.assertNotIn('bulk', part)
                self.assertEqual(part['next'], 1)
                self.assertLessEqual(len(part['items']), 200)

    def test_revision_change_rebuilds_snapshot_and_parts_together(self):
        with serving() as (server, base):
            previous=read(base, 'view=index&part=0&bulk=1')
            server.catalog_summaries[0]['name']='已更新的完整原始名称'
            server.catalog_revision='e'*64
            updated=read(base, 'view=index&part=0&bulk=1&known_revision='+previous['revision'])
            self.assertEqual(updated['revision'], 'e'*64)
            self.assertEqual(updated['items'][0]['name'], '已更新的完整原始名称')
            part=read(base, 'view=index&part=0')
            self.assertEqual(part['revision'], updated['revision'])
            self.assertEqual(part['items'][0], updated['items'][0])
            self.assertTrue(read(base, 'view=index&part=0&bulk=1&known_revision='+updated['revision'])['unchanged'])

if __name__ == '__main__':
    unittest.main()
