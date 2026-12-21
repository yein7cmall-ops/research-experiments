"""Offline cross-check of a quick hardware receipt; no agents, simulation or device calls."""
import sys, json, struct, hashlib, binascii
from pathlib import Path
from statistics import mean

def require(ok,msg):
 if not ok:raise ValueError(msg)
def load(p):return json.loads(p.read_bytes())
def crc(p):return binascii.crc_hqx(p[:-2],65535)==int.from_bytes(p[-2:],'little')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def audit(d):
 r=load(d/'receipt.json');require(r['ok'] and r['mode']=='board' and r['passed']==[811001,821001],'not a completed two-seed test')
 for k,h in {**r['files'],**r['rtl']}.items():require(sha(d/k)==h,'file drift '+k)
 folder=Path(r['release']);m=load(folder/'manifest.json');new=load(d/'load.json');after=load(d/'recovered.json');old=after['receipt']
 require(m['sources']==r['rtl'] and sha(folder/'twin_b.sbit')==r['bit']==new['sbit']==m['bit'] and sha(folder/'growth.svf')==r['svf']==new['svf']==m['svf'],'image chain')
 require(old['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b' and all(k['done'] and k['id']==['0x603899']*3 and k['bytes']==9188552 for k in (old,new)),'hardware receipts')
 before=load(d/'before.json')['frames'][1:];restored=after['frames'][-2151:];require(len(before)==len(restored)==r['verified']==2151,'scan size')
 def fields(frame):
  tx,rx=map(bytes.fromhex,frame);require(rx[:7]==b'\xa5\x5aBGRW2' and rx[7:10]==tx[2:4]+tx[-1:],'BGRW2 frame')
  a=rx[10:26];op=tx[2];i={19:7,20:4}.get(op)
  return tx[2],tx[4:-1],a if i is None else a[:i]+a[i+2:]
 require(list(map(fields,before))==list(map(fields,restored)),'changed state')
 summary={'verified':len(before),'from':r['startSweeps'],'to':r['restoredSweeps'],'samples':[]}
 with (d/'wire.bin').open('rb') as f:
  sn=None;stamps=[]
  def frame(body):
   nonlocal sn
   t,n,k=struct.unpack('<QHH',f.read(12));tx=f.read(n);rx=f.read(k);stamps.append(t)
   seq=int.from_bytes(tx[3:5],'little');tag=(b'3' if body else b'?')+tx[3:5]
   require(sn is None or sn+1==seq,'serial sequence');sn=seq
   require(crc(tx) and crc(rx) and tx[:-2]==b'CX'+tag+body and rx[:5]==b'CY'+tag and k==(775 if body else 7),'CRC/tag')
   return rx[5:-2]
  for _ in range(3):frame(b'')
  for seed in r['passed']:
   data=(d/f'{seed}.in').read_bytes();require(len(data)==561*94,'wrong page count')
   raw=b''.join(frame(data[p:p+561]) for p in range(0,len(data),561));require(raw==(d/f'{seed}.board').read_bytes()==(d/f'{seed}.rtl').read_bytes(),'RTL drift')
   stages=[]
   for i in range(4):
    p=i*512;live=(data[4*i*561]>>3)&3
    measures=[raw[6*j]&3==live for j in range(p,p+512)]
    tries=[j for j in range(p,p+512) if raw[6*j]>>6==1 and measures[j-p]]
    stages.append(dict(live=live,late=sum(measures[-128:]),plans=len(tries),hit=sum((raw[6*j+1]&raw[6*j+2])==raw[6*j+3] for j in tries)))
   summary['samples'].append(dict(seed=seed,stages=stages,steps=len(raw)//6,mismatch=0))
  frame(b'');require(not f.read(1) and len(stamps)==192,'extra frames');summary['frames']=len(stamps)
 if r.get('planned'):
  import resident as S
  inputs=[(d/f'{s}.in').read_bytes() for s in S.SEEDS]
  commands=load(d/'executed.json');locked=load(d/'planned.json')
  require(commands[:r['planned']]==locked and len(locked)==r['planned'],'changed planned commands')
  groups=[]
  for cmd in commands:
   line=('new '+str(cmd['seed']) if not cmd['start'] else 'more')+' '+str(cmd['count'])
   group=S.parse(line+' '+ ' '.join(k+'='+str(cmd[k]) for k in S.FIELDS),groups)
   require((group.seed,group.start)==(cmd['seed'],cmd['start']),'broken continuation')
   groups.append(group)
  with (d/'resident.bin').open('rb') as f:
   raw=b''.join(frame(body) for body in S.packets(groups,inputs))
   require(not f.read(1),'extra resident frames')
  expected=(d/('live.rtl' if len(groups)>r['planned'] else 'resident.rtl')).read_bytes()
  require(raw==expected==(d/'resident.board').read_bytes(),'resident vs RTL')
  require(raw.startswith((d/'resident.rtl').read_bytes()),'planned responses changed')
  rows=S.verify(groups,inputs,raw,b''.join((d/f'{s}.board').read_bytes() for s in S.SEEDS))
  require(len(rows)==len(r['blocks']) and all(all(measured[k]==v for k,v in row.items()) for measured,row in zip(r['blocks'],rows)),'resident measurements')
  require(sum(x['steps'] for x in rows)==r['residentVerified'],'resident count')
  summary['resident']=dict(groups=len(rows),steps=r['residentVerified'],frames=len(stamps)-192,continued=sum(x['mode']=='more' for x in rows),wireSHA=sha(d/'resident.bin'))
 summary['seconds']=r['seconds'];summary['wall']=r['wallSeconds'];summary['wireSHA']=sha(d/'wire.bin');print(json.dumps(summary,indent=1));return summary
if __name__=='__main__':
 d=Path(sys.argv[1]);s=audit(d);p=d/'checked.json'
 if p.exists():require(load(p)==s,'audit drift')
 else:
  with p.open('x') as out:json.dump(s,out,indent=2)
