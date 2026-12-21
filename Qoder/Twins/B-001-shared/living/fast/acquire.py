"""Bounded one-load F01 trial. Only the original protected CRAM interface is used."""
import prepare_fast as build,model as M
from model import R,D,P,H,S,E,need,read,sha,pack
from prepare import qtools,FPGA
import board as base
import struct,time,signal,sys,os,re,shutil,secrets,hashlib
import zstandard as zstd
BUILD='043a7f5884d1b6decdf9c12fb577e9fb3ff11be99fb6423b10ea85fd6156170b'
BACKUP='107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e'
MAX_PAGES=2000; SPEED_BLOCKS=384; FORMAT='<QQHHBB';BUDGET=16<<20

def check(q,L,G):
 need(sha(H.B/'board.py')=='22d2ca15ac7e16548acfa85e0305ea3ddb69c44ded77a1e4ce2994c7625219b6' and sha(G.BASE)==BACKUP,'guard')
 G.pending();need(sha(D/'build_receipt.json')==BUILD,'build drift');a=read(D/'build_receipt.json');sim=build.preflight()
 need(a['sources']==build.hashes() and a['simSHA']==E.short(sim) and len(sim)==len(list(M.schedule()))*768,'unverified streams')
 for f in ['twin_b.v','twin_b.fdc','build.tcl']:need(sha(D/f)==q.fixed[f],'IO changed')
 rel=D/('release_'+a['bit'][:10]);meta=read(rel/'manifest.json');bits=rel/'twin_b.sbit';svf=rel/'growth.svf'
 need(meta['target']=='PG2L200H-6FBB484' and meta['sources']==a['rtl'] and all(sha(D/f)==h for f,h in meta['sources'].items()),'part or netlist')
 need(sha(bits)==a['bit']==meta['bit'] and sha(svf)==a['svf']==meta['svf'],'image')
 timing=(rel/'twin_b.rtr').read_text(errors='replace');prr=(rel/'twin_b.prr').read_text(errors='replace')
 pins=re.findall(r'^\|\s*(\w+)\s*\|\s*(input|output|inout)\s*\|\s*([A-Z]+\d+)\s*\|',prr,re.M)
 need(sorted(pins)==sorted([('clk','input','R4'),('reset_n','input','U7'),('uart_rx','input','E14'),('uart_tx','output','D17')]),'pins')
 need(all(k in timing for k in ['All Constraints Met','PG2L200H','FBB484','50.0000 MHz']),'timing')
 need([(p.device,p.location) for p in L.comports() if (p.vid,p.pid)==(0x1a86,0x7523)]==[('COM13','1-4')],'serial location')
 history=[read(p) for p in L.V.glob('cram_*.json')];prev=max(history,key=lambda x:x['finish']);prior=read(M.OLD/'receipt.json')
 need(prior['restored'] and prior['verified']==2151 and all(sha(M.OLD/f)==v for f,v in prior['files'].items()),'prior baseline')
 need(not any(x['sbit']==a['bit'] for x in history) and prev==read(M.OLD/'recovered.json')['receipt'] and prev['done'] and prev['id']==['0x603899']*3 and (prev['sbit'],prev['svf'])==L.orig[2:],'load history')
 bundle=bits,svf,a['bit'],a['svf'];L.image(bundle);L.image(L.orig);return bundle,sim

def keep_weights(folder,w):
 need(len(w)==512,'matrix length');key=E.short(w);p=folder/(key+'.w16')
 if not p.exists():
  with p.open('xb') as f:need(f.write(w)==512,'snapshot write');f.flush();os.fsync(f.fileno())
 need(sha(p)==key,'snapshot failed');return key

