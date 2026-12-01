"""Export a compatible single-layer GRU checkpoint for the static browser edition."""
import argparse
import base64
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    from app.adapters import torch_load,state_dict
    from app.contract import input_columns, output_specs
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkpoint')
    parser.add_argument('output')
    parser.add_argument('--features',help='comma-separated input features in model order; default is the legacy V/I/T example')
    parser.add_argument('--schema',help='JSON file defining ordered features and outputs')
    parser.add_argument('--name',help='legacy single-output display name')
    parser.add_argument('--scaler')
    parser.add_argument('--factor',type=float,default=100)
    parser.add_argument('--unit',default='%')
    parser.add_argument('--warmup',type=int,default=31)
    args=parser.parse_args()
    weights=state_dict(torch_load(Path(args.checkpoint)))
    required=['proj.0.weight','proj.0.bias','rnn.weight_ih_l0','rnn.weight_hh_l0','rnn.bias_ih_l0','rnn.bias_hh_l0',
              'norm.0.weight','norm.0.bias','head.0.weight','head.0.bias','head.3.weight','head.3.bias']
    if set(weights)!=set(required):raise ValueError('Only the compatible GRU backbone is supported')
    schema=json.loads(Path(args.schema).read_text(encoding='utf-8-sig')) if args.schema else {}
    if args.features and 'features' in schema:
        parser.error('provide features in the schema or --features, not both')
    features=schema.get('features') or [x.strip() for x in (args.features or 'Voltage_V,Current_A,T').split(',')]
    config=dict(features=features,output_factor=args.factor,output_unit=args.unit,output_name=args.name)
    if 'outputs' in schema:
        config['outputs']=schema['outputs']
    input_columns(config,{})
    specs=output_specs(config)
    if len(specs)!=weights['head.3.weight'].shape[0] or len(specs)!=weights['head.3.bias'].shape[0]:
        raise ValueError('Output count in the schema differs from the checkpoint; provide ordered outputs via --schema')
    if len(features)!=weights['proj.0.weight'].shape[1]:raise ValueError('Feature count differs from checkpoint')
    tensors={}
    for k,v in weights.items():
        a=v.detach().cpu().numpy().astype('<f4')
        tensors[k]=dict(shape=list(a.shape),data=base64.b64encode(a.tobytes()).decode())
    result=dict(format='fluxscope.gru.fp32.v1',architecture='GRU',features=features,tensors=tensors,
                output_factor=args.factor,output_unit=args.unit,warmup=args.warmup,
                scaler=json.loads(Path(args.scaler).read_text(encoding='utf-8-sig')) if args.scaler else None)
    if 'outputs' in config:
        result['outputs']=specs
    if args.name:
        result['output_name']=args.name
    Path(args.output).write_text(json.dumps(result,separators=(',',':'),allow_nan=False),encoding='utf-8')
    print(args.output)

if __name__=='__main__':main()
