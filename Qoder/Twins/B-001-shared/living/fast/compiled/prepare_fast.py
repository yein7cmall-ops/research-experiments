import model as M,subprocess,time,sys,shutil
from model import R,D,H,S,E,T,need,read,sha
from prepare import qtools
FILES=['learn.v','prob.v','hh_latency.v','twin_b.v','build.tcl','twin_b.fdc','sim.sh','uart_tb.sv','test.sv','model.py','dev.py','plan.json','design.json','prepare_fast.py']

def hashes(folder=D):
 need(all(sha(folder/f)==sha(R/f) for f in FILES),'source drift')
 return {name:sha(R/name) for name in FILES}

def program(lines):return ''.join(f'{op:02x} '+p.ljust(32,b'\0')[::-1].hex()+'\n' for tag,op,p in lines)

def run(folder,lines):
 print('Storage guard',M.space(),flush=True);folder.mkdir();start=time.monotonic()
 for name in FILES:shutil.copyfile(R/name,folder/name)
 (folder/'commands.in').write_text(program(lines),encoding='ascii')
 with (folder/'sim.log').open('xb') as log:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=folder,stdout=log,stderr=log,check=True,timeout=545)
 text=(folder/'sim.log').read_text();need('PASS: 1M' in text and f'F01 PASS pages={len(lines)}' in text,'simulation')
 raw=S.rtl(folder);need(len(raw)==768*len(lines),'page count');print('RTL',len(lines),round(time.monotonic()-start,3),'s',flush=True);return raw

def verify(raw,lines,small=False):
 prev=None;total={};cb=M.legacy_observer()
 for i,(tag,op,p) in enumerate(lines):
  if tag!=prev:
   prev=tag;s=M.initial('speed' if tag=='wrap' else tag);cache={};total[tag]=M.Counter()
   if tag=='wrap':s.update(t=65530,changed=True)
  page=raw[i*768:i*768+768];M.validate(s,op,p,page,cache,cb if tag=='compat' else None)
  if op==241:total[tag].update(M.counts(page))
  if tag=='compat' and s['t']==4446:need(M.digest(M.legacy(s))==M.ANCHOR,'old endpoint')
 print(total,flush=True);return total

def preflight():
 a=read(D/'rtl.json');lines=list(M.schedule());need(a['src']==hashes() and program(lines)==(D/'commands.in').read_text(),'source/streams')
 raw=S.rtl(D);need(E.short(raw)==a['sha'] and a['totals']['compat']['steps']==4446 and a['totals']['compat']['updates']==25,'rtl receipt')
 return raw

def main(mode):
 if mode=='small':
  lines=list(M.schedule())[:20];s=M.initial('speed');s['t']=65530
  lines.extend(('wrap',op,p) for op,p in list(M.mount(s))+[(241,b'\x10\x00\x01'),(242,b'')]);folder=R/'small';raw=run(folder,lines);totals=verify(raw,lines,True);T.write(folder/'ok.json',dict(src=hashes(folder),totals=totals,sha=E.short(raw)));return
 if mode=='rtl':
  need(read(R/'small/ok.json')['src']==hashes(R/'small'),'pilot');lines=list(M.schedule());raw=run(D,lines);totals=verify(raw,lines)
  T.write(D/'rtl.json',dict(src=hashes(),totals=totals,sha=E.short(raw)));return
 need(mode=='build','invalid mode');M.space();raw=preflight();q=qtools();import build
 for f in ['twin_b.v','twin_b.fdc','build.tcl']:need(q.fixed[f]==sha(D/f),'shell drift')
 need(sha(D/'hh_latency.v')==sha(H.ROOT/'hh_latency.v') and sha(D/'prob.v')==sha(H.ROOT/'prob.v'),'latency or traces')
 q.D=D;q.R=D;q.report=dict(seconds={},type='F01 short only',sources=hashes(),simSHA=E.short(raw),rtl={k:sha(D/k) for k in build.files});q.compile_image(True);hashes();q.write(D/'build_receipt.json',q.report);print(q.report['clock'],q.report['bit'],sha(D/'build_receipt.json'))
if __name__=='__main__':main(sys.argv[1])
