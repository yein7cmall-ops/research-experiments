"""Independent event/weight reader for S01. Never opens hardware or feeds scores into the network."""
import json,struct,hashlib,collections
from pathlib import Path
import schedule as S
from schedule import need
lat=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16]
sg=lambda x,n:((x&((1<<n)-1))^(1<<(n-1)))-(1<<(n-1))
sign=lambda x:(x>0)-(x<0)
clamp=lambda n,a,b:min(b,max(a,n))
get=lambda z:int.from_bytes(z,'little')
short=lambda b:hashlib.sha256(b).hexdigest()
next_rng=lambda r:(r*2&65535)|((r>>15^r>>13^r>>12^r>>10)&1)
def decision(v,r):
 a,b=map(lat.__getitem__,v);return r>>6&1 if r>>7&7==0 or a==b else int(b<a)

def basic(w,demand,r,req=False):
 v=[clamp(17+((r>>(2+2*i))&3)+(1 if demand else -1)*u*(1+int(req)),3,40) for i,u in enumerate(w)]
 return v,decision(v,r)

def legacy_audit():
 # Verify the comparator against both original hardware traces, not against itself.
 root=S.B/'runs/first/board_20261220_210833_673431';data=(root/'board.bin').read_bytes()
 need(short(data)=='fba2b5c72d6af34fdd60d221495247cf2f9caede7a18b9cd22c4d1cd931d6eda','old reference')
 for label,frames in S.base.unpack(data).items():
  r=S.base.PLAN[label]['rng'];w=[[0,0] for _ in range(4)]
  for e in S.base.events(frames['main']+frames['tail']):
   row=w[e['cue']];cur,m=basic(row,e['need'],r,e['request'])
   need([e['w0'],e['w1']]==row and cur==[e['drive0'],e['drive1']] and m==e['action'],'old comparator mismatch')
   row[m]=clamp(row[m]+(3 if e['resource'] else -3),-6,6);need(row[m]==e['after'],'old write');r=next_rng(r)
 return 512

def result(e,m,p):
 actual=m^e['polarity'];right=actual==e['d'];known=all(p)
 pred=bool(known and all((x>0)==(e['polarity']^i) for i,x in enumerate(p)))
 return dict(choice=int(right),prediction=int(pred),both=int(right and pred),unknown=int(not known))

def simple(c,key):
 # Code-book physical actions: all comparators receive the visible side swap.
 # For old B-001 no action reversal until tests; requested need externally held.
 w=collections.defaultdict(lambda:[0,0]);r=c['rng'];seen=miss=pending=0
 for e in c['train']:
  row=w[key(e)];req=bool(pending or miss and (seen>>e['d']&1))
  _,m=basic(row,e['d'],r,req);actual=m^e['polarity'];miss=int(actual!=e['d']);seen|=1<<actual;pending=int(req and miss)
  row[m]=clamp(row[m]+(3 if actual else -3),-6,6);r=next_rng(r)
 rows={}
 for tag in ['test','fresh','position']:
  z=[]
  for e in c[tag]:
   row=w[key(e)];row=row if e['side']==c['layout'] else row[::-1]
   _,m=basic(row,e['d'],r,bool(pending or miss and (seen>>e['d']&1)))
   z.append(result(e,m,row))
  rows[tag]=z
 return rows

def count(z):
 need(len(z)==8,'8 single queries per set')
 return dict(pairs=sum(all(j['both'] for j in z[k:k+2]) for k in range(0,8,2)),choices=sum(j['choice'] for j in z),predictions=sum(j['prediction'] for j in z),unknown=sum(j['unknown'] for j in z))

def decode(data):
 need(len(data)==768 and data[5]==83 and data[11]==82,'packet marker')
 def word(i):return get(data[i*6:i*6+6])
 r=word(1)&65535;age=word(1)>>16&65535;op=data[10];a=[]
 for j in range(16):
  n=4+j*2;need(data[6*n+5]==data[6*n+11]==208+j,'matrix row marker')
  bits=get(data[n*6:n*6+5]+data[n*6+6:n*6+11]);a.append([sg(bits>>(k*5),5) for k in range(16)])
 return word(0),op,age,r,a

