"""K01 single-use, bounded CRAM run. No scoring of B until data is sealed and original is restored."""
import sys,os,time,signal,struct,secrets,re,shutil
import zstandard as zstd
import experiment as X,build_relay as K
from experiment import R,D,P,H,guard_model as M,S,read,write,sha,pack,need
from prepare import qtools,FPGA
import board as base
BUILD='8357b7b0c32cd8e936fe74ecf3cd4b65e0082a0a178be6a95ac1507948a3b1f2'
BACKUP='107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e'
PREVIOUS='e86e490bad0196c8145c44a34b58cf7acd50e67699b024d49aef067aeb0b36e5'
LIMIT=4<<20

def check(q,L,G):
 need(sha(H.B/'board.py')=='22d2ca15ac7e16548acfa85e0305ea3ddb69c44ded77a1e4ce2994c7625219b6' and sha(G.BASE)==BACKUP,'guard')
 G.pending();need(sha(D/'build_receipt.json')==BUILD,'build drift');a=read(D/'build_receipt.json');sim=K.preflight()
 need(a['sources']==K.hashes(D) and a['simSHA']==X.E.short(sim) and len(sim)==X.PAGES*768,'unverified streams')
 for f in ['twin_b.v','twin_b.fdc','build.tcl']:need(sha(D/f)==q.fixed[f],'IO changed')
 rel=D/('release_'+a['bit'][:10]);meta=read(rel/'manifest.json');bits=rel/'twin_b.sbit';svf=rel/'growth.svf'
 need(meta['target']=='PG2L200H-6FBB484' and meta['sources']==a['rtl'] and all(sha(D/f)==h for f,h in meta['sources'].items()),'netlist')
 need(sha(bits)==a['bit']==meta['bit'] and sha(svf)==a['svf']==meta['svf'],'image')
 timing=(rel/'twin_b.rtr').read_text(errors='replace');prr=(rel/'twin_b.prr').read_text(errors='replace')
 pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',prr,re.M)
 need(sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]),'pins')
 need(all(k in timing for k in ['All Constraints Met','PG2L200H','FBB484','50.0000 MHz']),'timing')
 need([(p.device,p.location) for p in L.comports() if (p.vid,p.pid)==(0x1a86,0x7523)]==[('COM13','1-4')],'serial')
 history=[read(p) for p in L.V.glob('cram_*.json')];prev=max(history,key=lambda x:x['finish']);prior=read(M.P/'receipt.json')
 need(sha(M.P/'receipt.json')==PREVIOUS and prior['restored'] and prior['verified']==2151 and all(sha(M.P/f)==v for f,v in prior['files'].items()),'prior baseline')
 need(not any(x['sbit']==a['bit'] for x in history) and prev==read(M.P/'recovered.json')['receipt'] and prev['done'] and prev['id']==['0x603899']*3 and (prev['sbit'],prev['svf'])==L.orig[2:],'load history')
 bundle=bits,svf,a['bit'],a['svf'];L.image(bundle);L.image(L.orig);return bundle,sim

