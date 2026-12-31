"""Register/frame and old-parser interoperability; no physical sensor evidence."""
import importlib.util,json,subprocess,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('battery_example',ROOT/'examples/battery_uart/main.py');M=importlib.util.module_from_spec(spec);spec.loader.exec_module(M)
class Bus:
 def __init__(self):self.reg={2:1000<<3,1:1000,4:1000}
 def writeto_mem(self,address,key,value):assert address==0x40;self.reg[key]=int.from_bytes(value,'big')
 def readfrom_mem(self,address,key,n):assert address==0x40 and n==2;return self.reg[key].to_bytes(2,'big')
class BatteryUART(unittest.TestCase):
 def test_voltage_at_pack_and_signed_current(self):
  b=Bus();s=M.INA219(b);self.assertEqual(b.reg[0],0x399F);self.assertEqual(b.reg[5],4096);v,i=s.read();self.assertAlmostEqual(v,4.01);self.assertAlmostEqual(i,.1)
  b.reg.update({1:65536-1000,4:65536-1000});v,i=s.read();self.assertAlmostEqual(v,3.99);self.assertAlmostEqual(i,-.1)
 def test_reset_overflow_and_invalid_values_do_not_become_samples(self):
  b=Bus();s=M.INA219(b);b.reg[5]=0;self.assertRaises(ValueError,s.read);b.reg[5]=4096;b.reg[2]|=1;self.assertRaises(ValueError,s.read)
  for values in [(5,.1,20),(4.1,.6,20),(4.1,.1,float('nan')),(4.1,.1,126)]:self.assertRaises(ValueError,M.encode_frame,0,1,*values,'session')
  self.assertRaises(ValueError,M.encode_frame,-1,0,4,.1,20,'session');self.assertRaises(ValueError,M.encode_frame,0,-1,4,.1,20,'session')
 def test_frames_fit_real_hub_and_original_browser_contract(self):
  frames=[M.encode_frame(n,n+0.75,4.1,-.1,25,'abcdef0123456789') for n in range(3)]
  self.assertTrue(all(len(v)<=511 and v.endswith(b'\n') for v in frames));profile=json.loads((ROOT/'examples/battery_uart/instrument.flux.json').read_text(encoding='utf-8'))
  script="const fs=require('fs'),assert=require('assert/strict'),{Frames}=require('./runtime/site/workflow-core.js');let v=JSON.parse(fs.readFileSync(0,'utf8'));let p=new Frames(v.names);let frames=p.push(v.raw.slice(0,17)).concat(p.push(v.raw.slice(17)));assert.equal(frames.length,3);assert.equal(frames[2].seq,'2');assert.equal(frames[0].values.Current_A,-.1);assert.equal(frames[0].sample_time,.75);assert.throws(()=>p.push(v.gap),/缺口/);console.log('PASS original parser fragmented JSONL and gap detection');"
  packet={'names':[f['name'] for f in profile['fields']],'raw':b''.join(frames).decode(),'gap':M.encode_frame(4,4.75,4.1,-.1,25,'abcdef0123456789').decode()}
  result=subprocess.run(['node','-e',script],cwd=ROOT,input=json.dumps(packet),capture_output=True,text=True,encoding='utf-8',timeout=15);self.assertEqual(result.returncode,0,result.stderr)
if __name__=='__main__':unittest.main()
