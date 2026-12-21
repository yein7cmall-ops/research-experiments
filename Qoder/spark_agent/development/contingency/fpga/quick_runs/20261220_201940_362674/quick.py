"""Two-seed CX3 only: quick.py sim | board [--rebuild] [--stimuli DIR].
Stimuli DIR must contain 811001.in and 821001.in (94 x 561 bytes each).
--resident: run the two-seed hot-configuration experiment in the same CRAM load.
--plan FILE: instead use text commands (new 811001 4 / more 4 gain=0).
--live: after verification accept bounded local commands; replay after restoring B.
No CPU agent. Reuse trained experiment I/O, not a general bitstream loader.
"""
import argparse, contextlib, hashlib, json, os, re, secrets, shutil, signal, struct, subprocess as sp, sys, time, zipfile
from pathlib import Path
from datetime import datetime
R=Path(__file__).resolve().parent
os.chdir(R);sys.dont_write_bytecode=True
SEEDS=(811001,821001)
def need(ok,msg):
 if not ok:raise RuntimeError(msg)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,o):
 with p.open('x',encoding='utf8') as f:json.dump(o,f,indent=1,ensure_ascii=False)
fixed={'build.tcl':'ab530ef993fc1cd4cff2faa349ce792c5741b87aef19c8967dfd98df2cf92810','twin_b.fdc':'c25f897d3f8d2b1a2037bd82586935c20f321eb695d9c3d26a7c74b94cfc3418','twin_b.v':'dadf5cfd290a3c28f305ecf78baf15bc2931e288677b331ab524825b29bb3d1f','build.py':'13fa41afc7db6759c6984fdb63b1eff90a4486a637de4b066f5f1920ab712af9','guard.py':'f2ab9acd3c2809b4943bb8a4498274df53b54f6e96e54ced861b10d099b6088f','guard_ivl.py':'979fd2a5e065b5394e956c66c96f543418072c42feb93915024601a643f8198e','guard.zip':'107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e','physical.py':'bbd76b90edc9880f7b62a63f086978f2f1427b0c637f45cbe51d93c9742730d2','../../../../Twins/verification/load_b_cram.py':'564567fac2ede4a74015c9c37762ce6bbde36f398eaecb3a3baa00b7b7c2eb6c','../../../../Twins/B-Growth/rev2/load_trace.py':'e7cde2bcc5090396bb50f605c4c5e4a81362b7c27f6a9d75bb10a4b1196d9652'}

def validate(payload):
 need(len(payload)==94*561,'exactly 94 pages required')
 for i in range(94):
  data=payload[i*561:(i+1)*561];flag=data[0]
  need((flag>>3&3)<3 and bool(flag&1)==(i in (0,16,32,48,53,66,70,76,82,88)),'bad reset/live')
  need((flag&0xe0)=={74:64,75:192,80:32,81:160,92:32,93:160}.get(i,0),'bad tape schedule')
  need((flag&6)==(2 if 16<=i<32 else 4 if 32<=i<48 else 0),'missing ablation')
  for (v,) in struct.iter_unpack('<I',data[33:545]):
   need(sorted((v>>k)&3 for k in [0,2,4])==[0,1,2] and (v>>6&3)<3 and (v>>8&3)<3 and all((v>>k&7)<7 for k in [11,14,17]),'invalid stimulus')

def compare(a,b,seed,step,phase):
 if a==b:return
 k=next((j for j,(x,y) in enumerate(zip(a,b)) if x!=y),min(len(a),len(b)));j=k//6*6
 def unpack(v):
  if len(v)<6:return {'bytes':v.hex()}
  return dict(port=v[0]&3,move=v[0]>>2&15,attempt=v[0]>>6,y=v[1],mask=v[2],bits=v[3],gain=v[4]-48,flipped=v[5])
 n=step+k//6;page=n//128;offset,name=next((o,l) for o,l in reversed(list(zip([0,16,32,48,53,66,70,76,82,88],['main','flat','noGoal','alt0','alt1','fresh','old','same','live','tape']))) if o<=page)
 report['firstDifference']=dict(seed=seed,phase=phase,branch=name,step=n-offset*128,absolute=n,expected=unpack(a[j:j+6]),actual=unpack(b[j:j+6]))
 raise ValueError(str(report['firstDifference']))

