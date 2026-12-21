"""Construct BLAB2 from pinned BLAB1 plus a scan engine. No device commands."""
from pathlib import Path
import hashlib,sys,subprocess,shutil,json,tempfile,re
D=Path(__file__).resolve().parent;R=D.parent/'rtl'
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def put(p,b):
    if p.exists():assert p.read_bytes()==b,p
    else:
        with p.open('xb') as f:f.write(b)

def source():
    for k,h in json.loads((R/'candidate.json').read_bytes())['inputs'].items():assert sha(R/k)==h
    old=(R/'lab.v').read_text();s=old.replace('BLAB1','BLAB2').replace("40'h3142414c42","40'h3242414c42")
    s=s.replace('wire busy,done;wire [127:0] result;', '''wire busy,done,rdone,cdone;
 wire [127:0] result,normal,scan;
 wire search=op==5;
 assign result=search?scan:normal;
 assign done=search?cdone:rdone;
 counter structural(.clk(clk),.rst(rst),.start(start),.cmd(op),.packet(packet),.done(cdone),.result(scan));''')
    s=s.replace('.start(start),.cmd(op),.packet(packet),.done(done),.result(result)', '.start(start&&!search),.cmd(op),.packet(packet),.done(rdone),.result(normal)')
    assert 'counter structural' in s and '.start(start&&!search)' in s and '3242414c42' in s
    put(D/'lab.v',s.encode('ascii'));put(D/'build.tcl',(R/'build.tcl').read_text().replace('relation.v lab.v','relation.v counter.v lab.v').encode('ascii'))

def compile_design():
    d=Path(tempfile.mkdtemp(prefix='blab2_',dir='C:/temp/spark_200h_2319'));print(d,flush=True)
    files=[D/'lab.v',D/'counter.v',D/'build.tcl']+[R/f for f in ['lab.fdc','hh_latency.v','trace_uart.v','relation.v']]
    for f in files:shutil.copyfile(f,d/f.name)
    with (d/'build.log').open('xb') as log:
        p=subprocess.run(['C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe','-file','build.tcl','-project_name','blab2'],cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
    lines=(d/'build.log').read_bytes().decode('gb18030','replace').splitlines();errors=[l for l in lines if l.startswith('E:')];print(p.returncode,errors[:5]);assert not errors and 'B_LAB_DONE' in lines and p.returncode==0
    t=d/'report_timing/lab.rtr';pr=d/'place_route/lab.prr';bit=d/'generate_bitstream/lab.sbit'
    report=t.read_text(errors='replace');assert 'All Constraints Met' in report
    print([x.strip() for x in report.splitlines() if x.strip().startswith('sys_clk')][:9]);print([l for l in lines if l.startswith('W: Timing')][:3]);
    actual=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',pr.read_text(errors='replace'),re.M)
    assert sorted(actual)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_tx','output','D17'),('uart_rx','input','E14')]);assert bit.stat().st_size>0
    assert all(sha(d/f.name)==sha(f) for f in files)
    meta={'inputs':{str(f.relative_to(D.parent).as_posix()):sha(f) for f in files},'ports':actual,'bit':sha(bit),'compiled_only':True}
    for f in (t,pr,bit):put(D/f.name,f.read_bytes())
    put(D/'candidate.json',json.dumps(meta,indent=2).encode());print(meta['bit'])
if __name__=='__main__':
    source()
    if sys.argv[1:]==['compile']:compile_design()
