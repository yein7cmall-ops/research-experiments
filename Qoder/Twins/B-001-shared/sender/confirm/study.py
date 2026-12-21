"""S02 schedule, independent per-word verifier and controls. Never opens a device."""
import sys,struct,random,json
from pathlib import Path
from itertools import product
from collections import Counter,defaultdict
import numpy as np
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT.parent))
import select_test as A,schedule as S,evaluate as E,third as T
from schedule import NEW,SENSE,RESULT,CANCEL,SAVE,RESTORE,encode,need,B,sha
need(sha(ROOT.parent/'fusion/plan.json')=='2df58f1fbc01b5b6818a8e3b90151754d1f27c5b86c43a3969e7b62f972b3d89','parent plan drift')
need(sha(ROOT/'plan.json')=='6369c84cde79d3108d38c1a4ced04f41e3f030ac6c4116731ee4bbd1311d3447','plan drift')
need(sha(S.ROOT/'select_test.py')=='654a15bb413fdbc7825db548f1d0c4c9102a120a69cd0f379800666f2038eb7f' and sha(S.ROOT/'evaluate.py')=='347ea72f5efd31aa37a7cef1c4322fa27c855cea7f194909f11516f201dd6786','baseline drift')

def world(i,h):
 seed=7101+i;rev=(0,1,1,0)[i%4];side=i%4//2;r=random.Random(seed);wire=r.sample(range(16),16)
 code=lambda cells:sum(1<<wire[j] for j in cells)
 rows=[code(range(4*j,4*j+4)) for j in range(4)];cols=[code(range(j,16,4)) for j in range(4)];ends=[code(4*j+(j+k)%4 for j in range(4)) for k in range(2)]
 def items(hold):
  for c,d,b,z in product(range(4),range(2),range(2),range(2)):
   g=(c&1)^h;pol=(z if g else b)^(c>>1)^rev^side
   yield dict(x=(rows[c],cols[b],cols[z+2],ends[(c>>1)^(c&1)^hold]),d=d,side=side,polarity=pol,g=g,c=c,b=b,z=z)
 rng=r.randint(1,65535);seen=list(items(0));test=list(items(1));train=[]
 swap=[dict(e,x=(e['x'][0],e['x'][2],e['x'][1],e['x'][3])) for e in test]
 for _ in range(3):v=seen[:];r.shuffle(v);train+=v
 need(len({e['x'] for e in seen+test+swap})==48,'overlap')
 for q in [seen,test,swap]:
  for t in range(4):
   k=defaultdict(Counter)
   for e in q:k[e['x'][t],e['d']][e['d']^e['polarity']]+=1
   need(all(x[1]==x[0]>0 for x in k.values()),'shortcut')
 return dict(seed=seed,h=h,layout=side,rev=rev,rng=rng,seen=seen,train=train,test=test,swap=swap,position=swap,fresh=test)

def schedule(c):
 def ask(tag,seq):
  for k,e in enumerate(seq):
   mode=e['d']+2*e['side']+4*(tag=='linear')
   yield SENSE,struct.pack('<5HB',*e['x'],0,mode),0,(tag,k)
   yield CANCEL,b'',0,(tag,k)
 for freeze in [0,1]:
  arm='ice' if freeze else 'train';yield NEW,struct.pack('<H',c['rng']),0,(arm,-1)
  if not freeze:yield from ask('birth',c['test'])
  for k,e in enumerate(c['train']):
   yield SENSE,struct.pack('<5HB',*e['x'],0,e['d']+2*e['side']),0,(arm,k)
   yield RESULT,bytes([freeze*2]),e['polarity'],(arm,k)
   if not freeze and k==31:yield from ask('step32',c['test'])
  if freeze:yield from ask('frozen',c['test'])
  else:
   yield SAVE,b'',0,('save',0)
   for tag in ['hold','seen','swap','linear']:yield from ask(tag,c.get(tag,c['test']))
   yield 215,b'',0,('wipe',0);yield RESTORE,b'',0,('restore',0);yield from ask('repeat',c['test'][:1])
CASES=[world(i,h) for i in range(8) for h in (0,1)]
PAGES=len(list(schedule(CASES[0])));J=[(i,c,*line) for i,c in enumerate(CASES) for line in schedule(c)]
need(PAGES==839 and len(J)==16*PAGES,'page budget')
for a,b in zip(CASES[::2],CASES[1::2]):
 need([(op,p) for op,p,_,_ in schedule(a)]==[(op,p) for op,p,_,_ in schedule(b)],'history leakage')

def trace(frames,linear=False,constant=False,receiver=False):
 h=np.zeros(16,dtype=np.int64);v=np.zeros((16,16),dtype=np.int64);gain=4
 for t,u in enumerate(frames):
  z=np.array([4*(u>>j&1)-1 for j in range(16)])
  v+=((8>>t) if receiver else 1)*np.outer(z,np.ones_like(h) if linear else h)
  h+=(1 if receiver else 2 if constant else gain)*z;gain//=2
 return v

