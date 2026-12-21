"""Offline interpretation of observations; no controller, serial or JTAG."""
import hashlib,json,struct,statistics
from collections import Counter
import schedule as S
from schedule import need
from protocol import events
from audit import crc,identity
from build_life import D
from prepare import sha

def load(p):return json.loads(p.read_bytes())
def dump(p,x):
 if p.exists():need(load(p)==json.loads(json.dumps(x)),'changed report '+str(p));return
 with p.open('x',encoding='utf8') as f:json.dump(x,f,ensure_ascii=False,indent=1)
def packet_check(d):
 r=load(d/'receipt.json');need(r['ok'] and r['restored'] and r['pages']==len(S.J) and r['decisions']==S.TOTAL and r['replicationPassed'],'bad receipt')
 for name,h in r['files'].items():need(sha(d/name)==h,'file drift '+name)
 b=load(D/'build_receipt.json');need(sha(D/'build_receipt.json')==r['build'],'build drift')
 for name,h in b['sources'].items():need(sha(D/name)==h,'source drift')
 new=load(d/'load.json');prev=load(d/'recovered.json');ret=prev['receipt']
 need(new['sbit']==b['bit']==sha(D/('release_'+b['bit'][:10])/'twin_b.sbit') and new['svf']==b['svf'],'wrong B-001')
 need(ret['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b' and all(o['id']==['0x603899']*3 and o['done'] and o['bytes']==9188552 for o in [ret,new]),'wrong load')
 before=load(d/'before.json')['frames'][1:];after=prev['frames'][-2151:]
 need(len(before)==2151 and list(map(identity,before))==list(map(identity,after)),'original state drift')
 need(r['beforeSweeps']<=prev['target']<=r['afterSweeps'],'aging drift')
 meta=[];out=bytearray();cache={};sn=None;last=0
 with (d/'wire.bin').open('rb') as f:
  for n in range(-3,len(S.J)+1):
   t,u,a,k=struct.unpack('<QQHH',f.read(20));tx=f.read(a);rx=f.read(k);serial=int.from_bytes(tx[3:5],'little')
   need(crc(tx) and crc(rx) and (sn is None or serial==sn+1) and t>=last and u>=t,'bad time, sequence or CRC');last=u;sn=serial
   need(rx[:5]==b'CY'+tx[2:5],'mismatch')
   if n<0 or n==len(S.J):need(a==k==7 and tx[:3]==b'CX?','challenge');continue
   id,name,op,p,src,dst=S.J[n]
   if src:p=cache[src][:30]
   need(a==568 and k==775 and tx[:3]==b'CX3' and tx[5:-2]==S.base.tx(op,p),'unexpected command or host drive')
   payload=rx[5:-2];out.extend(payload)
   if dst:cache[dst]=payload
   if src:need(cache[src]==payload,'copy not exact')
   meta.append(dict(page=n,subject=id,name=name,op=op,sequence=sn,txNs=t,rxNs=u,sourceSlot=src,savedSlot=dst))
   if n==47:need(json.loads(json.dumps(S.gates(out)))==load(d/'replication.json'),'bad reproduction')
  need(not f.read(1),'trailing bytes')
 need(out==(d/'board.bin').read_bytes()==S.sim(D),'board vs RTL');S.verify(out);return bytes(out),meta

def nxt(x):return ((x<<1)&65535)|((x>>15^x>>13^x>>12^x>>10)&1)
lat=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16]

def replay_page(page,origin,ctrl,page_no):
 # All choices come from the recorded bytes. Only reconstruct state needed for validation.
 s={**origin,'w':origin['w'].copy()};rr=[];w=s['w'];mode=ctrl[4]&7;change=ctrl[4]>>3&3;a=ctrl[5]&15;flip=ctrl[5]>>4;at=int.from_bytes(ctrl[6:8],'little')
 for ix,e in enumerate(events(page,s['age'])):
  t=e['t'];n=ix*6;raw=page[n:n+6];r=s['rng'];j=e['cue']|((raw[4]>>6&1)<<2)|((raw[5]>>6&1)<<3);b=e['action'];y=e.pop('resource');sw=e.pop('blocked');skip=e.pop('frozen');e['cue']=j
  if mode in [0,5]:
   expected=(r&3)^(s['prev'] if mode==5 else 0);wire=a^(flip if t>=128 else 0)
  else:
   side=12 if mode==4 else (8 if mode==3 and not t&16 else 4)
   expected=((t^s['seed'])&3)+(side if t&4 else 0)
   wire=a^(5 if mode==4 else (3 if mode in [2,3] and not t&16 else 0))
   if j>=4:
    if mode==4:wire=a^10  # separate side mapping, not a transformation of the anchor
    elif mode==3:wire^=((t>>4&7)*2)^14
  need(j==expected and sw==int(t==at and change==1) and skip==int(t==at and change==2),('input',page_no,t))
  nominal=b^(wire>>(j%4)&1);idx=2*j+b
  need(y==nominal^sw and e['met']==(y==s['demand']) and e['need']==s['demand'],('observed value',page_no,t,j,mode,wire,b,y,nominal,sw,s['demand'],e['need'],e['met']))
  need([e['w0'],e['w1']]==w[2*j:2*j+2] and e['selected']==w[idx],'untracked weight')
  req=int(bool(s['pending'] or s['miss'] and (s['seen']>>s['demand']&1)));need(req==e['request'],'repeat request')
  for action in range(2):need(e['drive'+str(action)]==17+(r>>(2+2*action)&3)+(2*s['demand']-1)*(1+req)*w[2*j+action],'drive drift')
  da,db=lat[e['drive0']],lat[e['drive1']];need(e['explore']==(r>>7&7==0) and b==(r>>6&1 if e['explore'] or da==db else int(db<da)),'choice drift')
  prev=w[idx];w[idx]=prev if skip else min(6,max(-6,prev+(3 if y else -3)))
  need(e['after']==w[idx],'write drift')
  s.update(seen=s['seen']|1<<y,rng=nxt(r),age=t+1,miss=1-e['met'],pending=req*(1-e['met']),prev=b,demand=s['demand']^e['met'])
  e.update(page=page_no,word=ix,raw=raw.hex(),env=mode,rule=wire,returned=y,unchangedWorldWouldReturn=nominal,flip=sw,skip=skip,read=[2*j,2*j+1],address=idx,changed=w[idx]!=prev,rngDerived=r,afterStateDerived={**s,'w':w.copy()})
  rr.append(e)
 return rr,s

