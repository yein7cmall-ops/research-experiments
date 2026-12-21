"""Standalone volatile B-Growth project. No device operations."""
import subprocess as sp,tempfile,shutil,hashlib,sys,re,json
from pathlib import Path
R=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
files=['build.tcl','twin_b.v','growth.v','trace_uart.v','counter.v','hh_latency.v','twin_b.fdc']

def build():
    p=Path(tempfile.mkdtemp(prefix='growth_',dir='C:/temp/spark_200h_2319'));print(p,flush=True)
    for n in files:shutil.copyfile(R/n,p/n)
    with (p/'build.log').open('xb') as f:rc=sp.run(['C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe','-file','build.tcl','-project_name','growth'],cwd=p,stdin=sp.DEVNULL,stdout=f,stderr=f).returncode
    lines=(p/'build.log').read_bytes().decode('gb18030','replace').splitlines();err=[x for x in lines if x.startswith('E:')];print('errors',rc,err[:10]);assert not err and rc==0 and 'BGRW_DONE' in lines
    timing=p/'report_timing/twin_b.rtr';io=p/'place_route/twin_b.prr';bit=p/'generate_bitstream/twin_b.sbit'
    t=timing.read_text(errors='replace');print([x.strip() for x in t.splitlines() if x.strip().startswith('sys_clk')][:8]);assert 'All Constraints Met' in t and 'PG2L200H' in t and 'FBB484' in t and '50.0000 MHz' in t
    pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',io.read_text(errors='replace'),re.M)
    assert sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_tx','output','D17'),('uart_rx','input','E14')]);assert bit.stat().st_size==9188552
    svf=p/'growth.svf';cmd=f'cfg_add_device -file {bit.as_posix()}\ncfg_one_step_create_svf -device_index 0 -svf_property 40627 -svf_file_name {svf.as_posix()} -sbit {bit.as_posix()} -not_create_pef TRUE\nexit\n';o=sp.run(['C:/pango/PDS_2022.2-SP6.4/bin/cdt_cfg_shell.exe'],input=cmd.encode(),cwd=p,timeout=40,capture_output=True);assert o.returncode==0 and b'E: ' not in o.stdout+o.stderr and svf.stat().st_size>0
    assert all(sha(R/n)==sha(p/n) for n in files)
    m={'target':'PG2L200H-6FBB484','ports':pins,'sources':{n:sha(p/n) for n in files},'bit':sha(bit),'svf':sha(svf),'warnings':[l for l in lines if l.startswith('W: Timing')][:4]}
    dest=R/('release_'+m['bit'][:10]);dest.mkdir()
    for item in (timing,io,bit,svf):shutil.copyfile(item,dest/item.name)
    (dest/'manifest.json').write_text(json.dumps(m,indent=2),'utf8');print('COMPILED ONLY',dest,m['bit'],m['svf'],m['warnings'])
if __name__=='__main__':build()
