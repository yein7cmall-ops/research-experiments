"""RTL-only and PDS. No physical interface. Preflight never uses the actual held-out challenges."""
import sys,time,subprocess,shutil
import experiment as X
from experiment import R,D,P,S,E,need,read,write,sha
from prepare import qtools
SOURCE=['hh_latency.v','prob.v','learn.v','twin_b.v','uart_tb.sv','test.sv','sim.sh','build.tcl','twin_b.fdc','plan.json','assignments.json','experiment.py','build_relay.py']
ASSIGN='e401658910601132d470aa9c53dd91b112aaead30a72258b00ec67036b0a2399'

def hashes(folder):
 need(sha(R/'assignments.json')==ASSIGN,'preassigned draws changed');need(all(sha(folder/f)==sha(R/f) for f in SOURCE),'inputs changed')
 return {f:sha(folder/f) for f in SOURCE}

def dummy():
 # Same number, length, timing; exclusively intra-set non-target pairs.
 return [[i,6*(i//6)+(i+1)%6,d] for i in range(12) for d in [0,1]]

def commands(cases,tests):
 return ''.join(f'{op:02x} '+p.ljust(32,b'\0')[::-1].hex()+'\n' for c,q in zip(cases,tests,strict=True) for op,p in X.sequence(c,q))

def check(folder,cases,tests):
 hashes(folder);need(commands(cases,tests)==(folder/'commands.in').read_text(),'stream drift')
 raw=S.rtl(folder);need(len(raw)==len(cases)*3840,'bad simulator output')
 for k,(c,q) in enumerate(zip(cases,tests,strict=True)):
  pages=[raw[(5*k+i)*768:(5*k+i+1)*768] for i in range(5)]
  for i,expected in enumerate(X.simulate(c,q)):
   if pages[i]!=expected:
    j=next(a for a in range(768) if expected[a]!=pages[i][a])//6;raise RuntimeError(('difference',k,i,j,hex(X.words(expected)[j]),hex(X.words(pages[i])[j])))
  need(X.teacher_gate(c,pages)['passed'],'teacher verification');X.fence(c,pages)
 return raw

def simulate(folder,cases,tests):
 print('space',X.guard_model.space(),flush=True);folder.mkdir();start=time.monotonic()
 for f in SOURCE:shutil.copyfile(R/f,folder/f)
 (folder/'commands.in').write_text(commands(cases,tests),encoding='ascii')
 with (folder/'sim.log').open('xb') as log:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=folder,stdout=log,stderr=log,check=True,timeout=150)
 text=(folder/'sim.log').read_text();need('PASS: 1M' in text and f'K01 PASS pages={len(cases)*5}' in text,'missing UART/phase assertions')
 raw=check(folder,cases,tests);rec=dict(pages=len(cases)*5,seconds=round(time.monotonic()-start,3),rawSHA=E.short(raw),commands=sha(folder/'commands.in'),files=hashes(folder));write(folder/'rtl.json',rec);print('RTL',folder.name,rec['pages'],rec['seconds'],rec['rawSHA']);return raw

def preflight():
 cases=X.cases();raw=check(D,cases,[dummy()]*len(cases));z=read(D/'rtl.json');need(z['rawSHA']==E.short(raw) and z['files']==hashes(D) and z['pages']==X.PAGES,'preflight mismatch');return raw

def main(mode):
 c=X.cases();pilot=R/'small'
 if mode=='small':
  raw=simulate(pilot,c[:3],[X.draw(X.random.Random(98274))]*3);need(raw[2*768:3*768][96:240]==raw[12*768:13*768][96:240],'overall inversion must not change messages');return
 if mode=='rtl':
  need(read(pilot/'rtl.json')['files']==hashes(pilot),'pilot not verified');simulate(D,c,[dummy()]*len(c));return
 need(mode=='build','mode');X.guard_model.space();raw=preflight();q=qtools();import build
 for f in ['twin_b.v','twin_b.fdc','build.tcl']:need(q.fixed[f]==sha(D/f),'shell drift')
 need(sha(D/'hh_latency.v')==sha(X.H.ROOT/'hh_latency.v'),'HH drift')
 q.D=D;q.R=D;q.report=dict(seconds={},type='K01 only; no board',sources=hashes(D),simSHA=E.short(raw),rtl={f:sha(D/f) for f in build.files});q.compile_image(True);hashes(D);q.write(D/'build_receipt.json',q.report);print(q.report['clock'],q.report['bit'],sha(D/'build_receipt.json'))
if __name__=='__main__':main(sys.argv[1])
