"""Compile BLAB3 in isolation. Does not program the board."""
from pathlib import Path
import subprocess,shutil,hashlib,json,sys,tempfile,re
D=Path(__file__).resolve().parent
R=D.parents[1]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def save(path,b):
    if not path.exists():
        with path.open('xb') as h:h.write(b)
    assert path.read_bytes()==b

def source():
    base=R/'counterproof';old=json.loads((base/'candidate.json').read_bytes())
    assert all(sha(R/k)==v for k,v in old['inputs'].items())
    top=(base/'lab.v').read_text('ascii');i=top.index(' reg start,pending;');j=top.index(' trace_uart #',i)
    top=(top[:i]+''' reg start,pending;wire busy,done;wire [127:0] result;
 join_rules u(.clk(clk),.rst(rst),.start(start),.op(op),.packet(packet),.done(done),.result(result));
'''+top[j:]).replace('3242414c42','3342414c42').replace('BLAB2','BLAB3')
    save(D/'lab.v',top.encode('ascii'));save(D/'build.tcl',(base/'build.tcl').read_text('ascii').replace('counter.v lab.v','counter.v join.v lab.v').encode('ascii'))
    tb=(R/'checks/tb.sv').read_text('ascii').replace('dut.core.count','dut.u.core.count');save(D/'tb.sv',tb.encode('ascii'))

def build():
    src=[D/n for n in ['build.tcl','lab.v','join.v']]+[R/'counterproof/counter.v']+[R/'rtl'/k for k in ('lab.fdc','trace_uart.v','hh_latency.v','relation.v')]
    out=Path(tempfile.mkdtemp(prefix='blab3_',dir='C:/temp/spark_200h_2319'));print(out,flush=True)
    for f in src:shutil.copyfile(f,out/f.name)
    with (out/'build.log').open('xb') as log:
        rc=subprocess.run(['C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe','-file','build.tcl','-project_name','blab3'],cwd=out,stdin=subprocess.DEVNULL,stdout=log,stderr=log).returncode
    lines=(out/'build.log').read_bytes().decode('gb18030','replace').splitlines();err=[s for s in lines if s.startswith('E:')];print(rc,err[:6]);assert not rc and not err and 'B_LAB_DONE' in lines
    rt=out/'report_timing/lab.rtr';io=out/'place_route/lab.prr';bit=out/'generate_bitstream/lab.sbit';txt=rt.read_text(errors='replace');assert 'All Constraints Met' in txt
    pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',io.read_text(errors='replace'),re.M)
    assert sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]);assert bit.stat().st_size and all(sha(f)==sha(out/f.name) for f in src)
    meta={'inputs':{f.relative_to(R).as_posix():sha(f) for f in src},'bit':sha(bit),'ports':pins,'warnings':[s for s in lines if s.startswith('W: Timing')][:3],'compiled_only':True}
    for f in (rt,io,bit):save(D/f.name,f.read_bytes())
    save(D/'candidate.json',json.dumps(meta,indent=2).encode());print([s.strip() for s in txt.splitlines() if s.strip().startswith('sys_clk')][:8]);print(meta['bit'])
if __name__=='__main__':
    source()
    if sys.argv[1:]==['compile']:build()
