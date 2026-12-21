"""K01. Reference arithmetic, protocol auditor and blind challenge sampler. No device access."""
import sys,random,secrets,json,hashlib,struct,math,time
from pathlib import Path
from collections import Counter
R=Path(__file__).resolve().parent;D=R/'compiled';P=R/'physical'
sys.path.insert(0,str(R.parent/'living/fast'))
import model as guard_model
from model import H,S,T,E,need,sha,read,pack
PLAN='5b0fbb5e6803cd3f2f9aea0d7164e1c112a8f2196186f33eefd3a6264e1cbaba'
need(sha(R/'plan.json')==PLAN,'protocol drift')
TRAIN,EXAM,TALK,CUT,TEST=range(144,149);ARMS=('normal','silent','shuffle');WORDS=128
PAGES=135;PILOT=3

def write(path,value):
 with path.open('xb') as f:f.write(pack(value))
def signed(x,n=8):return (x&((1<<n)-1))-(1<<n if x>>(n-1)&1 else 0)
def weights(word):return [signed(word>>(4*i),4) for i in range(4)]
def fold(v,n):return sum(int(x)<<(n*i) for i,x in enumerate(v))
def rule(m,i):return (m>>i)&1
def answer(m,i,j):return rule(m,i)^rule(m,j)
def rand16():return 1+secrets.randbelow(65535)
def create():
 need(not (R/'assignments.json').exists(),'one draw only');trials=[];seen=set();seeds=set();rng=secrets.SystemRandom()
 for n in range(13):
  # Draw B state and sham mapping independently of the hidden world.
  a,b=rand16(),rand16()
  while a==b or a in seeds or b in seeds:a,b=rand16(),rand16()
  seeds.update([a,b]);route=list(range(12))
  while any(i==x for i,x in enumerate(route)):rng.shuffle(route)
  while True:
   ones=rng.sample(range(6),3)+rng.sample(range(6,12),3)+rng.sample(range(12,16),2);m=sum(1<<i for i in ones)
   if m not in seen:break
  seen.update([m,m^0xfc0,m^65535,m^0xfc0^65535])
  for label,flip in [('base',0),('reverse',0xfc0)]+([('complement',65535)] if n==0 else []):
   trials.append(dict(pair=n,variant=label,teacher=a,listener=b,route=route,mask=m^flip))
 write(R/'assignments.json',trials)

def cases():
 c=read(R/'assignments.json');need(len(c)==27 and len({x['listener'] for x in c})==13,'design')
 for p in range(13):
  rows=[x for x in c if x['pair']==p];a,b=rows[:2];need(dict(a,mask=a['mask']^0xfc0,variant='reverse')==b,'not paired')
  if not p:need(dict(a,mask=a['mask']^65535,variant='complement')==rows[2],'complement')
  need(sorted(a['route'])==list(range(12)) and all(i!=v for i,v in enumerate(a['route'])),'sham mapping')
  need([sum(rule(a['mask'],i) for i in group) for group in [range(6),range(6,12),range(12,16)]]==[3,3,2],'mask imbalance')
 return c

def draw(r=None):
 # NO teacher, training record, assignment, permutation or hidden law argument.
 if r is None:r=secrets.SystemRandom()
 x=list(range(6));y=list(range(6,12));r.shuffle(x);r.shuffle(y);offset=r.sample(range(6),4);q=[]
 for j,k in enumerate(offset):
  for i,l in enumerate(x):
   u,v=l,y[(i+k)%6]
   if r.getrandbits(1):u,v=v,u
   q.append([u,v,j&1])
 r.shuffle(q);valid_questions(q);return q

def valid_questions(q):
 need(len(q)==24 and len({tuple(sorted([i,j])) for i,j,d in q})==24 and all((0<=i<6<=j<12 or 0<=j<6<=i<12) and d in [0,1] for i,j,d in q),'non-heldout')
 need(Counter((x,d) for i,j,d in q for x in (i,j))==Counter({(i,d):2 for i in range(12) for d in [0,1]}),'unequal demand')

def questions(q):return fold([i+(j<<4)+(d<<8) for i,j,d in q],9).to_bytes(27,'little')
def payload(c):return struct.pack('<HHH',c['teacher'],c['listener'],c['mask'])+fold(c['route'],4).to_bytes(6,'little')
def sequence(c,q):return [(TRAIN,payload(c)),(EXAM,b''),(TALK,b''),(CUT,b''),(TEST,questions(q))]
def words(page):
 need(len(page)==768,'page length');return [int.from_bytes(page[i:i+6],'little') for i in range(0,768,6)]
def serial(v):return b''.join(x.to_bytes(6,'little') for x in v)

def snapshot(seed):
 prior=[];r=seed
 for i in range(12):prior.append([1 if r>>j&1 else -1 for j in range(4)]);r=E.next_rng(r)
 return prior,r

