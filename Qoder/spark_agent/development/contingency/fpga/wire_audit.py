"""Offline receipt audit. Never opens serial/JTAG. Rebuilds observations, memory and metrics solely from wire data."""
from pathlib import Path
import json,struct,binascii,hashlib,statistics,math,sys
from collections import Counter
R=Path(__file__).resolve().parent
D=R/'physical'
sha=lambda b:hashlib.sha256(b).hexdigest()
def check(x,why):
 if not x: raise ValueError(why)
def load(k):return json.loads((D/k).read_bytes())
def crc(p):return int.from_bytes(p[-2:],'little')==binascii.crc_hqx(p[:-2],65535)
seeds=[811001,821001]+[x+i for x in [811001,821001] for i in range(1,128)]
branches={'main':16,'flat':16,'noGoal':16,'alt0':5,'alt1':13,'fresh':4,'replayOld':6,'replaySame':6,'replayLive':6,'replayTape':6}
class FrameReader:
 def __init__(self,f):self.f=f;self.sn=None;self.t=0;self.first=None;self.n=0
 def read(self,data):
  t,a,b=struct.unpack('<QHH',self.f.read(12));tx=self.f.read(a);rx=self.f.read(b)
  check(t>=self.t and len(tx)==a and len(rx)==b and crc(tx) and crc(rx),'time, size or CRC')
  self.t=t;self.first=self.first or t
  sn=int.from_bytes(tx[3:5],'little');check(self.sn is None or sn==(self.sn+1)%65536,'sequence');self.sn=sn
  sym=b'3' if data else b'?';check(tx[:3]==b'CX'+sym and tx[5:-2]==data and a==len(data)+7 and rx[:5]==b'CY'+tx[2:5] and b==(775 if data else 7),'stimulus or reply tag')
  self.n+=1;return rx[5:-2]

def per_seed(f,seed,src):
 k=(seed-811001 if seed<821001 else seed-821001+128)*52734
 first=k;buf=bytearray();old=[];out={};tail={};goals=[];trace={}
 for name,pages in branches.items():
  seen=[set() for _ in range(3)];held=[None]*3
  vals=[];sub=[];tail[name]=[];trace[name]=[]
  for page in range(pages):
   data=src[k:k+561];k+=561;flags=data[0];live=(flags>>3)&3;env=data[1:33]
   check(flags&1==int(page==0) and (flags>>1&3)==(1 if name=='flat' else 2 if name=='noGoal' else 0),'reset or ablation')
   check(bool(flags&64)==(name=='replayOld' and page>=4) and bool(flags&32)==(name in ('replaySame','replayTape') and page>=4),'replay flags')
   ans=f.read(data);buf.extend(ans);trace[name].append(ans);hits=0
   if page%4==0 and name=='main':sub.append(Counter())
   for i in range(128):
    t=128*page+i;v,y,mask,bits,gain,flip=ans[6*i:6*i+6];a=v&3;m=(v>>2)&15;trial=v>>6
    check(a<3 and gain<=112 and flip<16 and (trial==1 or flip==0),'illegal output')
    q=int.from_bytes(data[33+i*4:37+i*4],'little');noise=data[545+i//8]>>(i%8)&1
    if flags&64:old.append(m)
    physical=old[128*(flags>>7)+i] if flags&32 else m
    check(y==env[2*(physical if a==live else q>>28)+noise],'observation not from actual movement')
    hits+=int(a==live)
    if name=='main':
     z=sub[-1];z['contacts']+=1;z['liveVisits']+=int(a==live)
    if trial:
     check(name!='noGoal' and mask.bit_count()==2 and (bits&~mask)==0,'malformed goal')
     if trial==1:
      check(held[a] is None and all(x&mask!=bits for x in seen[a]),'repeated goal')
      check(all(any(((x^bits)>>bit&1)==0 for x in seen[a]) for bit in range(8) if mask>>bit&1),'missing ingredient')
      if name=='main':
       prefix='live' if a==live else 'auto';z[prefix+'Plans']+=1;z[prefix+'Hits']+=int(y&mask==bits)
       if a==live:
        z['masked']+=int(env[2*(q>>24&15)+noise]&mask==bits);z['flipped']+=int(env[2*flip+noise]&mask==bits)
        z['uniformNumerator']+=sum(int(env[2*mm+noise]&mask==bits) for mm in range(16))
     else:check(held[a]==(mask,bits,trial),'lost pending goal')
     held[a]=None if trial==3 or y&mask==bits else (mask,bits,trial+1)
    else:check(held[a] is None and mask==bits==0 and m==q>>24&15,'invalid exploratory action')
    seen[a].add(y)
   tail[name].append(hits/128)
  if name=='main':goals=sub
 check(buf==(D/f'{seed}.bin').read_bytes() and k-first==52734,'lost frame')
 check(trace['replaySame']==trace['replayOld'] and trace['alt1'][:8]==trace['main'][:8],'mismatched replay')
 for b in ('replaySame','replayOld','replayTape','replayLive'):check(trace[b][:4]==trace['main'][:4],'different replay origin')
 return dict(seed=seed,goals=goals,tail=tail,sha=sha(buf))

def main():
 src=(R/'stimuli.bin').read_bytes();check(sha(src)=='ef157b1b5c0e8fdde0bc0fb0f7cab44d03df0142c590c0e885612f0e4899da54','world changed')
 for k,h in load('pins.json').items():check(sha((R/k).read_bytes())==h,'input changed '+k)
 for k in seeds[:2]:
  z=load(f'pilot_{k}.json');check(z['ok'] and z['recordsMatch'] and z['steps']==12032 and not z['differences'],'pilot missing')
 receipt=load('load.json');bundle=R/('release_'+receipt['sbit'][:10]);manifest=json.loads((bundle/'manifest.json').read_bytes())
 check(receipt['sbit']==manifest['bit']==sha((bundle/'twin_b.sbit').read_bytes()) and receipt['svf']==manifest['svf']==sha((bundle/'growth.svf').read_bytes()) and receipt['done'] and receipt['id']==['0x603899']*3,'bad load')
 check(all(sha((R/k).read_bytes())==v for k,v in manifest['sources'].items()),'different RTL')
 with (D/'wire.bin').open('rb') as raw:
  f=FrameReader(raw)
  for _ in range(3):f.read(b'')
  rows=[per_seed(f,s,src) for s in seeds];f.read(b'');check(not raw.read(1),'extra records')
 groups=[]
 for start in (811001,821001):
  subset=[r for r in rows if start<=r['seed']<start+128];check(len(subset)==128,'incomplete cohort')
  stages=[]
  for i in range(4):
   c=sum((x['goals'][i] for x in subset),Counter());c.update({})
   record=dict(c);record.update({name:statistics.mean(r['tail'][name][4*i+3] for r in subset) for name in ('main','flat','noGoal')});stages.append(record)
  groups.append(dict(start=start,stages=stages,**{b:statistics.mean(r['tail'][b][-1] for r in subset) for b in ['replayLive','replayTape']}))
 data=dict(source='physical CX3 COM13 wire audit, no hidden-state substitution',wireSHA=sha((D/'wire.bin').read_bytes()),n=len(rows),frames=f.n,wireSeconds=(f.t-f.first)/1e9,groups=groups,main=len(rows)*2048,all=len(rows)*12032)
 print(json.dumps(data,indent=1));p=D/'wire_audit.json';data['rows']=rows
 if p.exists():check(load(p.name)==data,'wire audit changed')
 else:
  with p.open('x') as o:json.dump(data,o)
if __name__=='__main__':main()