def session(L,sim,a):
 codec=zstd.ZstdCompressor(level=3,write_checksum=True);start=time.monotonic();seq=secrets.randbelow(40000);a.update(pages=0,teachers=0,cut=0,locked=0);tests={}
 with L.uart() as io,(P/'wire.zst').open('xb',buffering=0) as wire,(P/'timeline.jsonl').open('xb',buffering=0) as timeline:
  def event(i,name,**fields):
   record=pack(dict(k=i,label=name,ns=time.time_ns(),**fields))+b'\n';need(timeline.write(record)==len(record),'log');os.fsync(timeline.fileno())
  def send(op=None,p=b''):
   nonlocal seq
   need(time.monotonic()-start<110 and not (P/'STOP').exists(),'controlled stop')
   need(shutil.disk_usage(P).free>M.LOW+(16<<20) and wire.tell()+timeline.tell()+4096<LIMIT and a['pages']<170,'quota')
   label=(b'3' if op else b'?')+struct.pack('<H',seq);seq+=1;tx=L.frame(b'CX'+label+(S.base.tx(op,p) if op else b''))
   t=time.time_ns();need(io.write(tx)==len(tx),'short TX');rx=io.read(775 if op else 7);end=time.time_ns()
   rec=codec.compress(struct.pack('<QQHH',t,end,len(tx),len(rx))+tx+rx);need(wire.write(rec)==len(rec),'journal short');os.fsync(wire.fileno())
   need(len(rx)==(775 if op else 7) and rx[:5]==b'CY'+label and L.frame(rx[:-2])==rx,'UART sequence/CRC')
   if op:
    n=a['pages'];a['pages']+=1
    # Preflight used only dummy internal pairs for TEST. Never send precomputed output.
    if op!=X.TEST:need(rx[5:-2]==sim[n*768:(n+1)*768],('prefix mismatch',n))
   return rx[5:-2]
  for _ in range(3):send()
  for i,c in enumerate(X.cases()):
   pages=[send(X.TRAIN,X.payload(c)),send(X.EXAM)];g=X.teacher_gate(c,pages);event(i,'teacher',score=g['score']);need(g['passed'],'teacher failed, no emission');a['teachers']+=1
   pages.append(send(X.TALK));pages.append(send(X.CUT));tokens=X.fence(c,pages);event(i,'erased',snapshot=X.E.short(pages[3]));a['cut']+=1
   pair=c['pair']
   if c['variant']=='base':
    need(pair not in tests,'fresh draw');tests[pair]=X.draw();kind='fresh'
   else:kind='matched'
   q=tests[pair];X.valid_questions(q);event(i,kind,challenge=q)
   test=send(X.TEST,X.questions(q));event(i,'committed',page=X.E.short(test));a['locked']+=1
   need(test[:6]==bytes.fromhex('07180594314b') and test[6:96]==pages[3][6:96],'probe mutated learned state')
   if i==0:control=tokens
   if i==2:need(tokens==control,'complement channel drift');a['smallPassed']=True
   if i>=3:need(a['smallPassed'],'pilot gate')
   if i==2 or (i>2 and i%2==0):print('committed pair',pair,'through page',a['pages'],'seconds',round(time.monotonic()-start,3),flush=True)
  send();a.update(wireBytes=wire.tell(),timelineBytes=timeline.tell(),sessionWall=time.monotonic()-start)
  need(a['sessionWall']<=120 and a['teachers']==a['locked']==a['cut']==27 and a['pages']==X.PAGES,'incomplete session')

def main(mode):
 need(__debug__ and mode in ('check','temporary-short'),'invalid mode');q=qtools();import physical as L,guard as G
 need(not P.exists(),'one run only');print(M.space());bundle,sim=check(q,L,G)
 if mode=='check':print('offline guard OK',len(sim)//768,bundle[2]);return
 with base.exclusive():
  start=time.monotonic();P.mkdir();q.D=P;a=q.report=dict(ok=False,restored=False,seconds={},build=BUILD,runner=sha(R/'board_relay.py'),scope='K01 volatile CRAM once; fresh challenge after verified cut')
  try:
   state,target,blank,replies=base.original(q,G,L,bundle,P)
   need(a['id']==['0x603899']*3 and a['originalChecks']==2151 and a['backup']==BACKUP,'guard')
   need(check(q,L,G)==(bundle,sim),'drift');a['spaceGuard']=M.space();G.pending();prior=set(L.V.glob('cram_*.json'))
   prev=signal.signal(signal.SIGINT,lambda *_:(P/'STOP').touch());t=time.monotonic();loaded=False
   try:
    need(not (P/'STOP').exists(),'cancel before load')
    with q.measure('temporaryLoad'):
     try:receipt=L.load(bundle)
     except BaseException:
      a['loadUncertain']=True;new=set(L.V.glob('cram_*.json'))-prior
      if len(new)==1:
       v=read(new.pop());loaded=(v['sbit'],v['svf'])==bundle[2:] and v['id']==a['id'] and v['bytes']==9188552
      raise
     loaded=True;q.write(P/'load.json',read(receipt))
    with q.measure('session'):session(L,sim,a)
   finally:
    try:
     if loaded:
      with q.measure('reloadOriginal'):receipt=L.load(L.orig)
      with q.measure('restoreAndCheck'):
       target+=int((time.monotonic()-t)/30);log=G.restore(state,target,blank,replies,fresh_receipt=receipt)
       q.write(P/'recovered.json',dict(receipt=read(receipt),target=target,verified=len(G.SCAN),frames=log));a.update(restored=True,verified=len(G.SCAN),afterSweeps=G.link.status(bytes.fromhex(log[-1][1])[10:26])['sweeps'])
    finally:signal.signal(signal.SIGINT,prev)
   need(a['restored'] and a['verified']==2151 and a['pages']==X.PAGES,'incomplete');a['ok']=True
  except BaseException as exc:a['failure']=repr(exc);raise
  finally:
   a['wall']=time.monotonic()-start;a['files']={f.name:sha(f) for f in P.iterdir() if f.is_file()};q.write(P/'receipt.json',a);print('end',a['ok'],a['restored'],a['wall'])
if __name__=='__main__':main(sys.argv[1])