def new_state(seed,stream):
 w,r=snapshot(seed)
 for sym in stream:
  if sym!=63:
   x,j=divmod(sym,4);w[x]=[v+(3 if k==j else -1) for k,v in enumerate(w[x])]
  r=E.next_rng(r)
 return w,r

def action(v,d,tie):
 if v==0:return int(tie)
 return int((v>0)==bool(d))

def simulate(c,q):
 # Software oracle for checking RTL, never called to drive a board action.
 a=[[0,0] for _ in range(16)];r=c['teacher'];mask=c['mask'];prior,rb=snapshot(c['listener']);w=[prior]*3;pages=[]
 for stage,op in enumerate(range(TRAIN,TEST+1),1):
  logs=[]
  if op==TRAIN:
   for k in range(96):
    i=k%16;l,h=a[i];m=int(abs(h)<abs(l)) if abs(l)!=abs(h) else r>>6&1;y=m^rule(mask,i)
    logs.append(r<<24|(h&255)<<16|(l&255)<<8|y<<5|m<<4|i);a[i][m]+=2*y-1;r=E.next_rng(r)
  if op==EXAM:
   for k in range(28):
    i=k%16;j=6*(i//6)+(i+1)%6 if i<12 else (i+1)%16;pair=int(k>=16);d=i&1
    u,v=a[i] if not pair else [-x*a[j][0] for x in a[i]];m=action(v,d,r>>6&1)
    logs.append((v&255)<<24|(u&255)<<16|m<<10|d<<9|pair<<8|j<<4|i)
  if op==TALK:
   seq=[[],[],[]]
   for i in range(12):
    for j in range(4):
     if a[i]!=a[12+j]:continue
     codes=(4*i+j,63,4*c['route'][i]+j);logs.append(fold(codes,6))
     for arm,x in enumerate(codes):seq[arm].append(x)
   need(len(logs)==24,'no learned pairing');w=[new_state(c['listener'],v)[0] for v in seq];rb=new_state(c['listener'],seq[0])[1]
  if op==CUT:r=0
  if op==TEST:
   for k,(i,j,d) in enumerate(q):
    replies=[]
    for bank in w:
     v=sum(x*y for x,y in zip(bank[i],bank[j]));m=action(v,d,rb>>(k%16)&1);replies.append(m<<8|(v&255))
    logs.append((fold(replies,9)<<9)+i+16*j+256*d)
  slots=24 if stage>=3 else 0
  header=0x4b31<<32|op<<24|stage<<16|slots<<8|4|(3 if stage>=4 else 0)
  matrix=[fold([fold([x&15 for x in bank[i]],4) for bank in w],16) for i in range(12)]
  result=[header,rb+slots*65536+(1<<21)]+matrix+[r,0]+logs
  pages.append(serial(result+[0]*(128-len(result))))
 return pages

def teacher_gate(c,pages):
 # Independent reader: recover the actual choices and ensure no oracle input or double update.
 t,v=map(words,pages[:2]);mask=c['mask'];r=c['teacher'];weights=[[0,0] for _ in range(16)];trained=[]
 for k,e in enumerate(t[16:112]):
  i=e&15;act=e>>4&1;y=e>>5&1;old=[signed(e>>8),signed(e>>16)]
  need(i==k%16 and old==weights[i] and y==act^rule(mask,i) and e>>24==r,'teacher evidence')
  weights[i][act]+=2*y-1;trained.append([i,act,y]);r=E.next_rng(r)
 count=0;answers=[]
 for k,e in enumerate(v[16:44]):
  i=e&15;j=e>>4&15;double=e>>8&1;d=e>>9&1;act=e>>10&1;vals=[signed(e>>16),signed(e>>24)]
  need(i==k%16 and double==(k>=16) and (not double or i//6==j//6) and d==i%2,'teacher exam overlap')
  pol=answer(mask,i,j) if double else rule(mask,i);ok=all(a and (a>0)==(pol^m) for m,a in enumerate(vals)) and act==d^pol
  count+=int(ok);answers.append([i,j if double else None,d,vals,act,ok])
 need(t[1:16]==v[1:16] and t[1]>>16==32,'initial B drift')
 return dict(passed=count==28,score=count,attempts=trained,exam=answers)

def decoded(page):
 a=words(page);return [[weights(x>>(16*k)) for x in a[2:14]] for k in range(3)]

def fence(c,pages):
 a,b,comm,cut=map(words,pages[:4]);need(cut[0]==0x4b3193041807 and cut[1]==comm[1] and not any(cut[14:]),'missing cut proof')
 need(cut[2:14]==comm[2:14] and comm[1]>>16==56,'B state/clock drift')
 snap=decoded(pages[0]);need(snap[0]==snap[1]==snap[2]==snapshot(c['listener'])[0],'different B start')
 logs=[[x>>(6*j)&63 for x in comm[16:40]] for j in range(3)]
 for j,s in enumerate(logs):
  if j==1:need(s==[63]*24,'silent')
  else:need(Counter(x//4 for x in s)==Counter({i:2 for i in range(12)}) and Counter(x%4 for x in s)==Counter({i:6 for i in range(4)}),'marginals')
  w,r=new_state(c['listener'],s);need(w==decoded(pages[3])[j] and r==(cut[1]&65535),'extra change besides messages')
 need(all(y==c['route'][x//4]*4+x%4 for x,y in zip(logs[0],logs[2])),'sham correspondence')
 return logs

def score(c,q,pages):
 valid_questions(q);a=teacher_gate(c,pages);tokens=fence(c,pages);test=words(pages[4]);cut=words(pages[3]);need(test[0]==0x4b3194051807 and test[1:16]==cut[1:16],'answers written back')
 trials=[];totals={}
 for j,name in enumerate(ARMS):
  events=[]
  for k,(x,y,d) in enumerate(q):
   word=test[16+k];need((word&511)==x+16*y+256*d,'prompt');reply=word>>(9*j+9);v=signed(reply);motor=(reply>>8)&1
   pol=answer(c['mask'],x,y);correct=motor==pol^d;pred=v!=0 and (v>0)==(not pol);both=pred and correct
   events.append(dict(choice=int(correct),pred=int(pred),strict=int(both),unknown=int(not v)))
   if not j:trials.append(dict(x=x,y=y,d=d,actual=[pol,1-pol],target=pol^d))
   trials[k][name]=dict(score=[-v,v],motor=motor,**events[-1])
  totals[name]={u:sum(e[u] for e in events) for u in events[0]}
 return dict(pair=c['pair'],variant=c['variant'],teacher=a,initial=decoded(pages[0])[0],tokens=dict(zip(ARMS,tokens)),retained=dict(zip(ARMS,decoded(pages[3]))),questions=trials,counts=totals,clearHeader=hex(cut[0]))

def whole(trials):
 rows=[];need(len(trials)==27,'all repeats')
 for i in range(1,13):
  a,b=[x for x in trials if x['pair']==i];need(a['variant']=='base' and b['variant']=='reverse' and a['initial']==b['initial'],'counterbalance')
  for x,y in zip(a['questions'],b['questions']):
   need([x[k] for k in ['x','y','d','silent']]==[y[k] for k in ['x','y','d','silent']] and x['target']!=y['target'],'non-channel leak')
  sums={k:{m:a['counts'][k][m]+b['counts'][k][m] for m in ('choice','strict','pred','unknown')} for k in ARMS}
  delta={u+'-'+k:sums['normal'][u]-sums[k][u] for k in ARMS[1:] for u in ('choice','strict')}
  good=all(v['teacher']['passed'] and v['counts']['normal']['strict']>=20 for v in [a,b]) and min(delta.values())>=8
  rows.append(dict(pair=i,n=48,passed=good,totals=sums,delta=delta,base=a['counts'],reverse=b['counts']))
 passed=sum(x['passed'] for x in rows);p=passed/12;z=1.95996398454;d=1+z*z/12;center=(p+z*z/24)/d;rad=z*math.sqrt((p*(1-p)+z*z/48)/12)/d
 rng=random.Random(131771);draws={k:[] for k in rows[0]['delta']}
 for _ in range(20000):
  sample=[rows[rng.randrange(12)] for _ in range(12)]
  for k in draws:draws[k].append(sum(x['delta'][k] for x in sample)/576)
 ci={k:[sorted(v)[499],sorted(v)[19499]] for k,v in draws.items()}
 totals={arm:{k:sum(x['totals'][arm][k] for x in rows) for k in ('choice','pred','strict','unknown')} for arm in ARMS}
 return dict(repeats=rows,total=totals,passed=passed,n=576,clusterCI=ci,wilson=[max(0,center-rad),min(1,center+rad)],gate=passed>=10 and all(ci[k][0]>0 for k in ['strict-silent','strict-shuffle']))

def pilot():
 create();z=[];q=draw(random.Random(98274))
 for c in cases()[:3]:z.append(score(c,q,simulate(c,q)))
 need(z[0]['tokens']==z[2]['tokens'] and z[0]['retained']==z[2]['retained'],'unintended absolute coding')
 write(R/'pilot.json',z);print('OFFLINE PILOT',[(v['teacher']['score'],v['counts']) for v in z]);print('assignment SHA',sha(R/'assignments.json'))
if __name__=='__main__':
 need(sys.argv[1:]==['pilot'],'pilot only');print(guard_model.space());pilot()