def infer(w,v,d,side,r):
 scores=[int(np.sum(w*t)) for t in (v,v.T)]
 if side:scores.reverse()
 drive=[E.clamp(20+(2*d-1)*E.sign(s)*((abs(s)+8191)//8192),4,38) for s in scores]
 return E.decision(drive,r),scores,drive

def update(w,v,phase,y):
 w+=(2*y-1)*(v.T if phase else v);np.clip(w,-32767,32767,out=w)

def one(c,raw,keep=True):
 need(len(raw)==PAGES*768,'length');records=defaultdict(list);updates=[];pending=None
 for n,(op,p,pol,(tag,k)) in enumerate(schedule(c)):
  page=raw[n*768:n*768+768];head=E.get(page[:6]);header=0x530000000000|op;extra=bytes(18)
  if op==NEW:w=np.zeros((16,16),dtype=np.int64);age=0;r=c['rng'];pending=None
  elif op==SAVE:snap=(w.copy(),age,r)
  elif op==215:w=np.zeros_like(w);age=0;r=1
  elif op==RESTORE:w,age,r=snap
  elif op==SENSE:
   need(pending is None and pol==0,'feedback isolation');*x,mask,mode=struct.unpack('<5HB',p)
   v=trace(x,mode&4);m,scores,dr=infer(w,v,mode&1,mode>>1&1,r);header=0x530000000000|m|((mode&3)<<1)|(int(r>>7&7==0)<<3)
   extra=b''.join(struct.pack('<iH',x,0) for x in scores)+(dr[0]+64*dr[1]+4096*E.lat[dr[0]]+1048576*E.lat[dr[1]]).to_bytes(6,'little')
   need(header==head and page[12:30]==extra,('decision',n,tag,head,header,scores,dr,page[12:30].hex()))
   # Derive the actual scored choice/values from the returned page, never from the model.
   actual=head&1;vals=[int.from_bytes(page[i:i+4],'little',signed=True) for i in (12,18)]
   e=c['train' if tag in ('train','ice') else tag if tag in ('seen','swap') else 'test'][k]
   pending=(v,actual,mode>>1&1);records[tag].append(dict(page=n,motor=actual,scores=vals,explore=(head>>3)&1,**E.result(e,actual,vals)))
   if tag=='hold' and k==0:first=page
   if tag=='repeat':need(page==first,'restore mismatch')
  elif op==CANCEL:need(pending is not None,'cancel');pending=None
  elif op==RESULT:
   v,m,side=pending;pending=None;y=m^pol;header=0x530000000000|m|(y<<1)|(p[0]<<1)
   if not p[0]:
    before=int(w[0,1]);update(w,v,m^side,y);updates.append([k,m,y,before,int(w[0,1])])
   age+=1;r=E.next_rng(r)
  need(head==header and struct.unpack('<HHBB',page[6:12])==(r,age,op,82) and page[12:30]==extra,'header '+str(n))
  need(w.astype('<i2').tobytes()==page[30:542] and not any(page[542:]),('weights',n,tag))
 metrics={};good={}
 for tag in ('birth','step32','hold','seen','swap','linear','frozen'):
  metrics[tag],good[tag]=A.score(c.get(tag,c['test']),records[tag])
 return dict(seed=c['seed'],h=c['h'],metrics=metrics,good=good,records=records,updates=updates,actions1=sum(x['motor'] for x in records['train']))

def baseline(c):
 base={}
 for name,ticks in [('C',[0]),('B',[1]),('Z',[2]),('J',[3]),('CBZ',[0,1,2])]:
  b=E.simple(c,lambda e:tuple(e['x'][j] for j in ticks));base[name]=A.score(c['test'],b['test'])[0]
  if name=='CBZ':base['CBZswap']=A.score(c['swap'],b['position'])[0]
 base['S01']=A.run(c,None)['metrics']['hold']
 for label in ('flat','additive','S02','relearn'):
  r=c['rng'];w=np.zeros((16,16),dtype=np.int64)
  for block in ([c,CASES[2*(c['seed']-7101)+(1-c['h'])]] if label=='relearn' else [c]):
   ans=[]
   for i,e in enumerate(block['train']+block['test']):
    v=trace(e['x'],label=='additive',label=='flat',label=='S02');m,s,_=infer(w,v,e['d'],e['side'],r)
    if i<96:update(w,v,m^e['side'],m^e['polarity']);r=E.next_rng(r)
    else:ans.append(dict(motor=m,scores=s,**E.result(e,m,s)))
   base[label]=A.score(block['test'],ans)[0]
   if label=='relearn' and block is c:
    late=[]
    for e in block['test']:
     a,b,z,j=e['x'];m,s,_=infer(w,trace((j,b,z,a)),e['d'],e['side'],r)
     late.append(dict(motor=m,scores=s,**E.result(e,m,s)))
    base['lateContext']=A.score(block['test'],late)[0]
 return base

def report(raw,source,controls):
 rows=[];tot=defaultdict(Counter);passes={};sets={}
 for i,c in enumerate(CASES):
  row=one(c,raw[768*PAGES*i:768*PAGES*(i+1)]);rows.append(row)
  for tag,z in {**row['metrics'],**controls[i]}.items():tot[tag].update(z)
 for tag in ('hold','swap'):
  def ok(i):
   m=rows[i]['metrics'];z=m[tag];rivals=[m[k] for k in ('birth','frozen','linear')]+[controls[i][k] for k in ['C','B','Z','J','additive']]
   return min(z['strictUseful'],z['strictIrrelevant'])>=3 and z['ZUsefulFlip']>=6 and z['ZIrrelevantFlip']<=2 and z['groups']>max(x['groups'] for x in rivals)
  sets[tag]=[]
  for i in range(0,16,2):
   joint=sum(a*b for a,b in zip(rows[i]['good'][tag],rows[i+1]['good'][tag]));sets[tag].append(dict(seed=CASES[i]['seed'],joint=joint,passed=joint>=6 and ok(i) and ok(i+1)))
  passes[tag]=sum(x['passed'] for x in sets[tag])
 return dict(source=source,offlineOnly=list(controls[0]),passes=passes,sets=sets,totals=tot,rows=rows,pages=len(J),sha=E.short(raw))
