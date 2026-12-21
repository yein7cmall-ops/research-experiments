"""Host supplies only the environment and intervention schedule; never actions."""
import sys,json,struct,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent;B=ROOT.parent
sys.path.insert(0,str(B))
import protocol as base
from protocol import need
PLAN=json.loads((ROOT/'plan.json').read_bytes());OLD=B/'runs/first/board_20261220_210833_673431'
NAMES=['stable','volatile','rich'];NEW,PUT,GET,RUN,TAIL=range(176,181);MAG=b'B002'
# B002 is the wire-format revision of B-001, not an individual name.
S=PLAN['seeds'];need(len(S)==4 and len({s[0] for s in S})==4,'sample limit')
def go(w,kind=0,full=False,change=0,t=65535):
 return MAG+struct.pack('<BBH',kind+8*change+32*int(full),w+48,t)
def jobs():
 # All four identity gates have to finish before starting the first branch.
 for i,(id,seed,w) in enumerate(S):
  b=1+i;m=5+i
  def gate(key,op,data=MAG,src=0,dst=0):return (id,key,op,data,src,dst)
  yield gate('birth',NEW,MAG+struct.pack('<HH',id,seed),dst=b)
  yield gate('direct',RUN,go(w,full=True));yield gate('tail',TAIL);yield gate('direct_end',GET)
  yield gate('copy_birth',PUT,src=b);yield gate('split',RUN,go(w));yield gate('middle',GET,dst=m)
  yield gate('continued',RUN,go(w));yield gate('split_end',GET);yield gate('reload',PUT,src=m)
  yield gate('resumed',RUN,go(w));yield gate('resumed_end',GET)
 for i,(id,seed,w) in enumerate(S):
  for j,name in enumerate(NAMES,1):
   for repeat in ['a','b']:
    prefix=name+'_'+repeat
    yield id,prefix+'_origin',PUT,MAG,1+i,0
    yield id,prefix+'_grow',RUN,go(w,j),0,0
    yield id,prefix+'_test',RUN,go(w,4),0,0
    yield id,prefix+'_end',GET,MAG,0,0
 for i,(id,seed,w) in enumerate(S):
  for env,which,at in [(0,'posthoc',136),(0,'matched',11),(5,'contingent',11)]:
   for mode,name in enumerate(['base','flip','skip']):
    if env==0 and mode==0:continue # same uninterrupted control already recorded
    prefix=which+'_'+name
    yield id,prefix+'_origin',PUT,MAG,1+i,0
    yield id,prefix+'_run',RUN,go(w,env,True,mode,at),0,0
    yield id,prefix+'_tail',TAIL,MAG,0,0
    yield id,prefix+'_end',GET,MAG,0,0
J=list(jobs());need(len(J)==256,'page budget')
TOTAL=sum(128*(1+bool(p[4]&32)) for _,_,op,p,_,_ in J if op==RUN);need(TOTAL<=16384,'decision budget')
def vectors(d):
 with (d/'commands.in').open('x') as f:
  for id,k,op,p,src,dst in J: print(f'{op:02x}',p.ljust(32,b'\0')[::-1].hex(),src,dst,file=f)
def sim(d):
 a=b''.join(bytes.fromhex(x)[::-1] for x in (d/'sim.hex').read_text().splitlines());need(len(a)==768*len(J),'RTL size');return a
def snap(z):
 need(len(z)==768 and z[:4]==MAG and not any(z[30:]) and z[29]==130,'snapshot tag')
 id,rng,age,seed=status=struct.unpack_from('<HHHH',z,4);v=z[12]
 need(v<64 and id and rng and seed,'snapshot fields')
 w=[((z[13+j//2]>>(4*(j%2))&15)^8)-8 for j in range(32)];need(max(map(abs,w))<=6,'weight overflow')
 return dict(id=id,rng=rng,age=age,seed=seed,demand=v&1,pending=v>>1&1,miss=v>>2&1,seen=v>>3&3,prev=v>>5&1,w=w)
def group(blob):
 need(len(blob)%768==0,'partial reply');out={id:{} for id,_,_ in S}
 for n,(id,k,*_) in enumerate(J[:len(blob)//768]):out[id][k]=blob[n*768:n*768+768]
 return out

def gates(blob):
 need(len(blob)>=48*768,'need all gates')
 prior=base.unpack((OLD/'board.bin').read_bytes());summary={}
 for i, (id,seed,w) in enumerate(S):
  d=group(blob)[id];birth=snap(d['birth']);mid=snap(d['middle']);end=snap(d['direct_end'])
  need(birth==dict(id=id,seed=seed,rng=seed,age=0,demand=0,pending=0,miss=0,seen=0,prev=0,w=[0]*32),'unexpected birth')
  need(mid['age']==128 and mid['id']==id and end['age']==256 and end['id']==id and end!=mid,'mid/end')
  for a,b in [('birth','copy_birth'),('middle','reload'),('direct','split'),('tail','continued'),('tail','resumed'),('direct_end','split_end'),('direct_end','resumed_end')]:need(d[a]==d[b],(id,a,b))
  if i<2:
   ref=prior[['initial','heldout'][i]]
   need(d['direct']+d['tail']==ref['main']+ref['tail'],'first version history changed')
  summary[id]=dict(birthHex=d['birth'][:30].hex(),midHex=d['middle'][:30].hex(),endHex=d['direct_end'][:30].hex(),oldMainMatched=True if i<2 else None)
 return summary

def verify(blob):
 need(len(blob)==len(J)*768,'incomplete study');answer=gates(blob);g=group(blob)
 for id,x in g.items():
  for k,v in x.items():
   if k.endswith('_origin'):need(v==x['birth'],(id,k,'different birth'))
   if k.endswith('_end'):need(snap(v)['age']==256 and snap(v)['id']==id,(id,k,'incorrect endpoint'))
  for n in NAMES:
   for term in ('grow','test','end'):need(x[n+'_a_'+term]==x[n+'_b_'+term],(id,n,term,'replay mismatch'))
  for tag,at in [('posthoc',136),('matched',11),('contingent',11)]:
   data=lambda a:x[tag+'_'+a+'_run']+x[tag+'_'+a+'_tail']
   baseline=data('base') if tag=='contingent' else x['direct']+x['tail']
   for arm in ('skip','flip'):
    cur=data(arm);i=at*6;need(cur[:i]==baseline[:i] and cur[i]&31==baseline[i]&31,'changed pre-treatment')
    need([j for j in range(256) if cur[6*j+5]>>7]==([at] if arm=='skip' else []) and [j for j in range(256) if cur[6*j+4]>>7]==([at] if arm=='flip' else []),'intervention count')
    need(((cur[i]^baseline[i])>>5&1)==(arm=='flip'),'mixed treatment')
  if id in (1001,1002):
   old=base.unpack((OLD/'board.bin').read_bytes())['initial' if id==1001 else 'heldout'];need(x['posthoc_skip_tail']==old['skip136'],'historical skip mismatch')
 return answer
