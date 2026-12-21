"""Compile the isolated S01 design. This file never opens a board."""
import shutil,sys,subprocess,time,hashlib
import schedule as S
from schedule import ROOT,need
from prepare import qtools,sha
D=ROOT/'runs/short'

def check():
 for f in S.project():need(sha(D/f)==sha(ROOT/f),'source changed '+f)
 return {f:sha(D/f) for f in S.project()}

def run(folder,cases):
 folder.mkdir()
 for name in S.project():shutil.copyfile(ROOT/name,folder/name)
 n=S.vectors(folder,cases);t=time.monotonic()
 with (folder/'sim.log').open('xb') as out:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=folder,check=True,stdout=out,stderr=out,timeout=420)
 log=(folder/'sim.log').read_text();need('PASS: 1M' in log and f'S01 PASS pages={n}' in log,'incomplete test')
 data=S.rtl(folder);need(len(data)==768*n,'short result')
 print('RTL',n,'pages',round(time.monotonic()-t,3),'seconds',hashlib.sha256(data).hexdigest(),flush=True)
 return data

def full_sim():
 return b''.join(S.rtl(folder) for folder in (ROOT/'runs/pilot0',ROOT/'runs/develop',D))

def verify_sources():
 for folder,cases in zip([ROOT/'runs/pilot0',ROOT/'runs/develop',D],[S.CASES[:1],S.CASES[1:8],S.CASES[8:]]):
  # A schedule change is permitted only before the confirmation run, with the
  # same sensory and outcome command stream proven for existing pilot traces.
  for f in S.project():
   if f!='schedule.py':need(sha(folder/f)==sha(ROOT/f),'changed RTL/plan '+f)
  expected=''.join(f'{op:02x} '+p.ljust(32,b'\0')[::-1].hex()+' '+str(y)+'\n' for c in cases for op,p,y,_ in S.schedule(c))
  need(expected==(folder/'commands.in').read_text(),'test inputs changed')

if __name__=='__main__':
 mode=sys.argv[1];need(mode in ('develop','build'),'develop or build')
 if mode=='develop':run(ROOT/'runs/develop',S.CASES[1:8]);sys.exit()
 import evaluate as E
 t=time.monotonic();q=qtools();import build
 q.R=D;q.D=D;q.report={'seconds':{},'type':'S01 / offline RTL and PDS'}
 with q.measure('simulation'):
  run(D,S.CASES[8:]);verify_sources();sim=full_sim();q.report['simSHA']=hashlib.sha256(sim).hexdigest()
  need(len(sim)==len(S.J)*768,'page count')
  verified=E.all_cases(sim,source='rtl');q.write(D/'rtl_metrics.json',verified)
  print('RTL review',verified['confirmation'],flush=True)
 q.report.update(rtl={f:sha(D/f) for f in build.files},sources=check(),audit=sha(ROOT/'evaluate.py'))
 q.compile_image(True);check();q.report['wall']=round(time.monotonic()-t,3);q.write(D/'build_receipt.json',q.report);print(q.report['clock'],q.report['bit'],sha(D/'build_receipt.json'))
