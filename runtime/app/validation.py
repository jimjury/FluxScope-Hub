"""Native-runtime tests run one method per fresh interpreter, never in the controller."""
import ast
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]


def test_cases(directory):
    cases=[]
    for path in sorted(Path(directory).glob('test_*.py')):
        tree=ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path))
        for cls in tree.body:
            if isinstance(cls,ast.ClassDef):
                for method in cls.body:
                    if isinstance(method,(ast.FunctionDef,ast.AsyncFunctionDef)) and method.name.startswith('test_'):
                        cases.append(path.stem+'.'+cls.name+'.'+method.name)
    return cases


def isolated_env():
    env=os.environ.copy()
    env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
    env.update(PYTHONIOENCODING='utf-8',PYTHONUTF8='1',PYTHONDONTWRITEBYTECODE='1',
               OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
    return env


def stop_owned_process(process):
    if process.poll() is not None:return
    if os.name=='nt':
        subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
    else:process.terminate()
    try:process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill();process.wait(timeout=5)


def own_dump(pid,after=None):
    path=Path.home()/'AppData/Local/CrashDumps'/('python.exe.'+str(pid)+'.dmp')
    return str(path) if path.is_file() and (after is None or path.stat().st_mtime>=after) else None


def execute_case(interpreter,case,output,timeout=60,root=ROOT):
    # -I excludes inherited PYTHONPATH, user-site and the script directory.
    # Add only this workspace's sources explicitly, never an ad_hoc dependency tree.
    bootstrap="import sys,unittest; from pathlib import Path; r=Path(sys.argv[1]); sys.path[:0]=[str(r/'tests'),str(r)]; unittest.main(module=None,argv=['unittest',sys.argv[2],'-v'])"
    log=output/(case+'.log')
    command=[str(interpreter),'-I','-u','-B','-c',bootstrap,str(root),case]
    started=time.perf_counter()
    wall_started=time.time()
    with log.open('w',encoding='utf-8') as stream:
        process=subprocess.Popen(command,cwd=str(root),env=isolated_env(),stdout=stream,stderr=subprocess.STDOUT,
                                 **({'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}))
        timed_out=False
        try:code=process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out=True;stop_owned_process(process);code=process.returncode
    text=log.read_text(encoding='utf-8',errors='replace')
    unsigned=(code & 0xffffffff) if code is not None else None
    native=unsigned is not None and (unsigned & 0xf0000000)==0xc0000000
    dump=own_dump(process.pid,wall_started)
    skipped=code==0 and ('skipped ' in text or 'OK (skipped=' in text)
    status='TIMEOUT' if timed_out else 'NATIVE_CRASH' if native or dump else 'FAIL' if code else 'SKIPPED' if skipped else 'PASS'
    return {'test':case,'pid':process.pid,'status':status,'exit_code':code,
            'exit_code_hex':hex(unsigned) if unsigned is not None else None,
            'seconds':round(time.perf_counter()-started,3),'log':log.name,'dump':dump}


def validate(python=None,timeout=60):
    if timeout<=0:raise ValueError('Test timeout must be positive')
    interpreter=Path(python or sys.executable).expanduser().resolve()
    if not interpreter.is_file():raise ValueError('Python interpreter does not exist')
    cases=test_cases(ROOT/'tests')
    if not cases:raise ValueError('No statically discoverable unittest methods found')
    output=ROOT/'reports'/('SAFE_VALIDATION_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    output.mkdir(parents=True)
    report={'status':'RUNNING','python':str(interpreter),'method':'one unittest method per -I subprocess; no temporary dependency injection',
            'planned_tests':len(cases),'tests':[],'automatic_retries':0,'output':str(output.relative_to(ROOT))}
    report_path=output/'summary.json'
    for case in cases:
        result=execute_case(interpreter,case,output,timeout)
        report['tests'].append(result)
        print(result['status']+' '+case,flush=True)
        if result['status'] in ['TIMEOUT','NATIVE_CRASH','FAIL']:
            report['status']='STOPPED_ON_FAILURE';break
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if report['status']=='RUNNING':
        report['status']='PASS_WITH_SKIPS' if any(t['status']=='SKIPPED' for t in report['tests']) else 'PASS'
    report['passed']=sum(t['status']=='PASS' for t in report['tests'])
    report['skipped']=sum(t['status']=='SKIPPED' for t in report['tests'])
    report['not_run']=len(cases)-len(report['tests'])
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (ROOT/'reports/SAFE_VALIDATION_LATEST.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report
