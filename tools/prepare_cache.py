"""Exact cache preparation in isolated, single-thread, bounded workers."""
import argparse,hashlib,json,os,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def worker(request):
    import pyarrow
    pyarrow.set_cpu_count(1);pyarrow.set_io_thread_count(1)
    from share_vm import parquet_variant,file_digest
    req=json.loads(Path(request).read_text(encoding="utf-8"));runtime=Path(req["runtime"])
    source=(runtime/req["row"]["path"]).resolve()
    if file_digest(source)!=req["original"]["sha256"]:raise ValueError("Source changed")
    detail={};result=parquet_variant(runtime,req["row"],req["original"],detail,prepare=True)
    if result is None:raise ValueError(detail.get("reason","CACHE_FAILED"))
    if file_digest(source)!=req["original"]["sha256"]:raise ValueError("Source changed during preparation")
def prepare(runtime,timeout=60):
    from share_vm import parquet_variant,file_digest,index
    runtime=Path(runtime).resolve();lib=(runtime/"library").resolve()
    catalog=json.loads((runtime/"config/catalog.json").read_text(encoding="utf-8-sig"))
    cache=lib/"hub_parquet";cache.mkdir(parents=True,exist_ok=True)
    env=dict(os.environ);env.update(OMP_NUM_THREADS="1",MKL_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",NUMEXPR_NUM_THREADS="1",PYTHONIOENCODING="utf-8")
    rows=catalog.get("datasets",[])
    for i,row in enumerate(rows):
        if row.get("hub_origin")=="cloud" or row.get("hub_sources"):continue
        source=(runtime/row["path"]).resolve()
        if lib not in source.parents or not source.is_file():raise ValueError("Invalid registered dataset")
        if source.stat().st_size>512*1024**2:raise ValueError("Dataset too large")
        original={"sha256":file_digest(source),"size":source.stat().st_size,"name":source.name}
        if source.suffix.lower()==".csv" and parquet_variant(runtime,row,original) is None:
            with tempfile.TemporaryDirectory(prefix="prepare-",dir=cache) as tmp:
                request=Path(tmp)/"request.json";request.write_text(json.dumps({"runtime":str(runtime),"row":row,"original":original}),encoding="utf-8")
                process=subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",str(request)],env=env)
                try:
                    code=process.wait(timeout=timeout)
                    if code:raise subprocess.CalledProcessError(code,process.args)
                except subprocess.TimeoutExpired:
                    import psutil
                    try:
                        for child in reversed(psutil.Process(process.pid).children(recursive=True)):
                            try:child.kill()
                            except psutil.NoSuchProcess:pass
                    except psutil.NoSuchProcess:pass
                    process.kill();process.wait(timeout=5)
                    raise RuntimeError("Cache worker timed out; stopped child processes")
        print("CACHE_PROGRESS",i+1,"/",len(rows),flush=True)
    index(runtime)
    report=json.loads((cache/"report.json").read_text(encoding="utf-8"))
    print("CACHE_COMPLETE",report["total"],"preferred_parquet",report["preferred_parquet"],flush=True)
    return report
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--runtime",type=Path,default=ROOT/"runtime");ap.add_argument("--worker");a=ap.parse_args()
    if a.worker:worker(a.worker)
    else:prepare(a.runtime)
