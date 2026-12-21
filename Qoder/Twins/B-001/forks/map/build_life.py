"""Offline only: check B-001 replication before emitting a guarded PDS release."""
import shutil,sys,subprocess,time,json,hashlib,os
from pathlib import Path
import schedule as S
from schedule import ROOT,B,need
from prepare import qtools,sha
D=ROOT/'runs/short'
def files():
 return {p.name:p for p in [ROOT/'learn.v',ROOT/'test.sv',ROOT/'plan.json',ROOT/'schedule.py',*[B/f for f in ['twin_b.v','twin_b.fdc','build.tcl','prob.v','hh_latency.v','uart_tb.sv','sim.sh']]]}
def check():
 for f,origin in files().items():need(sha(D/f)==sha(origin),'source changed '+f)
 return {f:sha(D/f) for f in files()}
if __name__=='__main__':
 t=time.monotonic();q=qtools();import build
 D.mkdir()
 for name,origin in files().items():shutil.copyfile(origin,D/name)
 S.vectors(D)
 q.R=D;q.D=D;q.report={'seconds':{},'rtl':{f:sha(D/f) for f in build.files},'sources':check(),'type':'B-001.life3 / RTL preflight'}
 with q.measure('simulation'):
  with (D/'sim.log').open('xb') as out:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=D,check=True,stdout=out,stderr=out,timeout=90)
  log=(D/'sim.log').read_text();need('PASS: 1M' in log and 'B001 MAP pages=612' in log,'incomplete test')
  sim=S.sim(D);q.report['simSHA']=hashlib.sha256(sim).hexdigest();q.report['gates']=S.verify(sim);print('Verified copies, control origins and same histories',flush=True)
 q.compile_image(True);check();q.report['wall']=round(time.monotonic()-t,3);q.write(D/'build_receipt.json',q.report);print(q.report['clock'],q.report['bit'],sha(D/'build_receipt.json'))
