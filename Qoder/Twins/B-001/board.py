"""One bounded B-001 test, exclusive with quick.py. No generic wire/write path."""
import hashlib,json,time,sys,os,signal,zipfile,secrets,struct,shutil,contextlib,re
from pathlib import Path
from datetime import datetime
import protocol as P
from protocol import need,R
from prepare import FPGA,qtools,sha

def identified(q,folder,expected):
 import build
 receipt=folder/'build_receipt.json';need(sha(receipt)==expected,'changed build receipt')
 a=q.read(receipt);need(a['scope']=='RTL + PDS only; not physical','not built')
 for k,h in {**a['inputs'],**a['rtl']}.items():need(sha(R/k)==sha(folder/k)==h,'source changed '+k)
 need(set(a['rtl'])==set(build.files),'incomplete RTL')
 rel=Path(a['release']);need(rel.parent==folder,'release not local')
 m=q.read(rel/'manifest.json');need(m['sources']==a['rtl'] and m['target']=='PG2L200H-6FBB484','wrong target/source')
 bits=rel/'twin_b.sbit';svf=rel/'growth.svf'
 need(sha(bits)==m['bit']==a['bit'] and sha(svf)==m['svf']==a['svf'],'release mismatch')
 timing=(rel/'twin_b.rtr').read_text(errors='replace');io=(rel/'twin_b.prr').read_text(errors='replace')
 need(all(x in timing for x in ('All Constraints Met','PG2L200H','FBB484','50.0000 MHz')),'timing')
 pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',io,re.M)
 need(sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]),'unexpected IO')
 sim=P.unpack_hex(folder/'sim.hex');need(hashlib.sha256(sim).hexdigest()==a['simSHA'] and P.score(sim)==q.read(folder/'sim.json'),'unverified RTL')
 need(len(list(P.commands()))==62 and [P.PLAN[n]['identity'] for n in ('initial','heldout')]==[1001,1002],'budget')
 return (bits,svf,m['bit'],m['svf']),sim

@contextlib.contextmanager
def exclusive():
 p=FPGA/'.quick.lock';fd=os.open(p,os.O_EXCL|os.O_CREAT|os.O_WRONLY)
 try:
  os.write(fd,('B001 '+str(os.getpid())).encode());os.close(fd);yield
 finally:p.unlink()

def original(q,G,L,bundle,d):
 with q.measure('guardSimulation'):
  G.pending();G.files=G.verified();G.link=G.module('link',G.files);G.trace=G.module('trace',G.files)
  with zipfile.ZipFile(G.BASE) as z:
   for k,v in G.files.items():need(z.read(k)==v,'original image backup drift')
   state,target,blank,replies=G.validate(json.loads(z.read('guard.json')))
  L.image(L.orig);L.image(bundle);need(shutil.disk_usage(R).free>60000000,'receipt space')
 with q.measure('originalScan'):
  rec=G.observe();q.write(d/'before.json',rec);target=G.compare(G.decode(rec['frames']),state,target,(rec['end_ns']-rec['start_ns'])/1e9)
  need(target<65000,'counter wrap risk')
  with L.L.cable() as link:
   ids=[hex(link.identify()) for _ in range(3)];link.reset();link.idle();status=link.status();need(status==0x81ffca0,'unexpected board status')
  q.report.update(beforeSweeps=target,originalChecks=len(G.SCAN),id=ids,status=hex(status),backup=sha(G.BASE));print('Original BGRW2 restorable',ids,target,flush=True)
 return state,target,blank,replies

