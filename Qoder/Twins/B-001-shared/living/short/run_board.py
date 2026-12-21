"""L01 only. The existing B-001 board guard owns the UART and volatile loader.
A seed is a wiring, not an independent deployment or a continuation of life3.
"""
import sys,os,struct,time,secrets,signal,json,hashlib,re,shutil
from pathlib import Path
import habitat as S,build_living as build
from habitat import need,B
from prepare import qtools,FPGA,sha
import board as base
D=build.D

def check(q,digest):
 need(sha(B/'board.py')=='22d2ca15ac7e16548acfa85e0305ea3ddb69c44ded77a1e4ce2994c7625219b6','guard caller changed')
 need(sha(D/'build_receipt.json')==digest,'unreviewed build')
 a=q.read(D/'build_receipt.json');need(build.check()==a['sources'],'input drift');build.verify_sources()
 need(sha(S.ROOT/'habitat.py')==a['audit'] and a['gate'] and sha(D/'rtl_metrics.json')==a['metrics'],'audit drift or failed gate')
 rel=D/('release_'+a['bit'][:10]);meta=q.read(rel/'manifest.json');bits=rel/'twin_b.sbit';svf=rel/'growth.svf'
 need(meta['target']=='PG2L200H-6FBB484' and meta['sources']==a['rtl'] and all(sha(D/f)==h for f,h in meta['sources'].items()),'invalid RTL')
 need(sha(bits)==a['bit']==meta['bit'] and sha(svf)==a['svf']==meta['svf'],'image drift')
 timing=(rel/'twin_b.rtr').read_text(errors='replace');prr=(rel/'twin_b.prr').read_text(errors='replace')
 pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',prr,re.M)
 need(sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]),'unexpected pins')
 need(all(k in timing for k in ['All Constraints Met','PG2L200H','FBB484','50.0000 MHz']),'timing failure')
 sim=build.full_sim();need(hashlib.sha256(sim).hexdigest()==a['simSHA'] and len(sim)==S.PAGES*768,'simulation drift')
 need(sha(S.ROOT/'twin_b.v')==q.fixed['twin_b.v'] and sha(S.ROOT/'build.tcl')==q.fixed['build.tcl'] and sha(S.ROOT/'twin_b.fdc')==q.fixed['twin_b.fdc'],'board protection')
 need(sha(S.ROOT/'hh_latency.v')==sha(B/'hh_latency.v'),'latency table mismatch')
 return (bits,svf,a['bit'],a['svf']),sim

def session(q,L,d,sim):
 with L.uart() as io,(d/'wire.bin').open('xb',buffering=0) as log,(d/'board.bin').open('xb',buffering=0) as raw:
  sn=secrets.randbelow(42000)
  def exchange(data=b''):
   nonlocal sn
   tag=(b'3' if data else b'?')+struct.pack('<H',sn);sn+=1;tx=L.frame(b'CX'+tag+data)
   stamp=time.time_ns();need(io.write(tx)==len(tx),'short write');n=775 if data else 7;rx=io.read(n)
   log.write(struct.pack('<QQHH',stamp,time.time_ns(),len(tx),len(rx))+tx+rx)
   need(len(rx)==n and rx[:5]==b'CY'+tag and L.frame(rx[:-2])==rx,'bad frame '+str(sn-1));return rx[5:-2]
  for _ in range(3):exchange()
  start=time.monotonic()
  def send(op,p,pol):
   n=q.report['pages']
   if op not in (S.RESULT,S.REST):need(not (d/'STOP').exists(),'stop at completed step')
   if n>=65:need(q.report.get('pilotPassed'),'closed pilot gate')
   # Input is computed by the current world; the testbench stream is only a post-reply check.
   output=exchange(S.S.base.tx(op,p));raw.write(output);q.report['pages']=n+1
   need(output==sim[768*n:768*n+768],('first difference',n,op))
   return output
  def progress(arm,ev,n):
   if n==65:q.report['pilotPassed']=True
   elapsed=round(time.monotonic()-start,3)
   if arm=='main' and ev['t']==640:q.report['mainSeconds']=elapsed
   if ev['t']%128==0 or n==65:print(arm,ev['t'],ev['act'],'at',ev['to'],'balance',ev['after'],elapsed,'s',flush=True)
  events,snaps=S.trial(send,progress);exchange();need(S.summarize(events,snaps)['system'],'closed loop')
 need((d/'board.bin').read_bytes()==sim,'whole trace mismatch')

def run(digest):
 q=qtools();bundle,sim=check(q,digest)
 need(shutil.disk_usage(S.ROOT).free>200000000,'space for raw files')
 import physical as L,guard as G
 with base.exclusive():
  history=[q.read(p) for p in L.V.glob('cram_*.json')]
  need(history and not any(v['sbit']==bundle[2] for v in history),'absent history or previous Shared load')
  latest=max(history,key=lambda v:v['finish'])
  need(latest['done'] and (latest['sbit'],latest['svf'])==L.orig[2:] and latest['id']==['0x603899']*3,'last load is not the original')
  need(sha(G.BASE)=='107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e','original backup changed')
  G.pending()
  d=D/'physical';d.mkdir();start=time.monotonic();q.D=d
  a=q.report=dict(ok=False,restored=False,seconds={},pages=0,build=digest,runner=sha(S.ROOT/'run_board.py'),scope='L01 / temporary CRAM only / COM13 / 1 Mbps')
  try:
   state,target,blank,replies=base.original(q,G,L,bundle,d)
   need(a['id']==['0x603899']*3 and a['originalChecks']==2151 and a['backup']==sha(G.BASE),'original guard mismatch')
   need(check(q,digest)==(bundle,sim),'precheck drift');G.pending()
   prior=set(L.V.glob('cram_*.json'))
   need(len(prior)==len(history),'loader history changed during scan')
   t=time.monotonic();prev=signal.signal(signal.SIGINT,lambda *_:(d/'STOP').touch());loaded=False
   try:
    need(not (d/'STOP').exists(),'cancel before load')
    with q.measure('loadShared'):
     try:receipt=L.load(bundle)
     except BaseException:
      # Loader may have finished shifting CRAM before returning or checking DONE.
      # Never retry the experiment. Only a unique matching receipt permits recovery.
      a['loadUncertain']=True
      created=set(L.V.glob('cram_*.json'))-prior
      if len(created)==1:
       v=q.read(created.pop())
       loaded=(v['sbit'],v['svf'])==bundle[2:] and v['id']==a['id'] and v['bytes']==9188552
      raise
     loaded=True;q.write(d/'load.json',q.read(receipt))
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
   need(a['pages']==S.PAGES and a['restored'],'missing evidence');a['ok']=True
  except BaseException as error:a['failure']=repr(error);raise
  finally:
   a['files']={p.name:sha(p) for p in d.iterdir() if p.is_file()};a['wall']=round(time.monotonic()-start,3);q.write(d/'receipt.json',a);print('session ended',a['ok'],a['restored'],a['wall'],flush=True)
if __name__=='__main__':
 need(len(sys.argv)==3 and sys.argv[1] in ('inspect','temporary-only'),'inspect|temporary-only BUILD_RECEIPT_SHA')
 if sys.argv[1]=='inspect':
  q=qtools();bundle,sim=check(q,sys.argv[2]);import physical as L;L.image(bundle);L.image(L.orig);print('offline preflight',len(sim),bundle[2])
 else:run(sys.argv[2])
