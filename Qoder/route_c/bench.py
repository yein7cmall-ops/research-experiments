"""Reproduce the two fixed engineering tests. Simulation only, no hardware access."""
import sys, pathlib, os, time, tempfile, hashlib, json, subprocess, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SRC=ROOT/'src'
sys.path[:0]=[str(ROOT.parent/'guard'),str(ROOT.parent/'scratch')]
import rtl_review as checker

def sha(data):return hashlib.sha256(data).hexdigest()

def launch():
    if not __debug__:raise RuntimeError('checks required')
    files={name:(SRC/name).read_bytes() for name in (*checker.OLD,*checker.DRAFTS)}
    for n,v in files.items():
        if n in checker.OLD:assert sha(v)==checker.OLD[n],n
        else:checker.screen(v)
    pkg=Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb').read_bytes();assert sha(pkg)==checker.PACKAGE
    out=ROOT/'results'/('run-'+str(time.time_ns()));out.mkdir()
    print(out,flush=True)
    rec=dict(backend='Icarus RTL simulation',physical_frames=0,source={k:sha(v) for k,v in files.items()},checker=sha(Path(checker.__file__).read_bytes()),bench=sha(Path(__file__).read_bytes()),package=sha(pkg),tests={})
    logs={};begin=time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix='route-c-',dir='/tmp') as tmp:
            work=Path(tmp);(work/'tool.deb').write_bytes(pkg)
            subprocess.run(['dpkg-deb','-x','tool.deb','tool'],cwd=work,check=True,timeout=10)
            lib=work/'tool/usr/lib/x86_64-linux-gnu/ivl';bin=work/'tool/usr/bin'
            for n,v in files.items():(work/n).write_bytes(v)
            for top in checker.TOPS:
                sources=[*checker.OLD,'route_c_bridge.sv']+(['route_c_loop.sv'] if top==checker.TOPS[1] else [])+[top+'.sv']
                entry=rec['tests'][top]={};start=time.monotonic()
                cmd=[bin/'iverilog','-g2012','-B',lib,'-s',top,'-o',top+'.vvp',*sources]
                for label,command in [('compile',cmd),('simulate',[bin/'vvp','-M',lib,top+'.vvp'])]:
                    p=subprocess.run(command,cwd=work,stdin=subprocess.DEVNULL,capture_output=True,timeout=100)
                    entry[label]=p.returncode
                    (out/(top+'.'+label+'.err')).write_bytes(p.stderr)
                    (out/(top+'.'+label+'.out')).write_bytes(p.stdout)
                    if p.stderr:print(p.stderr.decode('utf8','replace')[:1300],flush=True)
                    if p.returncode or p.stderr:break
                    if label=='simulate':logs[top]=p.stdout.decode('ascii')
                entry['seconds']=round(time.monotonic()-start,3)
                print(top,entry,flush=True)
                for line in p.stdout.decode('utf8','replace').splitlines():
                    if not line.startswith('matrix '):print(line[:260],flush=True)
        if len(logs)!=2:raise RuntimeError('both benches require clean build and execution')
        raw=json.dumps(logs,ensure_ascii=True).encode();(out/'reply.json').write_bytes(raw)
        rec.update(checker.scorecard(raw));print(rec['decision_audit'],flush=True)
        assert all((SRC/n).read_bytes()==v for n,v in files.items())
        rec['state']='OFFLINE_CHECKED_ONLY'
    except Exception as exc:
        rec.update(state='FAIL',error=str(exc));raise
    finally:
        rec['seconds']=round(time.monotonic()-begin,3)
        (out/'summary.json').write_text(json.dumps(rec,ensure_ascii=False,indent=2),encoding='utf8')
if __name__=='__main__':launch()