def compact(tx,rx,wkey):
 # Replace repeated weight bytes only. CRC on the reconstructed frame is still verified.
 if tx[:3]==b'CX3' and 224<=tx[5]<240:
  return 1,tx[:6]+tx[38:],rx
 if tx[:3]==b'CX3' and tx[5]==242:
  need(wkey and E.short(rx[101:613])==wkey,'snapshot digest');return 2,tx,rx[:101]+bytes.fromhex(wkey)+rx[613:]
 return 0,tx,rx

def restore_packet(folder,code,tx,rx,tag):
 if code==1:
  i=tx[5]-224;return tx[:6]+M.image(M.initial(tag))[32*i:32*i+32]+tx[6:],rx
 if code==2:
  h=rx[101:133].hex();w=(folder/(h+'.w16')).read_bytes();need(E.short(w)==h,'matrix ref');return tx,rx[:101]+w+rx[133:]
 need(code==0,'codec');return tx,rx

def savepoint(tag,body,wkey,n):
 # Every checkpoint can independently mount one new branch. No change to past checkpoints.
 s=M.state_fields(body);s.update(version='F01-v1',branch=tag,parent=M.ANCHOR,wref=wkey,page=n)
 return s

def transaction_list():
 yield from M.schedule()
 for _ in range(SPEED_BLOCKS-2):yield 'speed',241,struct.pack('<H',4096)
 yield 'speed',242,b''

def session(L,sim,a):
 codec=zstd.ZstdCompressor(level=3,write_checksum=True);origin=time.monotonic();last=None;num=0;wkey=None;speed=None;timer=None;sn=secrets.randbelow(40000);record=0;start_ns=time.time_ns();counters=M.Counter();sizing=M.space(BUDGET)
 a.update(storage=sizing,blocks=0,pages=0,updates=0,steps=0);tag='compat';begin=None
 seqTags=['compat','change','frozen','noise','stay','speed'];maxFrames=len(sim)//768
 with L.uart() as io,(P/'wire.zst').open('xb',buffering=0) as wire,(P/'checkpoints.zst').open('xb',buffering=0) as journal:
  def flush():
   for f in (wire,journal):os.fsync(f.fileno())
  def exchange(payload=b''):
   nonlocal sn,record,wkey
   need(record<MAX_PAGES and wire.tell()+journal.tell()+16384<BUDGET,'bounded journal')
   need(time.monotonic()-origin<110 and not (P/'STOP').exists(),'controlled stop before block')
   need(shutil.disk_usage(P).free>M.LOW+BUDGET,'disk low before block')
   lab=(b'3' if payload else b'?')+struct.pack('<H',sn);sn+=1;tx=L.frame(b'CX'+lab+payload)
   t=time.time_ns();need(io.write(tx)==len(tx),'short TX');rx=io.read(775 if payload else 7);end=time.time_ns()
   need(len(rx)==(775 if payload else 7) and rx[:5]==b'CY'+lab and L.frame(rx[:-2])==rx,'CRC/serial')
   body=rx[5:-2]
   if payload and payload[0]==242:wkey=keep_weights(P,body[96:608])
   code,x,y=compact(tx,rx,wkey);block=codec.compress(struct.pack(FORMAT,t,end,len(x),len(y),code,seqTags.index(tag))+x+y)
   need(wire.write(block)==len(block),'journal short');record+=1;return body
  def checkpoint(page):
   cp=savepoint(tag,page,wkey,num-1);part=codec.compress(pack(cp)+b'\n');need(journal.write(part)==len(part),'checkpoint short');flush()
  for _ in range(3):exchange()
  for tag,op,p in transaction_list():
   if last!=tag:
    if last:print('closed',last,'pages',num,'elapsed',round(time.monotonic()-origin,2),flush=True)
    last=tag;wkey=None;previous=M.initial(tag)['t'];tot=M.Counter();begin=None
   if op==241 and begin is None:
    begin=time.monotonic()
    if tag=='speed':speed=begin;start_ns=time.time_ns();sizes=(wire.tell(),journal.tell());print('speed begins, direct checkpoint',previous,flush=True)
   body=exchange(S.base.tx(op,p));num+=1;a['pages']=num
   need(M.word(body,0)>>32==0x4600+op,('reply',num,op))
   if num<=maxFrames:need(body==sim[(num-1)*768:num*768],('RTL mismatch',tag,num))
   else:need(tag=='speed' and op in (241,242),'unexpected study branch')
   if op==240:need(M.state_fields(body)['t']==previous,'mount clock')
   elif op==242:
    need(M.state_fields(body)['t']==previous,'snapshot age');checkpoint(body)
    if tag=='speed' and speed is not None:need(wkey==E.short(M.image(M.initial(tag))),'unexpected final matrix')
   elif op==241:
    x=M.counts(body);z=M.state_fields(body);need(x['steps']==int.from_bytes(p[:2],'little') and z['t']==previous+x['steps'] and x['cycles']>=x['steps']*760 and not x['overflow'],'block integrity')
    previous=z['t'];tot.update(x)
    if x['updates']:wkey=None
    if wkey:checkpoint(body)
    if tag=='speed':
     need(not x['updates'] and x['correct']==x['moves'],'stable changed: stop and diagnose');a['blocks']+=1;a['steps']=tot['steps'];counters.update(x)
     if a['blocks']%64==0:print('FPGA speed',a['blocks'],SPEED_BLOCKS,tot['steps'],'steps',round(time.monotonic()-speed,3),'s',wire.tell(),'bytes',flush=True)
     if a['blocks']==SPEED_BLOCKS:
      flush();elapsed=time.monotonic()-speed;a.update(startNs=start_ns,endNs=time.time_ns(),elapsed=elapsed,rate=tot['steps']/elapsed,counts=dict(counters),lastStep=previous,timedBytes=wire.tell()-sizes[0],timedCheckpoints=journal.tell()-sizes[1]);print('timed',a['steps'],elapsed,a['rate'],flush=True)
    elif tag=='compat' and tot['steps']==48:a['pilot']=True;print('first 48 match',flush=True)
    if tag!='speed' and z['t']==6494:a.setdefault('detailedSeconds',{})[tag]=time.monotonic()-begin
  exchange();flush();a.update(wireBytes=wire.tell(),checkpointBytes=journal.tell(),netSession=time.monotonic()-origin,records=record)
  need(a['netSession']<=120 and a['blocks']==SPEED_BLOCKS and a['pilot'] and num==maxFrames+SPEED_BLOCKS-1,'budget or incomplete')