@contextlib.contextmanager
def measure(stage):
 t=time.monotonic();print('BEGIN',stage,flush=True)
 try:yield
 finally:
  sec=round(time.monotonic()-t,3);report['seconds'][stage]=sec;print('TIME',stage,sec,flush=True)

def run_rtl(folder,tapes,groups):
 import resident as S
 extra=0
 with (folder/'vectors.in').open('x',encoding='ascii',newline='\n') as f:
  def vector(page):
   env=page[1:33][::-1].hex()
   for t in range(128):f.write('%02x %s %08x %d\n'%(page[0],env,struct.unpack_from('<I',page,33+4*t)[0],page[545+t//8]>>(t%8)&1))
  for payload in tapes:
   for k in range(0,len(payload),561):vector(payload[k:k+561])
  for page in S.packets(groups,tapes):
   vector(page);extra+=128
 if extra:(folder/'resident.count').write_text(str(extra),encoding='ascii')
 with (folder/'sim.log').open('xb') as f:sp.run(['wsl.exe','--exec','bash','quick.sh'],cwd=folder,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,timeout=360,check=True)
 log=(folder/'sim.log').read_text(errors='replace');need('PASS RTL 24064' in log and 'PASS: 1M' in log,'simulation incomplete')
 if extra:need(f'PASS CFG1 {extra},' in log,'configuration tests incomplete')
 raw=b''.join(bytes.fromhex(x)[::-1] for x in (folder/'trajectory.hex').read_text().splitlines());need(len(raw)==144384+extra*6,'simulation length')
 sim,series=raw[:144384],raw[144384:]
 if groups:
  rows=S.verify(groups,tapes,series,sim)
  (folder/'resident.rtl').write_bytes(series);write(folder/'metrics.json',rows)
 return sim,series


def simulate(args,groups):
 with measure('snapshot_and_stimuli'):
  for name,h in fixed.items():need(digest(R/name)==h,'protection input changed: '+name)
  import build
  for name in build.files+['quick_tb.sv','uart_tb.sv','quick.sh','quick.py','build.py']:shutil.copyfile(R/name,D/name)
  report['rtl']={n:digest(D/n) for n in build.files};report['stimuli']={}
  tapes=[]
  shutil.copyfile(R/'resident.py',D/'resident.py')
  for seed in SEEDS:
   payload=(args.stimuli/f'{seed}.in').read_bytes() if args.stimuli else sp.check_output(['node','host.cjs','prepare',str(seed)],timeout=20)
   validate(payload);p=D/f'{seed}.in';p.write_bytes(payload);report['stimuli'][seed]=digest(p);tapes.append(payload)
 with measure('iverilog'):
  sim,series=run_rtl(D,tapes,groups)
  for i,s in enumerate(SEEDS):
   b=sim[i*72192:(i+1)*72192];(D/f'{s}.rtl').write_bytes(b)
   if args.baseline:
    ref=R/'physical'/f'{s}.bin';compare(ref.read_bytes(),b,s,0,'historical vs RTL')
  report['baselineChecked']=args.baseline
 return tapes,sim,series

def compile_image(rebuild):
 import build
 with measure('pds_and_checks'):
  src=report['rtl'];cache=R/'quick_runs';rel=None
  if not rebuild:
   for f in sorted(cache.glob('*/release_*/manifest.json'),reverse=True):
    if read(f)['sources']==src and (f.parents[1]/'receipt.json').exists():
     old=read(f.parents[1]/'receipt.json')
     if old.get('ok') and old.get('restored') and old.get('bit')==read(f)['bit'] and old.get('svf')==read(f)['svf']:rel=f.parent;break
  report['cacheHit']=bool(rel)
  if rel is None:
   build.R=D
   with (D/'pds.log').open('x') as f,contextlib.redirect_stdout(f):build.build()
   rel=next(D.glob('release_*'));work=Path((D/'pds.log').read_text().splitlines()[0]);shutil.copyfile(work/'build.log',D/'build.log')
  m=read(rel/'manifest.json');checksrc();need(m['sources']==src and m['target']=='PG2L200H-6FBB484','part/source mismatch')
  timing=(rel/'twin_b.rtr').read_text(errors='replace');prr=(rel/'twin_b.prr').read_text(errors='replace')
  pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',prr,re.M)
  need(sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_tx','output','D17'),('uart_rx','input','E14')]),'pins')
  need(all(x in timing for x in ['All Constraints Met','PG2L200H','FBB484','50.0000 MHz']),'timing failed')
  report.update(bit=m['bit'],svf=m['svf'],release=str(rel),warnings=m['warnings'],pins=pins,clock=next(x.strip() for x in timing.splitlines() if '50.0000 MHz' in x))
  return rel/'twin_b.sbit',rel/'growth.svf',m['bit'],m['svf']

def checksrc():
 for k,h in report['rtl'].items():need(digest(D/k)==h and digest(R/k)==h,'source changed during run: '+k)

def session(groups,tapes,sim,series,call,live):
 import resident as S
 stop=D/'STOP';previous=None;pos=0
 rows=report['blocks']=[]
 with (D/'resident.bin').open('xb',buffering=0) as log,(D/'resident.board').open('xb',buffering=0) as out:
  def request(page):
   nonlocal pos
   need(not stop.exists(),'stop at packet boundary')
   answer=call(page,sink=log);out.write(answer)
   if pos<len(series):
    expected=series[pos:pos+768]
    if expected!=answer:
     off=next(k for k,(x,y) in enumerate(zip(expected,answer)) if x!=y)
     report['firstDifference']=dict(phase='resident',frame=pos//768,word=off//6,byte=off%6,expected=expected[off],actual=answer[off])
     raise RuntimeError(str(report['firstDifference']))
   pos+=768;return answer
  def block(i):
   nonlocal previous
   row,timing,previous=S.run_group(groups,i,tapes,request,sim,previous)
   rows.append({**row,**timing});print('RESIDENT',json.dumps(rows[-1]),flush=True)
  for i in range(len(groups)):block(i)
  need(pos==len(series),'incomplete resident test')
  if live:
   for line in S.commands(stop):
    try:
     if len(groups)==report['planned']:need(line.startswith('new '),'first live command must start a new life')
     g=S.parse(line,groups)
    except (RuntimeError,ValueError) as exc:
     print('Rejected before serial:',exc,flush=True);continue
    groups.append(g);block(len(groups)-1)
    if len(groups)>=S.MAX_GROUPS or sum(x.count for x in groups)>=S.MAX_PAGES:break

def hardware(bundle,tapes,sim,groups,series,live):
 import physical as P,guard as G
 with measure('restore_precheck'):
  G.pending();G.files=G.verified();G.link=G.module('link',G.files);G.trace=G.module('trace',G.files)
  with zipfile.ZipFile(G.BASE) as z:
   for k,v in G.files.items():need(z.read(k)==v,'backup mismatch')
   state,target,blank,replies=G.validate(json.loads(z.read('guard.json')))
  P.image(P.orig);P.image(bundle);checksrc()
  need(shutil.disk_usage(R).free>50000000,'insufficient room for receipts')
 with measure('board_precheck'):
  rec=G.observe();write(D/'before.json',rec);target=G.compare(G.decode(rec['frames']),state,target,(rec['end_ns']-rec['start_ns'])/1e9)
  with P.L.cable() as link:
   ids=[link.identify() for _ in range(3)];link.reset();link.idle();need(link.status()==0x81ffca0,'board status');report['ids']=list(map(hex,ids))
  checksrc();report['startSweeps']=target
 t0=time.monotonic();previous=signal.signal(signal.SIGINT,lambda *_: (D/'STOP').touch());loaded=False
 try:
  need(not (D/'STOP').exists(),'cancelled before load')
  with measure('temporary_load'):
   receipt=P.load(bundle);loaded=True;write(D/'load.json',read(receipt))
  with measure('uart_handshake'),P.uart() as io,(D/'wire.bin').open('xb',buffering=0) as log:
   seq=secrets.randbelow(60000)
   def call(data=b'',*,sink=log):
    nonlocal seq
    tag=(b'3' if data else b'?')+struct.pack('<H',seq);seq+=1;tx=P.frame(b'CX'+tag+data)
    stamp=time.time_ns();need(io.write(tx)==len(tx),'short write');rx=io.read(775 if data else 7)
    sink.write(struct.pack('<QHH',stamp,len(tx),len(rx))+tx+rx)
    need(len(rx)==(775 if data else 7) and rx[:5]==b'CY'+tag and P.frame(rx[:-2])==rx,'bad response/CRC '+str(seq-1));return rx[5:-2]
   for _ in range(3):call()
   for j,seed in enumerate(SEEDS):
    with measure(str(seed)),(D/f'{seed}.board').open('xb') as out:
     for page in range(94):
      need(not (D/'STOP').exists(),'stop at packet boundary');pos=j*72192+page*768
      b=call(tapes[j][page*561:(page+1)*561]);out.write(b);compare(sim[pos:pos+768],b,seed,page*128,'RTL vs board')
     report['passed'].append(seed);print('PASS physical',seed,12032,flush=True)
   call()
   if groups:
    with measure('resident_session'):session(groups,tapes,sim,series,call,live)
 finally:
  try:
   if loaded:
    with measure('restore_load'):receipt=P.load(P.orig)
    with measure('restore_replay_and_check'):
     target+=int((time.monotonic()-t0)/30);raw=G.restore(state,target,blank,replies,fresh_receipt=receipt)
     write(D/'recovered.json',{'receipt':read(receipt),'frames':raw,'target':target,'verified':len(G.SCAN)})
     report.update(restored=True,restoredSweeps=target,verified=len(G.SCAN))
  finally:signal.signal(signal.SIGINT,previous)

def main():
 global D,report
 import resident as S
 parser=argparse.ArgumentParser(description=__doc__,epilog=S.__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
 parser.add_argument('mode',choices=['sim','board']);parser.add_argument('--rebuild',action='store_true');parser.add_argument('--baseline',action='store_true');parser.add_argument('--stimuli',type=Path)
 parser.add_argument('--resident',action='store_true');parser.add_argument('--plan',type=Path,help='UTF-8 file with one batch per line')
 parser.add_argument('--live',action='store_true',help='board only: enter more experiments without reloading')
 args=parser.parse_args()
 if args.live and args.mode!='board':parser.error('--live requires board')
 groups=S.plan(args.plan.read_text('utf-8-sig').splitlines() if args.plan else None) if args.resident or args.live or args.plan else []
 need(__debug__,'no -O');start=time.monotonic();D=R/'quick_runs'/datetime.now().strftime('%Y%m%d_%H%M%S_%f');D.mkdir(parents=True);print(D,flush=True)
 report=dict(mode=args.mode,seeds=SEEDS,seconds={},ok=False,passed=[],restored=False)
 lock=R/'.quick.lock';fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.write(fd,str(os.getpid()).encode());os.close(fd)
 try:
  report['planned']=len(groups)
  if groups:write(D/'planned.json',[dict(seed=g.seed,start=g.start,count=g.count,**g.params) for g in groups])
  tapes,sim,series=simulate(args,groups);checksrc()
  if args.mode=='board':
   hardware(compile_image(args.rebuild),tapes,sim,groups,series,args.live);need(report['restored'] and tuple(report['passed'])==SEEDS,'incomplete')
   if groups:
    write(D/'executed.json',[dict(seed=g.seed,start=g.start,count=g.count,**g.params) for g in groups])
    if len(groups)>report['planned']:
     # Live commands were unknown at preflight. Replay the complete trajectory
     # from birth after restoration, not between commands on a resident board.
     with measure('post_live_rtl'):
      replay=D/'replay';replay.mkdir()
      for name in [*report['rtl'],'quick_tb.sv','uart_tb.sv','quick.sh']:shutil.copyfile(D/name,replay/name)
      baseline,series=run_rtl(replay,tapes,groups);need(baseline==sim,'baseline drift')
      shutil.copyfile(replay/'resident.rtl',D/'live.rtl')
    need((D/'resident.board').read_bytes()==series,'resident RTL mismatch')
    report['residentVerified']=sum(g.count for g in groups)*128
  report['ok']=True
 except BaseException as exc:
  report['failure']=repr(exc);raise
 finally:
  lock.unlink();report['wallSeconds']=round(time.monotonic()-start,3);report['files']={f.name:digest(f) for f in D.iterdir() if f.is_file()};write(D/'receipt.json',report);print('receipt',D/'receipt.json',report['ok'],report['wallSeconds'],flush=True)
if __name__=='__main__':main()
