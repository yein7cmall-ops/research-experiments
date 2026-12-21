"""Build only. Reuses the guarded CX3 checks and build; never starts the old experiment."""
import sys,os,time,shutil,json,hashlib,subprocess
from pathlib import Path
import protocol as P
from protocol import need
R=P.R
FPGA=R.parents[1]/'spark_agent/development/contingency/fpga'
FILES=['protocol.py','experiment.json','sim.sh','test.sv','uart_tb.sv','prepare.py']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def qtools():
 need(__debug__,'do not disable checks')
 need(sha(FPGA/'quick.py')=='0ba58d5733e93f57e9dc1b358f0f739164fefac6241ec985f3c158dd5469884e','unexpected quick.py')
 sys.path.insert(0,str(FPGA))
 import quick as Q
 os.chdir(R)
 for name,val in Q.fixed.items():need(sha(FPGA/name)==val,'protection input drift: '+name)
 for name in ('twin_b.v','twin_b.fdc','build.tcl'):need(sha(R/name)==Q.fixed[name],'unreviewed board shell or constraint')
 need(sha(R/'hh_latency.v')=='fba1ce9efd817648c2ed4f87c57e7a6310e280445adf571445873d0d47610a87','table drift')
 return Q

def prepare(tag,rtl_only):
 need(tag.isalnum(),'invalid run name');q=qtools();import build
 d=R/'runs'/tag;d.mkdir();t=time.monotonic()
 q.R=R;q.D=d;q.report=dict(seconds={},rtl={f:sha(R/f) for f in build.files})
 for f in build.files+FILES:shutil.copyfile(R/f,d/f)
 q.report['inputs']={f:sha(d/f) for f in FILES};P.write_vectors(d/'commands.in')
 with q.measure('rtl'):
  with (d/'sim.log').open('xb') as f:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=d,stdout=f,stderr=f,timeout=90,check=True)
  text=(d/'sim.log').read_text();need('PASS: 1M' in text and 'B001 PASS pages=62' in text,'incomplete sim')
  raw=P.unpack_hex(d/'sim.hex');s=P.score(raw);q.write(d/'sim.json',s);q.report['simSHA']=hashlib.sha256(raw).hexdigest()
  print('RTL',[(k,v['gates'],v['firstActionDiff']) for k,v in s.items()],flush=True)
 if not rtl_only:q.compile_image(True)
 q.checksrc();q.report.update(wall=round(time.monotonic()-t,3),scope='Simulation only' if rtl_only else 'RTL + PDS only; not physical')
 q.write(d/'build_receipt.json',q.report);print(d,q.report,flush=True)
if __name__=='__main__':
 need(len(sys.argv)==3 and sys.argv[1] in ['sim','build'],'prepare.py sim|build RUN_ID');prepare(sys.argv[2],sys.argv[1]=='sim')
