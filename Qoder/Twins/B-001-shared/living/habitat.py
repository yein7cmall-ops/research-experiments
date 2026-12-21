"""L01: host-side world, independent reference model and deterministic archive. No port access."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
import json,struct,sys,time,hashlib,os
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'sender'))
import study as U
from study import S,T,E,sha,B,need
MAP=B/'forks/map';OLD=B/'lineage/life3/board'
need(sha(ROOT/'plan.json')=='2bef57b2dc926a9d7110340876638d54f6be4ea1729c91c92eb907c2dcdd40c2','plan drift')
need(sha(MAP/'plan.json')=='6f1f066f94cef8d81f98b70efbbca3603c23fca6b11e7892930270beccddea5b','map drift')
need(sha(OLD/'index.json')=='320bc86d94b14d6168f42be1d63db0657bfc7e7fdb589bcbcf6601da8d2f199d','life3 provenance')
_,SEED,WIRING,WEATHER=json.loads((MAP/'plan.json').read_bytes())['seeds'][0]
OBJECTS=(3,6,0,7,2,4,1,5);IDENT='L01-8101';PAGES=2632
NEW,SENSE,RESULT,SAVE,RESTORE,ERASE,REST=208,209,210,212,213,215,216
pack=lambda x:json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')
digest=lambda x:hashlib.sha256(pack(x)).hexdigest()
read=lambda p:json.loads(p.read_bytes())

def origin(identity=IDENT):
 return dict(id=identity,t=0,pos=3,stock=[0]*8,reserve=24,weather=WEATHER,rng=SEED,demand=0,changed=False,w=[0]*256)

def frames(obj,available):
 # Only local optical patterns, not the consequence, coordinates or the time of a change.
 return (15<<(4*(obj&3)),0x1111<<(obj>>2),0x8421 if available else 0x1842,0x4218)

def polarity(pos,changed):
 obj=OBJECTS[pos];mapping=WIRING^(10 if obj&4 else 5)
 return ((mapping>>(obj&3))&1)^int(changed and pos==3)

def matrix(s):return U.np.array(s['w'],dtype='int64').reshape(16,16)

def predict(s,pat):
 v=U.trace(pat);r=s['rng'];m,vals,dr=U.infer(matrix(s),v,s['demand'],0,r)
 exp=int((r>>7&7)==0);wait=s['reserve']<4 or ((r>>4&3)==3 if exp else E.lat[36-s['reserve']]<min(E.lat[a] for a in dr))
 return m+2*s['demand']+8*exp+16*int(wait),vals,dr,v

def step(s,arm,call):
 pos=s['pos'];obj=OBJECTS[pos];ready=s['stock'][pos]==0;power=s['reserve'];d=s['demand'];t=s['t']+1
 if t==321 and arm!='stable':s['changed']=True
 pat=frames(obj,ready) if power else (0,0,0,0);payload=struct.pack('<5HB',*pat,power,d)
 # In the live path the decision reply is acquired before consulting the replica.
 reply=call(SENSE,payload,0)
 h,vals,dr,v=predict(s,pat)
 if reply is not None:
  verify(reply,SENSE,s,h,vals,dr);h=reply[0];vals=[int.from_bytes(reply[i:i+4],'little',signed=True) for i in (12,18)]
 motor=2 if h&16 else h&1;exp=bool(h&8);raw=s['weather'];wind=(-1,1,0,0)[raw&3]
 y=None;reward=0;changed=[];delta=None;pre=digest(s['w'])[:16];cost=int(power>0);prediction=None
 if motor==2:
  kind='limited' if power<4 else 'wait';reward=6;ans=call(REST,b'',0);op=REST;status=REST
 else:
  need(power>=4,'illegal motion');kind=('left','right')[motor];cost+=3
  pol=polarity(pos,s['changed']);y=motor^pol;prediction=None if vals[motor]==0 else int(vals[motor]>0)
  freeze=arm=='frozen';op=RESULT;ans=call(RESULT,bytes([2*freeze+y]),pol)
  skip=freeze or vals[motor]*(2*y-1)>=32768;status=motor+2*y+4*skip
  if not skip:
   w=matrix(s);U.update(w,v,motor,y);nw=w.ravel().tolist();changed=[i for i in range(256) if nw[i]!=s['w'][i]]
   if changed:
    j=max(changed,key=lambda i:abs(nw[i]-s['w'][i]));delta=[j%16,j//16,s['w'][j],nw[j]]
   s['w']=nw
  if y==d:
   s['demand']^=1
   if ready:reward=4
  s['pos']=max(0,min(7,pos+2*motor-1+wind))
 regrown=[i for i,k in enumerate(s['stock']) if k==1];s['stock']=[max(0,k-1) for k in s['stock']]
 if reward==4:s['stock'][pos]=12
 s['reserve']=min(24,power-cost+reward);s['t']=t;s['rng']=E.next_rng(s['rng']);s['weather']=((raw&1)<<15|raw>>1)^(0x3400 if raw&1 else 0)
 need(0<=s['reserve']<=24 and 0<=s['pos']<8,'body state')
 if ans is not None:verify(ans,op,s,status)
 return dict(id=s['id'],t=t,p=pos,to=s['pos'],obj=obj,ready=ready,pat=pat,wind=wind,weather=raw,d=d,act=kind,explore=exp and power>=4,scores=vals,drive=dr+[36-power],prediction=prediction,y=y,before=power,cost=cost,gain=reward,after=s['reserve'],stock=s['stock'],regrown=regrown,edits=len(changed),edge=delta,prior=pre,weights=digest(s['w'])[:16],state=digest(s))

def verify(page,op,s,status,vals=None,dr=None):
 need(len(page)==768 and E.get(page[:6])==(0x530000000000|status) and struct.unpack('<HHBB',page[6:12])==(s['rng'],s['t'],op,82),('header',op,s['t'],status,page[:12].hex()))
 extra=bytes(18)
 if vals is not None:extra=b''.join(struct.pack('<iH',v,0) for v in vals)+(dr[0]+64*dr[1]+4096*E.lat[dr[0]]+1048576*E.lat[dr[1]]).to_bytes(6,'little')
 need(page[12:30]==extra and page[30:542]==struct.pack('<256h',*s['w']) and not any(page[542:]),('readout/weights',op,s['t']))

def trial(call,progress=None):
 s=origin();n=0;events={};snaps={'main-0':deepcopy(s)}
 def send(op,p=b'',pol=0):
  nonlocal n
  ans=call(op,p,pol);n+=1
  if ans is not None and op in (NEW,SAVE,RESTORE,ERASE):verify(ans,op,s,op)
  return ans
 send(NEW,struct.pack('<H',SEED));checkpoint=None
 for arm,num in [('main',640),('restore',32),('frozen',320),('stable',320)]:
  if arm!='main':
   s=origin();s['rng']=1;send(ERASE);s=deepcopy(checkpoint);send(RESTORE)
  rows=events[arm]=[]
  for i in range(num):
   start=n;ev=step(s,arm,send);ev['page']=start;rows.append(ev)
   if arm=='main' and s['t']==320:checkpoint=deepcopy(s);send(SAVE)
   if s['t']%64==0 or i+1==num:snaps[arm+'-'+str(s['t'])]=deepcopy(s)
   if progress and (len(rows)%32==0 or i+1==num):progress(arm,ev,n)
 need(n==PAGES,'page count')
 for a,b in zip(events['main'][320:352],events['restore']):need({**a,'page':b['page']}==b,'replay mismatch')
 return events,snaps

def vectors():
 lines=[]
 def collect(op,p,pol):
  if op==RESULT:p=bytes([p[0]&2])
  lines.append(f'{op:02x} '+p.ljust(32,b'\0')[::-1].hex()+' '+str(pol)+'\n')
 events,snaps=trial(collect);return ''.join(lines),events,snaps

def replay(data):
 need(len(data)==768*PAGES,'short trace');it=iter(range(PAGES))
 def call(op,p,pol):
  i=next(it);return data[768*i:768*(i+1)]
 z=trial(call);need(data[642*768:706*768]==data[1284*768:1348*768],'nonidentical restored pages');return z

def probe(s):
 correct=[];scores=[]
 for pos,obj in enumerate(OBJECTS):
  pair=[U.infer(matrix(s),U.trace(frames(obj,a)),0,0,s['rng'])[1] for a in (False,True)]
  scores.append(pair);correct.append(all(v!=0 and int(v>0)==(polarity(pos,s['changed'])^m) for vals in pair for m,v in enumerate(vals)))
 return dict(correct=correct,scores=scores)

def summarize(events,snaps):
 rows=events['main'];kinds=Counter(x['act'] for x in rows);visits=sorted(set(x['p'] for x in rows));uses=sum(x['gain']==4 for x in rows);regrows=sum(len(x['regrown']) for x in rows)
 need(len(rows)==640 and len(visits)>1 and uses and regrows and kinds['wait'] and snaps['frozen-640']['w']==snaps['main-320']['w'],'system gate')
 probes={k:probe(s) for k,s in snaps.items()};prior=probes['main-320']['correct'];old=[i for i,v in enumerate(prior) if v and i!=3]
 keep={};stats={}
 for key in ['main','frozen','stable']:
  z=events[key][-320:];a=[x for x in z if x['y']!=None];local=[x for x in a if x['p']==3];stats[key]=dict(positions=sorted(set(x['p'] for x in z)),actions=len(a),correct=sum(x['prediction']==x['y'] for x in a),localActions=len(local),localCorrect=sum(x['prediction']==x['y'] for x in local),edits=sum(x['edits']>0 for x in z))
  for t in [576,640]:
   tag=f'{key}-{t}';p=probes[tag]['correct'];keep[tag]=dict(local=p[3],retained=[i for i in old if p[i]])
 correction=prior[3] and all(keep[f'main-{t}']['local'] and not keep[f'frozen-{t}']['local'] for t in [576,640])
 retention=len(old)>=4 and all(5*len(keep[f'main-{t}']['retained'])>=4*len(old) for t in [576,640])
 return dict(steps=len(rows),actions=kinds,visited=visits,uses=uses,regrows=regrows,unknown=sum(x['prediction']==None and x['y']!=None for x in rows),minBudget=min(x['after'] for x in rows),mainEnd=rows[-1]['state'],branchStats=stats,priorLocal=prior[3],priorStable=old,checks=keep,correction=correction,retention=retention,system=True,probes=probes)

def archive(folder,source,events,snaps):
 folder.mkdir();idx={};meta=summarize(events,snaps)
 for k,s in snaps.items():
  path=folder/(k+'.json');path.write_bytes(pack(s));idx[k]=dict(id=s['id'],sha=sha(path),t=s['t'],source=source)
 for arm,rows in events.items():
  with (folder/(arm+'.jsonl')).open('xb') as f:
   for ev in rows:f.write(pack(ev)+b'\n')
 T.write(folder/'snapshots.json',idx);T.write(folder/'summary.json',meta)
 manifest={f.name:sha(f) for f in folder.iterdir() if f.is_file()}
 T.write(folder/'index.json',dict(id=IDENT,source=source,derivedFrom=['life3 map','S03 architecture'],inheritsState=False,files=manifest))
 return meta

def resume(folder,key='main-320'):
 m=read(folder/'index.json');need(all(sha(folder/f)==h for f,h in m['files'].items()),'archive changed');s=read(folder/(key+'.json'));need(s['id']==m['id'] and digest(s)==read(folder/'snapshots.json')[key]['sha'],'id or state');return s

def disk_test(folder):
 s=resume(folder);ev=[json.loads(x) for x in (folder/'main.jsonl').read_bytes().splitlines()];need(ev[319]['state']==digest(s),'anchor')
 for old in ev[320:352]:need(pack(step(s,'main',lambda *_:None))==pack({k:v for k,v in old.items() if k!='page'}),'disk replay')
 return digest(s)
