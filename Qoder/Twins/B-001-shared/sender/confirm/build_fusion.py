import study as U,subprocess,shutil,json,time,sys
from study import ROOT,need,sha,S,T,E
from prepare import qtools
D=ROOT/'confirm';P=ROOT/'first'
files=['learn.v','prob.v','twin_b.v','hh_latency.v','build.tcl','twin_b.fdc','test.sv','sim.sh','uart_tb.sv','plan.json','study.py','run_board.py','build_fusion.py']

def check():
 for name in files:need(sha(ROOT/name)==sha(P/name)==sha(D/name),'source drift: '+name)
 return {name:sha(ROOT/name) for name in files}|{'parent/'+f:sha(S.ROOT/f) for f in ['schedule.py','select_test.py','third.py','evaluate.py']}

def commands(cases):return ''.join(f'{op:02x} '+p.ljust(32,b'\0')[::-1].hex()+' '+str(y)+'\n' for c in cases for op,p,y,_ in U.schedule(c))
def verify_sources():
 for d,cases in [(P,U.CASES[:1]),(D,U.CASES[1:])]:need((d/'commands.in').read_text()==commands(cases),'stimulus drift')
def full_sim():return S.rtl(P)+S.rtl(D)

def run(d,cases):
 d.mkdir();t=time.monotonic()
 for name in files:shutil.copyfile(ROOT/name,d/name)
 (d/'commands.in').write_text(commands(cases),encoding='ascii')
 with (d/'sim.log').open('xb') as f:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=d,stdout=f,stderr=f,check=True,timeout=450)
 log=(d/'sim.log').read_text();n=len(cases)*U.PAGES;need('PASS: 1M' in log and f'S03 PASS pages={n}' in log,'testbench')
 print(d.name,n,round(time.monotonic()-t,3),'seconds',flush=True)

def main(mode):
 if mode=='first':
  run(P,U.CASES[:1]);z=U.one(U.CASES[0],S.rtl(P));T.write(P/'review.json',z);print(z['metrics']['hold']);return
 if mode=='confirm':
  need(U.one(U.CASES[0],S.rtl(P))==json.loads((P/'review.json').read_bytes()),'pilot')
  run(D,U.CASES[1:]);check();verify_sources();controls=[U.baseline(c) for c in U.CASES];T.write(D/'controls.json',controls)
  z=U.report(full_sim(),'rtl',controls);T.write(D/'rtl_metrics.json',z);print(z['passes'],z['sets']);
  for k,v in z['totals'].items():print(k,[v[x] for x in ('choices','predictions','groups','ZUsefulFlip','ZIrrelevantFlip')]);
  return
 need(mode=='build','mode');q=qtools();import build
 verify_sources();raw=full_sim();z=json.loads((D/'rtl_metrics.json').read_bytes());need(min(z['passes'].values())>=6 and z['sha']==E.short(raw),'gate')
 q.R=D;q.D=D;q.report=dict(seconds={},type='S03 RTL and PDS',sources=check(),audit=sha(ROOT/'study.py'),gate=True,metrics=sha(D/'rtl_metrics.json'),simSHA=E.short(raw),rtl={f:sha(D/f) for f in build.files})
 q.compile_image(True);need(q.report['sources']==check(),'changed build');q.write(D/'build_receipt.json',q.report);print(q.report['clock'],q.report['bit'],sha(D/'build_receipt.json'))
if __name__=='__main__':main(sys.argv[1])
