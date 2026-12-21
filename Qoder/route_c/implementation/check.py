"""Recheck staged RTL with the page adapter, without opening a device."""
from pathlib import Path
import sys,time,json,hashlib,tempfile,subprocess,shutil
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build import HERE,ROOT,stage,sha,BASE

def check():
    if not __debug__:raise RuntimeError('checks required')
    out=ROOT/'results'/('pages-'+str(time.time_ns()));out.mkdir();print(out)
    meta={'type':'RTL adapter page interface, not serial hardware','physical_frames':0}
    try:
        with tempfile.TemporaryDirectory(prefix='rc-pages-',dir='/tmp') as tmp:
            d=Path(tmp);meta['inputs']=stage(d)
            tool=Path('/mnt/c/temp/spark_200h_2319/iverilog12.deb').read_bytes()
            assert hashlib.sha256(tool).hexdigest()==json.loads(BASE.read_bytes())['package']
            (d/'tool.deb').write_bytes(tool);subprocess.run(['dpkg-deb','-x','tool.deb','tool'],cwd=d,check=True)
            lib=d/'tool/usr/lib/x86_64-linux-gnu/ivl';bin=d/'tool/usr/bin'
            shutil.copyfile(HERE/'adapter_tb.sv',d/'adapter_tb.sv');meta['tb']=sha(d/'adapter_tb.sv')
            sources=sorted(p.name for p in d.glob('*.v'))
            shutil.copyfile(HERE/'serial_tb.sv',d/'serial_tb.sv');meta['serial_tb']=sha(d/'serial_tb.sv')
            for top,files in [('adapter_tb',[*sources,'adapter_tb.sv']),('twin_b',sources),('serial_tb',[*sources,'serial_tb.sv'])]:
                cmd=[bin/'iverilog','-g2012','-B',lib,'-s',top,'-o','check.vvp',*files]
                c=subprocess.run(cmd,cwd=d,stdin=subprocess.DEVNULL,capture_output=True,timeout=15)
                (out/(top+'-build.log')).write_bytes(c.stdout+c.stderr);print(c.stderr.decode(errors='replace')[:1300]);assert not c.returncode and not c.stderr
                if top=='adapter_tb':
                    r=subprocess.run([bin/'vvp','-M',lib,'check.vvp'],cwd=d,stdin=subprocess.DEVNULL,capture_output=True,timeout=45)
                    (out/'page.log').write_bytes(r.stdout+r.stderr);print((r.stdout+r.stderr).decode(errors='replace')[:1500]);assert r.returncode==0 and not r.stderr and b'PASS: CX3 page adapter' in r.stdout
                if top=='serial_tb':
                    r=subprocess.run([bin/'vvp','-M',lib,'check.vvp'],cwd=d,stdin=subprocess.DEVNULL,capture_output=True,timeout=150)
                    (out/'serial.log').write_bytes(r.stdout+r.stderr);print((r.stdout+r.stderr).decode(errors='replace')[:1500]);assert r.returncode==0 and not r.stderr and b'PASS: digital UART' in r.stdout
            meta['state']='PAGE_AND_UART_RTL_ONLY'
    except BaseException as exc:meta.update(state='FAILED',error=repr(exc));raise
    finally:(out/'summary.json').write_text(json.dumps(meta,indent=2),encoding='utf8')
if __name__=='__main__':check()
