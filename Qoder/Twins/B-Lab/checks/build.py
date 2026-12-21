"""PDS offline compilation only. No board or configuration tool is called."""
from pathlib import Path
import subprocess,shutil,tempfile,hashlib,re,json
src=Path(__file__).resolve().parents[1]/'rtl'
d=Path(tempfile.mkdtemp(prefix='lab_',dir='C:/temp/spark_200h_2319'))
print(d,flush=True)
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
files=['build.tcl','lab.v','hh_latency.v','trace_uart.v','relation.v','lab.fdc']
for f in files:shutil.copyfile(src/f,d/f)
with (d/'build.log').open('xb') as out:
    rc=subprocess.run(['C:/pango/PDS_2022.2-SP6.4/bin/pds_shell.exe','-file','build.tcl','-project_name','blab'],cwd=d,stdout=out,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL).returncode
lines=(d/'build.log').read_bytes().decode('gb18030','replace').splitlines()
errors=[l for l in lines if l.startswith('E:')]; print('rc',rc,errors[:5]);assert rc==0 and 'B_LAB_DONE' in lines and not errors
report=d/'report_timing/lab.rtr';t=report.read_text(errors='replace');assert 'All Constraints Met' in t
print(t.split('Performance Summary:')[1][:580]);print([l for l in lines if l.startswith('W: Timing')][:4]);pins=d/'place_route/lab.prr';io=pins.read_text(errors='replace');
ports=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',io,re.M)
assert sorted(ports)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_tx','output','D17'),('uart_rx','input','E14')]),ports
bit=d/'generate_bitstream/lab.sbit';assert bit.stat().st_size and all(sha(src/f)==sha(d/f) for f in files)
r={'inputs':{n:sha(d/n) for n in files},'bit':sha(bit),'ports':ports,'compiled_only':True}
for item in [bit,report,pins]:
    dest=src/item.name
    if dest.exists():raise FileExistsError(dest)
    shutil.copyfile(item,dest)
with (src/'candidate.json').open('x') as out:json.dump(r,out,indent=2)
print('candidate only:',r['bit'])