def main(mode):
 need(__debug__ and mode in ('check','temporary-short'),'invalid mode');q=qtools();import physical as L,guard as G
 need(not P.exists(),'one run only');print(M.space());bundle,sim=check(q,L,G)
 if mode=='check':print('offline preflight',len(sim)//768,len(list(transaction_list())),bundle[2]);return
 with base.exclusive():
  start=time.monotonic();P.mkdir();q.D=P;a=q.report=dict(ok=False,restored=False,seconds={},build=BUILD,parent=M.ANCHOR,runner=sha(R/'acquire.py'),scope='F01 CRAM only / no 20 min or day run / 120s max')
  try:
   state,target,blank,replies=base.original(q,G,L,bundle,P)
   need(a['id']==['0x603899']*3 and a['originalChecks']==2151 and a['backup']==BACKUP,'guard')
   need(check(q,L,G)==(bundle,sim),'drift');M.space();G.pending();prior=set(L.V.glob('cram_*.json'))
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
   need(a['restored'] and a['steps']>0 and a['verified']==2151,'incomplete');a['ok']=True
  except BaseException as exc:a['failure']=repr(exc);raise
  finally:
   a['wall']=time.monotonic()-start;a['files']={f.name:sha(f) for f in P.iterdir() if f.is_file()};q.write(P/'receipt.json',a);print('end',a['ok'],a['restored'],a['wall'])
if __name__=='__main__':main(sys.argv[1])
