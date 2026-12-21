"""Development only. Same unmodified L01 arithmetic, synthetic weather start."""
from pathlib import Path
import sys,json
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R.parent))
import habitat as H

def mark(p,ready,variant):
 a,b,c,d=H.frames(H.OBJECTS[p],ready)
 if variant==0:return (a,b,c,0x2184)
 if variant==1:return (a,b<<2,c,d)
 return (0x1248,b,c,d)

def pilot(v):
 s=H.read(H.ROOT/'speed120_01/end.json');s['weather']=39877
 def inspect():
  base=H.probe(s)['correct'];sig={}
  for p in (2,5):
   sig[p]=[''.join('1' if x>0 else '0' if x<0 else '?' for x in H.predict(s,mark(p,k,v))[1]) for k in (True,False)]
  return [sum(base),sig]
 out=[inspect()];n=0;act=0
 for tick in range(2048):
  p=s['pos'];a=s['reserve'];wind=s['weather'];d=s['demand'];ready=s['stock'][p]==0
  lit=p in (2,5) and ready and wind&16!=0
  x=(mark(p,ready,v) if lit else H.frames(H.OBJECTS[p],ready)) if a else (0,)*4
  h,scores,_,e=H.predict(s,x);gain=0;stock=False
  if h&16:gain=6
  else:
   m=h&1;obs=m^H.polarity(p,True)^int(lit and (tick<1024 or p!=5));act+=lit
   if scores[m]*(2*obs-1)<32768:
    w=H.matrix(s);H.U.update(w,e,m,obs);s['w']=w.ravel().tolist();n+=1
   if obs==d:
    s['demand']^=1
    if ready:gain=8 if lit else 4;stock=True
   s['pos']=min(7,max(0,p+2*m-1+(-1,1,0,0)[wind&3]))
  s['stock']=[max(k-1,0) for k in s['stock']]
  if stock:s['stock'][p]=12
  s['reserve']=min(24,max(0,a-1)-(0 if h&16 else 3)+gain);s['rng']=H.E.next_rng(s['rng']);s['weather']=(wind>>1)^(0xb400 if wind&1 else 0)
  if tick%512==511:out.append(inspect())
 return [act,n,out]
if __name__=='__main__':
 z=[pilot(v) for v in range(3)];print(z);H.T.write(R/'development.json',z)