def trace(data):
 rows=[]
 for t in range(4):
  z=get(data[216+12*t:228+12*t]);rows.append([sg(z>>(6*i),6) for i in range(16)])
 return rows

def check_steps(data,p,w):
 *x,mask,mode=struct.unpack('<5HB',p);h=[0]*16;hist=trace(data)
 for t,u in enumerate(x):
  field=[sign(v) if abs(v)>=2 and not (mask>>j&1) else 0 for j,v in enumerate(h)]
  nxt=[]
  for i,old in enumerate(h):
   v=0 if mode&8 else -sign(old)*(abs(old)*3//4)
   if not mode&12:v+=sign(sum(a*b for a,b in zip(w[i],field)))
   nxt.append(clamp(v+12*(u>>i&1),-31,31))
  need(hist[t]==nxt,('temporal dynamics',t,x,hist[t],nxt));h=nxt
 field=[sign(v) if abs(v)>=2 and not (mask>>j&1) else 0 for j,v in enumerate(h)]
 out=[[],[]]
 for i in range(16):
  word=get(data[288+6*i:294+6*i]);
  for m in [0,1]:
   val=sum(w[i][j]*v*(-1 if m and (i^j)&1 else 1) for j,v in enumerate(field))
   need(val==sg(word>>(m*10),10),'local motor projection');out[m].append(val)
 pvals=[sum(n*(-1 if i&2 else 1) for i,n in enumerate(v)) for v in out]
 if mode&2:pvals.reverse()
 return hist,field,out,pvals

def one(c,raw,keep=False):
 need(len(raw)==768*S.PAGES,'wrong raw length');metrics=collections.defaultdict(list);snap=None;pending=None;first=None;examples=[];changes=[];erasures=[];train=[];changed=0;nonzero=0
 for page,(op,p,pol,(tag,k,arm)) in enumerate(S.schedule(c)):
  data=raw[page*768:(page+1)*768];head,echo,age,r,W=decode(data);need(echo==op,'operation mismatch')
  if op==S.NEW:
   w=[[0]*16 for _ in range(16)];rng=c['rng'];n=0;pending=None
  elif op==215:
   w=[[0]*16 for _ in range(16)];rng=1;n=0;need(snap is not None and snap[1]>0,'no saved state')
  elif op==S.RESTORE:
   w,n,rng=snap
  elif op==S.SAVE:
   snap=([row[:] for row in w],n,rng)
   if tag=='normal':nonzero=sum(v!=0 for row in w for v in row)
  elif op==S.SENSE:
   need(pending is None,'prediction without post-decision handshake')
   e=c['test' if tag=='check' else tag][k];hist,field,out,v=check_steps(data,p,w)
   need(v==[sg(head>>8,14),sg(head>>22,14)] and head>>1&3==e['d']+2*e['side'],'score mismatch')
   cur=[clamp(20+(1 if e['d'] else -1)*sign(x)*((abs(x)+7)//8),4,38) for x in v];word=get(data[12:18]);motor=head&1
   need(cur==[word>>16&63,word>>22&63] and [lat[x] for x in cur]==[data[16],data[17]],'drive/latency')
   need((head>>3&1)==(rng>>7&7==0) and motor==decision(cur,rng),'choice drift')
   pending=(e,motor,field,out,hist);m=result(e,motor,v)
   if tag=='train' and arm=='normal':train.append(m['choice'])
   if tag in ('test','position','fresh'):
    metrics[arm if tag=='test' else tag].append(m)
    if tag=='test' and k==0 and arm=='normal':first=data
    mask=get(p[8:10]);erased=sum(int(bool(val)) for row in w for j,val in enumerate(row) if mask>>j&1)
    if mask:erasures.append((arm,erased))
   if tag=='check':need(data==first,'replay after restoration diverged')
   if keep and (tag=='train' and k<3 and arm=='normal' or tag=='test' and k<2):
    examples.append(dict(page=page,tag=tag,k=k,arm=arm,senses=[f'{x:04x}' for x in e['x']],need=e['d'],side=e['side'],activation=hist,readout=v,drive=cur,latency=[data[16],data[17]],action=motor,exploration=head>>3&1,actualAfterChoice=(motor^e['polarity']) if tag=='train' else None,offlineTarget=e['d']^e['polarity']))
  elif op==S.CANCEL:
   need(pending is not None,'no pending query');pending=None
  elif op==S.RESULT:
   e,motor,field,out,hist=pending;y=pol^motor;freeze=arm=='frozen';phase=motor^e['side'];pending=None
   need(y==head>>1&1 and head&1==motor and head>>2&1==freeze,'outcome not from selected action')
   edited=0;active=0
   for i in range(16):
    target=1 if y^(i>>1&1) else -1
    if freeze or target*out[phase][i]>8:continue
    active|=1<<i
    for j,pre in enumerate(field):
     old=w[i][j];v=clamp(old+target*pre*(-1 if phase and (i^j)&1 else 1),-15,15);w[i][j]=v
     if v!=old:
      edited+=1
      if keep and k<3 and edited<=4:changes.append(dict(event=k,page=page,actual=y,fromCell=j,toCell=i,activity=hist[3][j],old=old,new=v))
   need(active==get(data[18:20]) and edited==get(data[20:22]),'write mask')
   n+=1;rng=next_rng(rng);changed+=edited
  need(age==n and rng==r and w==W,('weight, phase or clock drift',c['seed'],op,page))
 need(pending is None,'incomplete read');baseline={}
 for name,key in [('old',lambda e:e['x'][-1]),('last',lambda e:e['x'][-2]),('first',lambda e:e['x'][0]),('delay',lambda e:e['x'][:2])]:
  baseline[name]={k:count(v) for k,v in simple(c,key).items()}
 return dict(seed=c['seed'],reverse=c['rev'],layout=c['layout'],nonzero=nonzero,edits=changed,first16=sum(train[:16]),last16=sum(train[-16:]),
  metrics={k:count(v) for k,v in metrics.items()},baselines=baseline,affectedNZ={arm:[n for key,n in erasures if key==arm] for arm in ('relevant','sham')},examples=examples,changes=changes)

def summarize(rows):
 group={};names=tuple(rows[0]['metrics'])
 for seed in sorted({v['seed'] for v in rows}):
  run=[r for r in rows if r['seed']==seed];need(len(run)==4,'incomplete wiring')
  pairs={k:sum(r['metrics'][k]['pairs'] for r in run) for k in names}
  for k in ('old','last','first','delay'):pairs[k]=sum(r['baselines'][k]['test']['pairs'] for r in run)
  normal=pairs['normal'];gates=dict(held=normal>=12,control=normal>max(pairs['last'],pairs['frozen']),specific=normal-pairs['relevant']>=4 and normal-pairs['sham']<=2)
  weak=all(gates.values());group[str(seed)]=dict(pairs=pairs,outOf=16,gates=gates,weak=weak,strong=weak and normal>max(pairs['first'],pairs['delay']))
 return group

def all_cases(raw,source):
 need(len(raw)==len(S.J)*768,'incorrect study length');unit=S.PAGES*768
 rows=[one(c,raw[i*unit:(i+1)*unit],i in (0,8)) for i,c in enumerate(S.CASES)]
 confirm=summarize(rows[8:]);passes={k:sum(v[k] for v in confirm.values()) for k in ('weak','strong')}
 return dict(source=source,scope='S01: outputs before outcome; physical actions are binary; test answers withheld. Baselines offline.',oldCoreChecked=legacy_audit(),pages=len(S.J),rawSHA=short(raw),development=summarize(rows[:8]),confirmation=confirm,passesOf6=passes,weak=passes['weak']>=5,strong=passes['strong']>=5,rows=rows)
if __name__=='__main__':
 a=S.rtl(S.ROOT/'runs/pilot0')+S.rtl(S.ROOT/'runs/develop');n=S.PAGES*768
 rows=[one(c,a[i*n:(i+1)*n],i==0) for i,c in enumerate(S.CASES[:8])];print('legacy',legacy_audit());print(summarize(rows));print(rows[0]['changes'][:4]);print(rows[0]['affectedNZ'])