def exercise(q,L,d,sim):
 with L.uart() as io,(d/'wire.bin').open('xb',buffering=0) as log,(d/'board.bin').open('xb',buffering=0) as raw:
  seq=secrets.randbelow(60000)
  def exchange(data=b''):
   nonlocal seq
   header=(b'3' if data else b'?')+struct.pack('<H',seq);seq+=1
   tx=L.frame(b'CX'+header+data);stamp=time.time_ns();need(io.write(tx)==len(tx),'UART short TX')
   size=775 if data else 7;rx=io.read(size)
   log.write(struct.pack('<QQHH',stamp,time.time_ns(),len(tx),len(rx))+tx+rx)
   need(len(rx)==size and rx[:5]==b'CY'+header and L.frame(rx[:-2])==rx,'UART sequence/CRC '+str(seq-1));return rx[5:-2]
  for _ in range(3):exchange()
  for i,(subject,k,op,payload,src) in enumerate(P.commands()):
   need(not (d/'STOP').exists(),'controlled stop after a complete reply')
   if k=='main':pages={}
   if k=='pausedRead':
    # Deliberately withhold UART commands for a measured pause, not a process wait.
    then=time.monotonic();time.sleep(1.05);q.report['pause'][subject]=time.monotonic()-then
   if src in (2,3):
    key='mid' if src==2 else 'final';P.snapshot(pages[key]);payload=pages[key][:24]
   out=exchange(P.tx(op,payload));pages[k]=out;raw.write(out)
   expected=sim[i*768:(i+1)*768];q.report['pages']=i+1
   if out!=expected:
    n=next(j for j in range(768) if out[j]!=expected[j]);pos=n//6*6
    q.report['difference']=dict(subject=subject,branch=k,word=n//6,expected=expected[pos:pos+6].hex(),got=out[pos:pos+6].hex());raise ValueError(str(q.report['difference']))
   if k=='savedMain':
    item=P.audit_one(pages,P.PLAN[subject]);print(subject,'actual board',item['gates'],item['firstActionDiff'],flush=True)
  exchange()
 need((d/'board.bin').read_bytes()==sim,'partial board trace')
 q.write(d/'summary.json',P.score((d/'board.bin').read_bytes(),d))

def main(tag,expected):
 q=qtools();need(tag.isalnum(),'invalid tag');folder=R/'runs'/tag
 bundle,sim=identified(q,folder,expected)
 import physical as L,guard as G
 with exclusive():
  start=time.monotonic();d=folder/('board_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));d.mkdir();q.D=d;print('Output',d,flush=True)
  report=q.report=dict(ok=False,restored=False,pages=0,seconds={},pause={},build=expected,runner=sha(Path(__file__)),source='B-001 single temporary CRAM; COM13 1000000 8N1')
  try:
   state,target,blank,replies=original(q,G,L,bundle,d)
   need(identified(q,folder,expected)==(bundle,sim),'inputs changed');G.pending()
   t=time.monotonic();prev=signal.signal(signal.SIGINT,lambda *_:(d/'STOP').touch());loaded=False
   try:
    need(not (d/'STOP').exists(),'stopped before load')
    with q.measure('loadB001'):
     receipt=L.load(bundle);loaded=True;q.write(d/'load.json',q.read(receipt))
    with q.measure('experimentIncludingPause'):exercise(q,L,d,sim)
   finally:
    try:
     if loaded:
      with q.measure('reloadOriginal'):receipt=L.load(L.orig)
      with q.measure('restoreAndReadBack'):
       target+=int((time.monotonic()-t)/30)
       log=G.restore(state,target,blank,replies,fresh_receipt=receipt)
       q.write(d/'recovered.json',dict(receipt=q.read(receipt),frames=log,target=target,verified=len(G.SCAN)))
       report.update(restored=True,afterSweeps=G.link.status(bytes.fromhex(log[-1][1])[10:26])['sweeps'],verified=len(G.SCAN))
    finally:signal.signal(signal.SIGINT,prev)
   need(report['pages']==62 and report['restored'],'incomplete session');report['ok']=True
  except BaseException as exc:report['failure']=repr(exc);raise
  finally:
   report['files']={p.relative_to(d).as_posix():sha(p) for p in d.rglob('*') if p.is_file()}
   report['wall']=round(time.monotonic()-start,3);q.write(d/'receipt.json',report);print('B-001 receipt',d,report['ok'],report['restored'],report['wall'],flush=True)
if __name__=='__main__':
 need(len(sys.argv)==4 and sys.argv[1]=='temporary-only','board.py temporary-only BUILD_TAG BUILD_RECEIPT_SHA256');main(*sys.argv[2:])
