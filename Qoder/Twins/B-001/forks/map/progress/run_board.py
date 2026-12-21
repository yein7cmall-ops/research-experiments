"""One bounded, exclusive CRAM session. Replay data are ALWAYS from an earlier board reply."""
import sys,os,struct,time,secrets,signal,json,hashlib,re
from datetime import datetime
import schedule as S, build_life as build
from schedule import need,B,J,TOTAL
from prepare import qtools,sha
import board as base
D=build.D

def check(q,digest):
 need(sha(B/'board.py')=='22d2ca15ac7e16548acfa85e0305ea3ddb69c44ded77a1e4ce2994c7625219b6','guard caller changed')
 need(sha(D/'build_receipt.json')==digest,'unreviewed build')
 a=q.read(D/'build_receipt.json');need(build.check()==a['sources'],'input drift')
 rel=D/('release_'+a['bit'][:10]);meta=q.read(rel/'manifest.json');bits=rel/'twin_b.sbit';svf=rel/'growth.svf'
 need(meta['target']=='PG2L200H-6FBB484' and meta['sources']==a['rtl'] and all(sha(D/f)==h for f,h in meta['sources'].items()),'invalid RTL')
 need(sha(bits)==a['bit']==meta['bit'] and sha(svf)==a['svf']==meta['svf'],'image drift')
 timing=(rel/'twin_b.rtr').read_text(errors='replace');prr=(rel/'twin_b.prr').read_text(errors='replace')
 pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',prr,re.M)
 need(sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]),'unexpected pins')
 need(all(k in timing for k in ['All Constraints Met','PG2L200H','FBB484','50.0000 MHz']),'timing failure')
 sim=S.sim(D);need(hashlib.sha256(sim).hexdigest()==a['simSHA'],'simulation drift');S.verify(sim)
 return (bits,svf,a['bit'],a['svf']),sim

def session(q,L,d,sim):
 with L.uart() as io,(d/'wire.bin').open('xb',buffering=0) as log,(d/'board.bin').open('xb',buffering=0) as raw:
  sn=secrets.randbelow(58000)
  def exchange(data=b''):
   nonlocal sn
   tag=(b'3' if data else b'?')+struct.pack('<H',sn);sn+=1;tx=L.frame(b'CX'+tag+data)
   stamp=time.time_ns();need(io.write(tx)==len(tx),'short write');n=775 if data else 7;rx=io.read(n)
   log.write(struct.pack('<QQHH',stamp,time.time_ns(),len(tx),len(rx))+tx+rx)
   need(len(rx)==n and rx[:5]==b'CY'+tag and L.frame(rx[:-2])==rx,'bad frame '+str(sn-1));return rx[5:-2]
  for _ in range(3):exchange()
  store={};data=bytearray()
  for n,(id,k,op,p,src,dst) in enumerate(J):
   need(not (d/'STOP').exists(),'stop at page boundary')
   if n==S.GATE:
    gates=S.gates(data);q.write(d/'replication.json',gates);q.report['replicationPassed']=True
    print('PASS old sensor controls and interrupted checkpoint copies',flush=True)
   if n>=S.GATE:need(q.report.get('replicationPassed'),'gate closed')
   if n==S.PILOT:
    S.pilot(data);q.report['pilotPassed']=True
    print('PASS first map triplet and split vs unbroken, now remaining short cases',flush=True)
   if n>=S.PILOT:need(q.report.get('pilotPassed'),'pilot gate closed')
   if src:
    need(S.snap(store[src])['id']==id,'origin id mismatch');p=store[src][:32]
   output=exchange(S.base.tx(op,p));raw.write(output);data.extend(output);q.report['pages']=n+1
   expect=sim[n*768:(n+1)*768]
   if output!=expect:
    i=next(t for t in range(768) if expect[t]!=output[t]);pos=6*(i//6)
    q.report['firstDifference']=[n,id,k,i//6,expect[pos:pos+6].hex(),output[pos:pos+6].hex()];raise RuntimeError(q.report['firstDifference'])
   if src:need(output==store[src],'restore response mismatch')
   if dst:store[dst]=output
   if (n+1)%48==0:print('wire pages',n+1,'/',len(J),flush=True)
  exchange();S.verify(data);need(data==sim,'whole trace mismatch');q.report['decisions']=TOTAL

def run(digest):
 q=qtools();bundle,sim=check(q,digest)
 import physical as L,guard as G
 with base.exclusive():
  d=D/'physical';d.mkdir();start=time.monotonic();q.D=d
  a=q.report=dict(ok=False,restored=False,seconds={},pages=0,build=digest,runner=sha(S.ROOT/'run_board.py'),scope='B-001 life3 / temporary CRAM / no EEPROM or Flash')
  try:
   state,target,blank,replies=base.original(q,G,L,bundle,d)
   need(check(q,digest)==(bundle,sim),'precheck drift');G.pending()
   t=time.monotonic();prev=signal.signal(signal.SIGINT,lambda *_:(d/'STOP').touch());loaded=False
   try:
    need(not (d/'STOP').exists(),'cancel before load')
    with q.measure('loadLife'):
     receipt=L.load(bundle);loaded=True;q.write(d/'load.json',q.read(receipt))
    with q.measure('session'):session(q,L,d,sim)
   finally:
    try:
     if loaded:
      with q.measure('reloadOriginal'):receipt=L.load(L.orig)
      with q.measure('restoreAndReadBack'):
       target+=int((time.monotonic()-t)/30);log=G.restore(state,target,blank,replies,fresh_receipt=receipt)
       q.write(d/'recovered.json',dict(receipt=q.read(receipt),frames=log,target=target,verified=len(G.SCAN)))
       a.update(restored=True,afterSweeps=G.link.status(bytes.fromhex(log[-1][1])[10:26])['sweeps'],verified=len(G.SCAN))
    finally:signal.signal(signal.SIGINT,prev)
   need(a['pages']==len(J) and a['restored'],'missing evidence');a['ok']=True
  except BaseException as error:a['failure']=repr(error);raise
  finally:
   a['files']={p.name:sha(p) for p in d.iterdir() if p.is_file()};a['wall']=round(time.monotonic()-start,3);q.write(d/'receipt.json',a);print('session ended',a['ok'],a['restored'],a['wall'],flush=True)
if __name__=='__main__':
 need(len(sys.argv)==3 and sys.argv[1] in ('inspect','temporary-only'),'inspect|temporary-only BUILD_RECEIPT_SHA')
 if sys.argv[1]=='inspect':
  q=qtools();bundle,sim=check(q,sys.argv[2]);import physical as L;L.image(bundle);L.image(L.orig);print('offline preflight',len(sim),bundle[2])
 else:run(sys.argv[2])
