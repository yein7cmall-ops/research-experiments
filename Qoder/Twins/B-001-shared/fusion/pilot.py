import sys,json,numpy as np
from pathlib import Path
F=Path(__file__).resolve().parent;sys.path.insert(0,str(F.parent))
import select_test as A, evaluate as E

def trace(x,adapt):
 h=np.zeros(16,dtype=int);v=np.zeros((16,16),dtype=int);gain=8 if adapt else 2
 for u in x:
  z=np.array([4*(u>>j&1)-1 for j in range(16)])
  v+=gain*np.outer(z,h);h+=z
  if adapt:gain//=2
 return v

def test(c,adapt,read):
 r=c['rng'];w=np.zeros((16,16),dtype=int);p=w.copy();ans=[];a=[]
 for k,e in enumerate(c['train']+c['test']):
  v=trace(e['x'],adapt);d=np.array([(-1)**j for j in range(16)])
  b=v.T if read=='transpose' else v*np.outer(d,d)
  if read=='shared':scores=[int(np.sum(v*(w+s*2*p))) for s in (1,-1)]
  else:scores=[int(np.sum(x*w)) for x in (v,b)]
  if e['side']:scores.reverse()
  cur=[E.clamp(20+(2*e['d']-1)*E.sign(x)*((abs(x)+8191)//8192),4,38) for x in scores];m=E.decision(cur,r)
  if k<96:
   y=2*(m^e['polarity'])-1;phase=m^e['side'];a.append(m)
   if read=='shared':w+=y*v;p+=y*(1-2*phase)*v
   else:w+=y*(b if phase else v)
   r=E.next_rng(r)
  else:ans.append(dict(motor=m,scores=scores,**E.result(e,m,scores)))
 return A.score(c['test'],ans)[0]|dict(actions1=sum(a))
if __name__=='__main__':
 out={}
 for read in ['transpose','phase','shared']:
  for adapt in [0,1]:
   rows=[test(A.world(i,h),adapt,read) for i in range(4) for h in (0,1)]
   out[read+str(adapt)]=rows;print(read,adapt,[[x['groups'] for x in rows],sum(x['predictions'] for x in rows),sum(x['choices'] for x in rows)])
 with (F/'development.json').open('x') as f:json.dump(out,f,indent=1)
