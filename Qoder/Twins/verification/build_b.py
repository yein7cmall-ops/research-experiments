from pathlib import Path
import tempfile,shutil,subprocess as sp,hashlib,re
src=Path(__file__).resolve().parents[1]/'Agent-B'/'board'
d=Path(tempfile.mkdtemp(prefix='twinb_',dir='C:/temp/spark_200h_2319'));print(d,flush=True)
for n in ('build.tcl','twin_b.v','hh_latency.v','trace_uart.v','twin_b.fdc'):shutil.copyfile(src/n,d/n)
with (d/'build.log').open('xb') as out:p=sp.run(['C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe','-file','build.tcl','-project_name','twinb'],cwd=d,stdout=out,stderr=sp.STDOUT,stdin=sp.DEVNULL)
lines=(d/'build.log').read_bytes().decode('gb18030','replace').splitlines();print(p.returncode,[l for l in lines if l.startswith('E:')][:9]);assert p.returncode==0 and 'TWIN_B_COMPLETE' in lines and not any(l.startswith('E:') for l in lines)
f=d/'generate_bitstream/twin_b.sbit';print(f,f.stat().st_size,hashlib.sha256(f.read_bytes()).hexdigest());report=(d/'report_timing/twin_b.rtr').read_text(errors='ignore');print(report.split('Performance Summary:')[1][:600]);assert 'All Constraints Met' in report
pins=(d/'place_route/twin_b.prr').read_text(errors='ignore');
for name,pin in [('clk','R4'),('reset_n','U7'),('uart_tx','D17'),('uart_rx','E14')]:assert re.search(r'\|\s*'+name+r'\s*\|\s*\w+\s*\|\s*'+pin+r'\s*\|',pins)
for item in [f,d/'report_timing/twin_b.rtr',d/'place_route/twin_b.prr']:
 assert not (src/item.name).exists();shutil.copyfile(item,src/item.name)
print([l for l in lines if l.startswith('W: Timing')][:6])
