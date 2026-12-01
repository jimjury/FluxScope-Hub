import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.contract import input_columns, output_specs, output_values, target_bindings
from app.worker import run


class ModelContractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.model = dict(adapter='python', plugin_path='adapter.py',
                          features=['a', 'b', 'c', 'd'],
                          outputs=[dict(id='Temp', unit='°C'), dict(id='Energy', unit='kWh', factor=2)])
        mock = patch('app.storage.ROOT', self.root)
        mock.start()
        self.addCleanup(mock.stop)
        (self.root/'weight').write_text('fixture', encoding='utf8')
        (self.root/'rows.csv').write_text('sensorB,sensorA,d,c,time,t_truth,e_truth,unused\n2,1,4,3,0,3,7,\n3,2,5,4,1,5,10,\n4,3,6,5,2,0,13,\n', encoding='utf8')
        (self.root/'adapter.py').write_text(
            "class Predictor:\n    def predict_one(self,x): return {'Energy':x[2]+x[3], 'Temp':x[0]+x[1]}\ndef create(context): return Predictor()\n",encoding='utf8')
        self.req = dict(model=self.model, weight_path='weight', data_path='rows.csv',
                        mapping={'a':'sensorA','b':'sensorB'},
                        targets={'Temp':{'column':'t_truth','factor':1},'Energy':{'column':'e_truth','factor':2}},
                        time_column='time',speed='max',warmup=1)

    def execute(self, name, req):
        target=self.root/name
        target.mkdir()
        f=target/'request.json'
        f.write_text(json.dumps(req),encoding='utf8')
        run(f)
        return target

    def test_four_inputs_two_outputs_units_mapping_and_scores(self):
        d=self.execute('scored',self.req)
        summary=json.loads((d/'summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['outputs'],output_specs(self.model))
        self.assertEqual(summary['target_metrics']['Temp']['scored'],2)
        self.assertAlmostEqual(summary['target_metrics']['Temp']['RMSE'],(49/2)**.5)
        self.assertAlmostEqual(summary['target_metrics']['Energy']['MAE'],3)
        with (d/'predictions.csv').open(encoding='utf-8-sig',newline='') as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(rows[2]['output.Temp.truth'],'0.0')
        self.assertEqual(rows[2]['output.Energy.prediction'],'22.0')
        self.assertEqual(rows[0]['input.1.a'],'1.0')
        self.assertEqual(rows[0]['input.4.d'],'4.0')

    def test_chart_coordinate_has_no_effect_on_replay_time_or_scores(self):
        d=self.execute('with_axis',dict(self.req,axis_column='sensorA'))
        rows=list(csv.DictReader((d/'predictions.csv').read_text(encoding='utf-8-sig').splitlines()))
        self.assertEqual([float(r['axis_x']) for r in rows],[1,2,3])
        self.assertEqual([float(r['time']) for r in rows],[0,1,2])
        self.assertEqual(json.loads((d/'summary.json').read_text(encoding='utf-8'))['target_metrics']['Temp']['scored'],2)
        with self.assertRaisesRegex(ValueError,'横轴列.*非递减'):
            self.execute('decreasing_axis',dict(self.req,axis_column='t_truth'))
        with self.assertRaisesRegex(ValueError,'横轴列.*unused'):
            self.execute('blank_axis',dict(self.req,axis_column='unused'))

    def test_missing_truth_allowed_only_when_unbound(self):
        (self.root/'rows.csv').write_text('sensorB,sensorA,d,c,time,t_truth,e_truth\n2,1,4,3,0,3,\n3,2,5,4,1,5,10\n4,3,6,5,2,0,13\n',encoding='utf8')
        with self.assertRaisesRegex(ValueError,'第1条数据.*e_truth'):
            self.execute('blocked',self.req)
        self.assertFalse((self.root/'blocked'/'predictions.csv').exists())
        targets={'Temp':self.req['targets']['Temp']}
        good=self.execute('partial',dict(self.req,targets=targets))
        summary=json.loads((good/'summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['processed'],3)
        self.assertEqual(summary['target_metrics']['Energy'],dict(scored=0,RMSE=None,MAE=None))
        self.assertEqual(summary['target_metrics']['Temp']['scored'],2)
        no_labels=self.execute('unscored',dict(self.req,targets={}))
        with (no_labels/'predictions.csv').open(encoding='utf-8-sig',newline='') as f:
            self.assertTrue(all(r['output.Energy.is_scored']=='False' and not r['output.Temp.truth'] for r in csv.DictReader(f)))

    def test_contract_rejects_wrong_width_and_spurious_columns(self):
        with self.assertRaisesRegex(ValueError,'返回形状'):
            output_values([1],output_specs(self.model))
        with self.assertRaisesRegex(ValueError,'输出键'):
            output_values({'Bogus':1},output_specs(self.model))
        for mapping in ({'a':'','b':'sensorB'},{'a':'same','b':'same'},{'a':'sensorA','bogus':'x'}):
            with self.assertRaises(ValueError):
                input_columns(self.model,mapping)
        for rules in ({'NotOutput':{'column':'t_truth'}},{'Temp':{'column':'x'},'Energy':{'column':'x'}}):
            with self.assertRaises(ValueError):
                target_bindings({'targets':rules},output_specs(self.model))
        with self.assertRaisesRegex(ValueError,'Missing feature columns'):
            self.execute('missing',dict(self.req,mapping={'a':'sensorA'}))
        with self.assertRaisesRegex(ValueError,'真值列不得'):
            self.execute('leak',dict(self.req,targets={'Temp':{'column':'sensorA'}}))

    def test_torch_builtin_and_torchscript_vector_outputs(self):
        from importlib.util import find_spec
        if find_spec('torch') is None:
            self.skipTest('PyTorch is optional for Python adapters')
        import torch
        from app.adapters import create
        from models.network import Network
        import numpy as np
        net=Network(4,2,2,'GRU',2,3,2)
        for parameter in net.parameters():
            parameter.data.zero_()
        net.head[3].bias.data.copy_(torch.tensor([1.5,-2.5]))
        path=self.root/'multi.pt'
        torch.save(net.state_dict(),path)
        model=dict(self.model,adapter='builtin',architecture='GRU')
        x=np.zeros(4,dtype='float32')
        self.assertEqual(create(model,path).predict_one(x).tolist(),[1.5,-2.5])
        with self.assertRaisesRegex(ValueError,'输入维度'):
            create(dict(model,features=['a','b']),path)
        with self.assertRaisesRegex(ValueError,'输出维度'):
            create(dict(model,outputs=[model['outputs'][0]]),path)
        class Two(torch.nn.Module):
            def forward(self,x):
                return x[..., :2] * 2
        script_path=self.root/'multi.jit'
        torch.jit.trace(Two(),torch.zeros(1,1,4)).save(str(script_path))
        y=np.array([1.,2.,3.,4.],dtype='float32')
        self.assertEqual(create(dict(self.model,adapter='torchscript'),script_path).predict_one(y).tolist(),[2.,4.])

    def test_onnx_dense_vector_output(self):
        from importlib.util import find_spec
        if find_spec('onnx') is None or find_spec('onnxruntime') is None:
            self.skipTest('ONNX runtime is optional')
        import onnx, onnxruntime
        import numpy as np
        from app.adapters import create
        h=onnx.helper
        x=h.make_tensor_value_info('sensor',onnx.TensorProto.FLOAT,[1,'T',4])
        y=h.make_tensor_value_info('targets',onnx.TensorProto.FLOAT,[1,'T',2])
        matrix=onnx.numpy_helper.from_array(np.array([[1,0],[0,1],[1,0],[0,1]],dtype='float32'),'projection')
        op=h.make_node('MatMul',['sensor','projection'],['targets'])
        graph=h.make_graph([op],'known-two-targets',[x],[y],[matrix])
        onnx_path=self.root/'two.onnx'
        onnx.save(h.make_model(graph,ir_version=9,opset_imports=[h.make_opsetid('',13)]),onnx_path)
        model=dict(self.model,adapter='onnx')
        result=create(model,onnx_path).predict_one(np.array([1.,2.,3.,4.],dtype='float32'))
        self.assertEqual(result.tolist(),[4.,6.])
        with self.assertRaisesRegex(ValueError,'输入维度'):
            create(dict(model,features=['a','b']),onnx_path)
