import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.dataio import chart_preview, prepare, preview
from app.worker import run


class InputValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve()
        context = patch('app.storage.ROOT', self.directory)
        context.start()
        self.addCleanup(context.stop)

    def test_chart_preview_preserves_file_values_and_bounds_rows(self):
        entry = self.directory / 'raw.csv'
        entry.write_text('load,speed,group\n0,-30,A\n,120,B\n12,250,C\n' + '0,91,C\n' * 2000, encoding='utf-8')
        graph = chart_preview(entry)
        self.assertEqual((graph['rows'], graph['shown'], graph['columns']), (2003, 2000, ['load', 'speed']))
        self.assertEqual(graph['values'][0][:4], [0, None, 12, 0])
        self.assertEqual(graph['values'][1][:3], [-30, 120, 250])
        self.assertEqual(len(graph['values'][0]), 2000)

    def test_blank_and_zero_in_csv(self):
        entry = self.directory / 'rows.csv'
        entry.write_text('t,x,SOC,extra\n0,1,.5,\n1,2, ,extra\n1,3,0,\n', encoding='utf-8')
        req = dict(data_path=entry.name, target_column='SOC', time_column='t')
        self.assertEqual(preview(entry)['numeric']['SOC']['missing_rows'], 1)
        with self.assertRaisesRegex(ValueError, r'第2条数据.*「SOC」'):
            prepare(dict(req, max_points=1), {'features': ['x']})
        _, observed, truth, times, original = prepare(dict(req, target_column=''), {'features': ['x']})
        self.assertEqual((observed[:, 0].tolist(), truth, times.tolist(), original), ([1, 2, 3], None, [0, 1, 1], 3))
        entry.write_text('t,x,SOC\n0,1,.5\n1,2,0\n', encoding='utf-8')
        self.assertEqual(prepare(req, {'features': ['x']})[2].tolist(), [50, 0])
        entry.write_text('t,x,SOC\n0,1,.5\n,,\n1,2,0\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, r'第2条数据.*「x」'):
            prepare(req, {'features': ['x']})

    def test_json_and_json_lines_reject_bool_null_and_unassigned_values(self):
        base = [dict(t=0, x=1, SOC=.5), dict(t=1, x=2, SOC=0)]
        for suffix in ['json','jsonl']:
            entry = self.directory / ('rows.'+suffix)
            req = dict(data_path=entry.name, target_column='SOC', time_column='t')
            for column, value in [('SOC', False), ('SOC', None), ('t', True), ('t', ' '), ('x', False), ('x', [0])]:
                with self.subTest(suffix=suffix,column=column,value=value):
                    rows = [base[0],dict(base[1], **{column: value})]
                    content = json.dumps(rows) if suffix == 'json' else '\n'.join(map(json.dumps, rows))
                    entry.write_text(content, encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, rf'第2条数据.*「{column}」'):
                        prepare(req, {'features': ['x']})

    def test_local_worker_exports_no_scores_and_does_not_run_on_invalid_input(self):
        (self.directory / 'rows.csv').write_text('t,x,SOC\n0,1,.5\n1,2, \n2,3,0\n', encoding='utf-8')
        (self.directory / 'weight.txt').write_text('synthetic', encoding='utf-8')
        (self.directory / 'predictor.py').write_text(
            'class Predictor:\n    def predict_one(self, vector): return .5\ndef create(context): return Predictor()\n',
            encoding='utf-8')
        req = dict(data_path='rows.csv', weight_path='weight.txt', target_column='SOC', time_column='t',
                   speed='max', warmup=1,
                   model=dict(features=['x'], adapter='python', plugin_path='predictor.py', output_factor=100))
        job = self.directory / 'request.json'
        job.write_text(json.dumps(req), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, r'第2条数据.*「SOC」'):
            run(job)
        self.assertFalse((self.directory / 'predictions.csv').exists())
        job.write_text(json.dumps(dict(req, target_column='')), encoding='utf-8')
        run(job)
        result = json.loads((self.directory / 'summary.json').read_text(encoding='utf-8'))
        self.assertEqual((result['processed'], result['scored'], result['RMSE']), (3, 0, None))
        with (self.directory / 'predictions.csv').open(encoding='utf-8-sig', newline='') as file:
            self.assertEqual([(row['truth'],row['error'],row['is_scored']) for row in csv.DictReader(file)],
                             [('', '', 'False')] * 3)

    def test_datetime_fallback_and_decreasing_time(self):
        entry = self.directory / 'clock.csv'
        req = dict(data_path=entry.name, time_column='t')
        entry.write_text('t,x\n2026-01-01T00:00:00Z,1\n2026-01-01T00:00:02Z,2\n', encoding='utf-8')
        self.assertEqual(prepare(req, {'features': ['x']})[3].tolist(), [0, 2])
        entry.write_text('t,x\n2026-01-01T00:00:00Z,1\n,2\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, r'第2条数据.*「t」'):
            prepare(req, {'features': ['x']})
        entry.write_text('t,x\n1,1\n0,2\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, r'第2条数据.*非递减'):
            prepare(req, {'features': ['x']})


if __name__ == '__main__':
    unittest.main()