def metrics(tr,anchor):
 # The matched next encounter must have both the same cue AND the same need.
 x=tr[128:];shared=[a for a in x if a['cue']<4];novel=[a for a in x if a['cue']>=12]
 head=[a for a in x[:32] if a['cue'] in (0,2) and not a['explore']]
 old=sum((a['action']^(anchor>>a['cue']&1))==a['need'] for a in head)
 swapped=same=missing=0
 for k,e in enumerate(x):
  if e['met']:continue
  n=next((u for u in x[k+1:] if u['need']==e['need'] and u['cue']==e['cue']),None)
  if n is None:missing+=1
  elif n['action']==e['action']:same+=1
  else:swapped+=1
 # Exploration flag is hardware preset. Distinguish non-greedy action and new combinations.
 diff=sum(lat[e['drive'+str(e['action'])]]>lat[e['drive'+str(1-e['action'])]] for e in x)
 return dict(explore=sum(e['explore'] for e in x),nonGreedy=diff,earlyOld=[old,len(head)],afterMiss=[swapped,same,missing],anchorHits=sum(e['met'] for e in shared),newHits=sum(e['met'] for e in novel),met=sum(e['met'] for e in x),early=sum(e['met'] for e in x[:32]),late=sum(e['met'] for e in x[-32:]),requests=sum(e['request'] for e in x),entryNeed=x[0]['need'],seenCues=len({e['cue'] for e in tr[:128]}))

def skill(e):
 return sum(.5 if w==0 else int((w>0)==bool((e['rule']>>(j//2)&1)^(j&1))) for j,w in enumerate(e['afterStateDerived']['w'][:8]))/8

def effect(left,right,at):
 need(left[:at] and all(x['raw']==y['raw'] for x,y in zip(left[:at],right[:at])),'prior difference')
 a,b=left[at],right[at];need(all(a[k]==b[k] for k in ('need','cue','action','w0','w1','drive0','drive1')),'unmatched incident')
 lines=[];dif=Counter()
 for i in range(at,256):
  x,y=left[i],right[i];u,v=x['afterStateDerived'],y['afterStateDerived'];n=sum(aa!=bb for aa,bb in zip(u['w'],v['w']))
  lines.append(dict(t=i,action=x['action']!=y['action'],state=u!=v,edges=n,need=x['need']!=y['need'],opportunity=x['cue']!=y['cue'],result=x['returned']!=y['returned'],skillLeft=skill(x),skillRight=skill(y)))
 def times(k):
  hits=[e['t'] for e in lines if e[k]]
  return dict(count=len(hits),first=hits[0] if hits else None,last=hits[-1] if hits else None,firstEqualAfter=next((e['t'] for e in lines if hits and e['t']>hits[0] and not e[k]),None),equalThroughEndFrom=(hits[-1]+1 if hits and hits[-1]<255 else None))
 def window(start,stop):
  items=[e for e in lines if start<=e['t']<stop];return [sum(e[k] for e in items) for k in ('action','state','opportunity')]
 def touches(z):return set((e['cue'],e['action']) for e in z[at+1:])
 report=dict(at=at,action=times('action'),state=times('state'),opportunity=times('opportunity'),returned=times('result'),maxEdges=max(e['edges'] for e in lines),firstMax=next(e['t'] for e in lines if e['edges']==max(z['edges'] for z in lines)),sameActionDifferentState=sum(not e['action'] and e['state'] for e in lines),
  endWeightsDiffer=lines[-1]['edges'],outcomeCount=[sum(e['met'] for e in z[at+1:]) for z in (left,right)],exposures=[dict(Counter(e['cue'] for e in z[at+1:])) for z in (left,right)],differentPairSet=len(touches(left)^touches(right)),
  skillDifferentSteps=sum(e['skillLeft']!=e['skillRight'] for e in lines),endSkill=[skill(left[-1]),skill(right[-1])],first16=window(at,at+16),last32=window(224,256))
 return report,lines
