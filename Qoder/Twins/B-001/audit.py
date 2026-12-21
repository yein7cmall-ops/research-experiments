"""Verify B-001 receipts offline. No access to the FPGA or programming tools."""
from pathlib import Path
import json,hashlib,struct,sys,binascii,csv
from functools import reduce
from operator import xor
import protocol as P
from protocol import need

def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def crc(b):return int.from_bytes(b[-2:],'little')==binascii.crc_hqx(b[:-2],65535)
def identity(frame):
 x,y=map(bytes.fromhex,frame)
 need(len(x)==16 and len(y)==27 and x[:2]==b'\x69\x96' and y[:7]==b'\xa5\x5aBGRW2' and y[7:10]==x[2:4]+x[-1:] and reduce(xor,x)==reduce(xor,y[2:])==0,'original checksum')
 answer=y[10:26];off={19:7,20:4}.get(x[2]);
 if off is not None:answer=answer[:off]+answer[off+2:]
 return (x[2],x[4:15],answer)
def audit(d):
 r=read(d/'receipt.json');need(r['ok'] and r['restored'] and r['pages']==62 and r['verified']==2151,'unsuccessful receipt')
 for f,v in r['files'].items():need(sha(d/f)==v,'changed file '+f)
 b=d.parent;build=read(b/'build_receipt.json');need(sha(b/'build_receipt.json')==r['build'],'build drift')
 for f,v in {**build['inputs'],**build['rtl']}.items():need(sha(b/f)==v,'snapshot file differs '+f)
 release=b/Path(build['release']).name;load=read(d/'load.json');restore=read(d/'recovered.json');old=restore['receipt']
 for rec in [load,old]:need(rec['done'] and rec['id']==['0x603899']*3 and rec['bytes']==9188552,'part check')
 need(load['sbit']==build['bit']==sha(release/'twin_b.sbit') and load['svf']==build['svf']==sha(release/'growth.svf'),'image mismatch')
 need(old['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b','wrong return image')
 before=read(d/'before.json')['frames'][1:];after=restore['frames'][-2151:];need(len(before)==2151 and list(map(identity,before))==list(map(identity,after)),'original BGRW2 changed')
 need(r['beforeSweeps']<=restore['target']<=r['afterSweeps'],'age rollback')
 meta=[];pages={};pauses=[];sequence=None;start=None;last=None;raw=bytearray()
 with (d/'wire.bin').open('rb') as f:
  def command(data):
   nonlocal sequence,start,last
   t,t1,n,k=struct.unpack('<QQHH',f.read(20));x=f.read(n);y=f.read(k);s=int.from_bytes(x[3:5],'little')
   need((sequence is None or sequence+1==s) and t1>=t and (not last or t>=last),'sequence/timestamp mismatch')
   last=t1;start=start or t;sequence=s
   need(x[:3]==(b'CX3' if data else b'CX?') and x[5:-2]==data and n==len(data)+7 and len(y)==k==(775 if data else 7) and y[:5]==b'CY'+x[2:5] and crc(x) and crc(y),'protocol mismatch')
   return y[5:-2],t,t1
  for _ in range(3):command(b'')
  for subject,key,op,payload,src in P.commands():
   if key=='main':pages={}
   if src in (2,3):payload=pages['mid' if src==2 else 'final'][:24]
   prev=last;result,t,t1=command(P.tx(op,payload));raw.extend(result);pages[key]=result
   if key=='pausedRead':pauses.append((t-prev)/1e9)
   meta.append((subject,key,op,t,t1))
  command(b'');need(f.read()==b'','trailing frames')
 need(min(pauses)>=1 and len(pauses)==2,'pause not established')
 need(bytes(raw)==(d/'board.bin').read_bytes()==P.unpack_hex(b/'sim.hex'),'not the same observed fields')
 z=P.score(raw);need(z==read(d/'summary.json'),'score mismatch')
 # Check the action race independently, not just the drive arithmetic.
 table=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16]
 for name,pages in P.unpack(raw).items():
  for k,end in [('mid','mid'),('state','final')]:need((d/name/(k+'.bin')).read_bytes()==pages[end][:24],'missing state')
  entries=list(csv.DictReader((d/name/'trace.csv').open(encoding='utf-8-sig')));need(len(entries)==9*256,'trace length')
  rng=P.PLAN[name]['rng'];states=[]
  for t in range(256):
   states.append(rng);rng=((rng<<1)&65535)|((rng>>15^rng>>13^rng>>12^rng>>10)&1)
  for row in entries:
   t=int(row['t']);a,b=(table[int(row['drive'+str(j)])] for j in (0,1))
   expected=(states[t]>>6)&1 if a==b or int(row['explore']) else int(b<a)
   need(int(row['action'])==expected,('choice mismatch',name,t))
  need(z[name]['end']['age']==256,'wrong age')
  print(name,'gates',z[name]['gates'],'first differences',z[name]['firstActionDiff'])
  for k in ('main','hold','cut0','cut2','noGoal','frozen','stable'):
   x=z[name]['measures'][k];print(k,[x[m]['met'] for m in ('pre64','switch16','post64')],x['post128']['perCue'][0],x['all']['requestStarts'],x['all']['requestsMet'])
 return dict(physical=True,uartFrames=len(meta)+4,sessionSeconds=(last-start)/1e9,silentSeconds=pauses,crcAndSequences=True,oldRegistersCompared=len(before),startSweep=r['beforeSweeps'],endSweep=r['afterSweeps'],wire=sha(d/'wire.bin'),resultSHA=sha(d/'board.bin'),mainSteps=256,otherSeedSteps=256,traceEquality=True,hiddenPowerCycleTested=False)
if __name__=='__main__':
 d=Path(sys.argv[1]).resolve();out=audit(d);print(out)
 path=d/'checked.json'
 if not path.exists():
  with path.open('x') as f:json.dump(out,f,indent=2)
 else:need(read(path)==out,'audit changed')
