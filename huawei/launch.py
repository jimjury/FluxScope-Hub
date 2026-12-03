"""Launch the gateway with the optional CPU environment only when configured."""
import os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if (Path('/var/lib/fluxscope-huawei')/'compute-token.txt').is_file():
    python=ROOT.parents[1]/'compute-venv/bin/python'
    if not python.is_file():raise SystemExit('Cloud CPU environment missing; disable or repair through manager')
    os.execv(str(python),[str(python),'-B',str(ROOT/'huawei/gateway.py'),*sys.argv[1:]])
from gateway import serve
import argparse
p=argparse.ArgumentParser();p.add_argument('--state',type=Path,required=True);a=p.parse_args()
serve(a.state)
