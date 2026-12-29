"""Actual Python worker/plugin with deterministic scheduler; not physical throughput."""
import json,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
from app.worker import run

class Clock:
 def __init__(self):self.value=0.;self.waited=0.;self.hook=None
 def counter(self):return self.value
 def work(self):self.value+=.01
 def sleep(self,delay):
  self.waited+=delay;self.value+=delay
  if self.hook:self.hook()

class PlaybackWorker(unittest.TestCase):
 def test_rates_results_timing_and_stop(self):
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder).resolve();(root/'weight').write_text('fixture');(root/'rows.csv').write_text('a,b,time,truth\n'+''.join(f'{i},2,{i*.01},{i+2}\n' for i in range(240)))
   (root/'adapter.py').write_text('from app import worker\nclass Predictor:\n def predict_one(self,x):\n  worker.time.fixture_work()\n  return float(x[0]+x[1])\ndef create(context): return Predictor()\n')
   results={}
   for speed in ('0.5','1','max70','max','stopped'):
    out=root/speed;out.mkdir();request={'model':{'adapter':'python','plugin_path':'adapter.py','features':['a','b'],'output_name':'prediction','output_factor':1},'weight_path':'weight','data_path':'rows.csv','mapping':{},'time_column':'time','target_column':'truth','target_factor':1,'warmup':0}
    (out/'request.json').write_text(json.dumps(request));(out/'control.json').write_text(json.dumps({'speed':'max70' if speed=='stopped' else speed}))
    clock=Clock()
    if speed=='stopped':clock.hook=lambda:(out/'control.json').write_text(json.dumps({'speed':'max70','stop':True}))
    timing=SimpleNamespace(perf_counter=clock.counter,sleep=clock.sleep,time=time.time,monotonic=time.monotonic,fixture_work=clock.work)
    with patch('app.storage.ROOT',root),patch('app.worker.time',timing):run(out/'request.json')
    summary=json.loads((out/'summary.json').read_text(encoding='utf-8'));points=[json.loads(v) for v in (out/'events.jsonl').read_text().splitlines()]
    results[speed]={'summary':summary,'points':points,'wait':clock.waited}
   for speed in ('0.5','1','max70','max'):
    result=results[speed];self.assertEqual(result['summary']['processed'],240);self.assertEqual([p['prediction'] for p in result['points']],list(range(2,242)));self.assertEqual([p['time'] for p in result['points']],[p['time'] for p in results['max']['points']]);self.assertAlmostEqual(result['summary']['inference_mean_ms'],10,places=7)
   ratio=results['max']['summary']['replay_wall_seconds']/results['max70']['summary']['replay_wall_seconds'];self.assertTrue(.68<ratio<.73,ratio)
   self.assertAlmostEqual(results['0.5']['wait'],results['1']['wait']*2,places=7)
   self.assertEqual(results['stopped']['summary']['status'],'stopped');self.assertLess(results['stopped']['summary']['processed'],240)
   print('Python worker deterministic max70 / maximum:',round(ratio,4))

if __name__=='__main__':unittest.main()
