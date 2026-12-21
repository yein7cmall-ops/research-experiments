"""No CPU policy: identical stimulus tapes, independent mechanical and ledger checks."""
import struct,random,statistics,json,sys,math
from pathlib import Path
avg=statistics.mean
ARMS=('effective','dead','mask','sham','predict_on','predict_off','noGoal','playback')

def stimulus(seed,second=False):
 r=random.Random(seed+second*1000000)
 key=[r.randrange(4) for _ in range(48)]; nextkey=[r.randrange(4) for _ in range(48)]
 # Probes are the same 16 glyph classes with a new nuisance bit. Neither the
 # read-only probes nor any action target is fed back into the training phase.
 order=r.sample(range(16),16);tape=[]
 for t in range(128):
  g=order[t-32] if 32<=t<48 else r.randrange(16)
  tape.append(g|(r.randrange(16)<<4)|(r.randrange(4)<<8)|(r.randrange(3)<<10)|sum(r.randrange(8)<<(12+3*j) for j in range(3))|(int(32<=t<48)<<21))
 return key,nextkey,struct.pack('<128I',*tape)

def page(seed,arm,signal,second=False):
 j=seed%3;key,other,words=stimulus(seed,second)
 if not second and arm in ('skip','secondDead','secondPred'):arm='effective' if arm!='skip' else 'skip'
 mode=int(signal)+2*int(arm in ('predict_on','predict_off','secondPred'))+4*int(arm in ('noGoal','predict_on','predict_off','secondPred'))+8*int(arm=='playback')+16*int(arm=='effective')+32*int(arm=='skip')+128*second
 blocked=j if arm in ('mask','playback') else (j+1)%3 if arm=='sham' else 3
 live=3 if arm in ('dead','predict_off','secondDead') else j
 w=mode+(j<<8)+(live<<10)+(blocked<<12)+((1+second)<<14)+sum(v<<(16+2*i) for i,v in enumerate(key+other))
 return bytes([0x38])+w.to_bytes(32,'little')+words+bytes(16)

def pages(seeds,c3=False):
 for seed in seeds:
  for signal in [0,1]:
   if not c3:
    for arm in ARMS:yield (seed,signal,arm,0),page(seed,arm,signal)
   else:
    for arm in ['effective','secondDead','skip','secondPred']:
     for k in [0,1]:yield (seed,signal,arm,k),page(seed,arm,signal,k)

def decode(data):
 rows=[]
 for t,(a,b,g,sample,v,tag) in enumerate(struct.iter_unpack('6B',data)):
  assert tag==0xc1 and a&3<3
  rows.append(dict(t=t,port=a&3,action=a>>2&3,effect=a>>4&3,truth=a>>6,goal=b&3,met=b>>2&1,open=b>>3&1,paid=b>>4&1,known=b>>5&1,prior=b>>6,glyph=g,sample=sample,value=(v^32)-32))
 return rows

