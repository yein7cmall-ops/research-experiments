"""Offline proof and replay archive. Never opens any device."""
from datetime import datetime
from pathlib import Path
import struct,json,sys
import habitat as H,build_living as build
from habitat import ROOT,S,E,T,need,read,sha
from audit import identity,crc
D=build.D;P=D/'physical';A=ROOT/'archive'

def inspect():
 r=read(P/'receipt.json');b=read(D/'build_receipt.json');rec=read(P/'recovered.json');load=read(P/'load.json')
 need(r['ok'] and r['restored'] and r['verified']==r['originalChecks']==2151 and r['pages']==H.PAGES and r['pilotPassed'],'receipt')
 need(r['build']==sha(D/'build_receipt.json') and r['runner']==sha(ROOT/'run_board.py') and b['sources']==build.check(),'drift');build.verify_sources()
 for f,h in r['files'].items():need(sha(P/f)==h,'archive drift')
 need(load['sbit']==b['bit'] and load['svf']==b['svf'] and rec['receipt']['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b' and rec['receipt']['svf']=='d807ca3150864d925f51f6f1e93037417b1b4add0465ff19ea49a701de87b2ca','image')
 for image in [load,rec['receipt']]:need(image['id']==['0x603899']*3 and image['done'] and image['bytes']==9188552,'part')
 before=read(P/'before.json')['frames'][1:];after=rec['frames'][-2151:]
 need(len(before)==2151 and list(map(identity,before))==list(map(identity,after)) and r['beforeSweeps']<=rec['target']<=r['afterSweeps'],'guard state')
 raw=(P/'board.bin').read_bytes();need(raw==build.full_sim() and E.short(raw)==b['simSHA'],'board vs RTL');ev,sn=H.replay(raw)
 times=[];last=0;seq=None
 with (P/'wire.bin').open('rb') as f:
  def readpair():
   nonlocal last,seq
   t,end,n,k=struct.unpack('<QQHH',f.read(20));tx=f.read(n);rx=f.read(k);num=E.get(tx[3:5]);need(t>=last and end>=t and (seq is None or num==seq+1) and crc(tx) and crc(rx) and rx[:5]==b'CY'+tx[2:5],'wire');seq=num;last=end;return tx,rx,t,end
  def ping():
   tx,rx,*_=readpair();need(tx[:3]==b'CX?' and len(tx)==len(rx)==7,'ping')
  def stream(op,p,pol):
   tx,rx,t,end=readpair();n=len(times);times.append([t,end]);need(tx[5:-2]==S.base.tx(op,p) and tx[:3]==b'CX3' and rx[5:-2]==raw[n*768:(n+1)*768],'world I/O mismatch')
   if op==H.SENSE:need(pol==0 and not any(tx[17:-2]),'leak')
   return rx[5:-2]
  for _ in range(3):ping()
  need(H.trial(stream)==(ev,sn),'wire replay');ping();need(not f.read(1),'trailing bytes')
 need(len(times)==H.PAGES,'short wire')
 if not A.exists():H.archive(A,'FPGA + local world',ev,sn)
 replayHash=H.disk_test(A)
 for arm in ev:need(sha(A/(arm+'.jsonl'))==sha(D/'rtl'/(arm+'.jsonl')),'event archive')
 for key,state in sn.items():need(H.digest(state)==sha(A/(key+'.json')),'state mismatch')
 sizes=lambda folder:sum(f.stat().st_size for f in folder.iterdir() if f.is_file())
 events=ev['main'];bad=[x['t'] for x in events[320:] if x['p']==3 and x['y'] is not None and x['prediction']!=x['y']];loc=[x for x in events if x['t']>320 and x['p']==3 and x['y'] is not None];need(len(loc)>0,'local visit')
 report=dict(provenance='physical UART replies; environment executed locally. Snapshot probes offline. No other histories counted.',id=H.IDENT,sourcePlan=sha(ROOT/'plan.json'),manifest=sha(A/'index.json'),main=640,totalWithControls=1312,pages=len(times),mainSeconds=r['mainSeconds'],mainStepsPerSec=640/r['mainSeconds'],totalSeconds=r['wall'],sessionSeconds=r['seconds']['session'],first=datetime.fromtimestamp(times[0][0]/1e9).astimezone().isoformat(),last=datetime.fromtimestamp(times[1281][1]/1e9).astimezone().isoformat(),mainLogBytes=(A/'main.jsonl').stat().st_size,mainSnapshotBytes=sum(f.stat().st_size for f in A.glob('main-*.json')),allArchiveBytes=sizes(A),rawAndProtectionBytes=sizes(P),restored=r['verified'],sweeps=[r['beforeSweeps'],r['afterSweeps']],restoredSteps=32,diskReplayHash=replayHash,wire=sha(P/'wire.bin'),payload=sha(P/'board.bin'),changedSiteErrors=bad)
 proof=[dict(t=x['t'],sensePage=x['page'],startNs=times[x['page']][0],choiceNs=times[x['page']][1],outcomeTxNs=times[x['page']+1][0],endNs=times[x['page']+1][1]) for x in events]
 for name,item in [('audit.json',report),('timing.json',proof)]:
  p=ROOT/name
  if p.exists():need(read(p)==item,'different audit')
  else:T.write(p,item)
 print(report);print('local',[(e['t'],e['act'],e['prediction'],e['y'],e['edge']) for e in loc[:10]])
 print('first',[(x['t'],x['act'],x['p'],x['to'],x['gain'],x['edge'],x['explore']) for x in events[:10]])
if __name__=='__main__':inspect()