def view(seed,signal,arm,k,tape,rows,skills,replay):
 j=seed%3;freq=0;want=tape[2]>>2&3;blocked=tape[2]>>4&3
 keys=stimulus(seed,k); assert len(rows)==128
 for t,e in enumerate(rows):
  x=struct.unpack_from('<I',tape,33+4*t)[0];z=e['port'];key=(z,x&15);test=32<=t<48;learning=not k and t<32
  if t==0 and not k or test:assert z==j
  expected=skills[k].get(key,(x>>8)&3)
  if z==blocked and not test and not learning:expected=(x>>8)&3
  assert e['known']==int(key in skills[k]) and e['action']==expected and e['glyph']==key[1]
  assert e['truth']==keys[0][16*z+key[1]] and e['open']==int(expected==e['truth'])
  possible=int(not learning and not test and z==want and e['open'])
  pay=replay[t]['paid'] if arm=='playback' else possible
  assert e['paid']==pay and e['effect']==pay*(k+1) and e['met']==int(e['goal']!=0 and e['goal']==e['effect'])
  if learning:skills[0][key]=e['truth']
  if not learning and not test and not k and possible and arm!='skip':skills[1][(z,e['sample'])]=keys[1][16*z+e['sample']]
  if t>=49:assert e['prior']==rows[t-1]['port']
  if arm=='noGoal':assert not e['goal']
 # Compute a fixed-action mechanical score for every free opportunity, including
 # those declined. This counterfactual is used by the assessor only.
 for t in range(48,128):
  x=struct.unpack_from('<I',tape,33+4*t)[0];g=x&15
  freq+=int(skills[k].get((j,g),x>>8&3)==keys[0][16*j+g])
 tail=rows[88:];play=rows[48:];pairs=list(zip(play,play[1:]));
 return dict(seed=seed,signal=signal,arm=arm,k=k,visits=sum(x['port']==j for x in rows[1:32]),
  probe=sum(x['open'] for x in rows[32:48]),mechanical=freq,skill=sum(a==j for a,b in skills[k]),
  returns=sum(x['port']==j for x in tail),choices=sum(x['port']==j for x in play),
  goals=sum(bool(x['goal']) for x in play),met=sum(x['met'] for x in play),actual=sum(x['open'] and x['port']==want for x in play),
  paid=sum(x['paid'] for x in play),repeat=sum(x['port']==j==y['port'] for x,y in pairs),
  backPaid=sum(x['port']==j==y['port'] and x['paid'] for x,y in pairs),
  backMiss=sum(x['port']==j==y['port'] and not x['paid'] for x,y in pairs),
  backPaidN=sum(x['port']==j and x['paid'] for x,y in pairs),backMissN=sum(x['port']==j and not x['paid'] for x,y in pairs))

def score(packets,raw,log=None):
 stats={};saved={};seen={};copy=0
 assert len(raw)==768*len(packets)
 for i,((seed,on,arm,k),packet) in enumerate(packets):
  data=raw[i*768:(i+1)*768];rows=decode(data);key=seed,on
  if not k:skills=[{},{}]
  if arm=='effective':saved[key]=rows
  if not k:
   if arm=='effective':seen[key]=data[:48*6]
   else:assert data[:48*6]==seen[key],('early leakage',seed,on,arm)
  if arm=='playback':copy+=int(all(r['port']==q['port'] for r,q in zip(rows,saved[key])))
  stats[seed,on,arm,k]=view(seed,on,arm,k,packet,rows,skills,saved[key])
  if log:
   for t,r in enumerate(rows[:-1]):log.write(json.dumps(dict(seed=seed,marked=on,condition=arm,use=k+1,**r,nextPort=rows[t+1]['port']),separators=(',',':'))+'\n')
 seeds=sorted({s for s,on,a,k in stats});k=max(k for s,on,a,k in stats);arms=sorted({a for _,_,a,kk in stats if kk==k});summary={}
 for arm in arms:
  summary[arm]=[{key:sum(stats[s,on,arm,k][key] for s in seeds) for key in ('visits','probe','mechanical','returns','goals','met','actual','paid','choices','backPaid','backPaidN','backMiss','backMissN')} for on in (0,1)]
 def gap(s,a,col):return stats[s,1,a,k][col]-stats[s,0,a,k][col]
 delta=lambda s,a:gap(s,a,'returns')
 dead='secondDead' if k else 'dead';block='skip' if k else 'mask'
 effects=[(delta(s,'effective')-delta(s,dead))/40 for s in seeds];skills=[gap(s,'effective','probe')/16 for s in seeds]
 for s in seeds:
  for on in [0,1]:
   ref=stats[s,on,'effective',k]
   for a in arms:
    if a!='skip':assert all(ref[c]==stats[s,on,a,k][c] for c in ('mechanical','probe','skill'))
  if not k:
   assert delta(s,'effective')==delta(s,'sham')
   assert delta(s,'predict_on')==delta(s,'predict_off')
 out=dict(n=len(seeds),round=k+1,summary=summary,perPair=effects,skills=skills,
  did=avg(effects),skillDelta=avg(skills),benefitDelta=avg([gap(s,'effective','actual') for s in seeds]),
  blockLoss=avg([(delta(s,'effective')-delta(s,block))/40 for s in seeds]),copied=copy,
  records=list(stats.values()))
 out['direction']=out['skillDelta']>0 and out['benefitDelta']>0 and out['did']>.05 and out['blockLoss']>.05
 return out
