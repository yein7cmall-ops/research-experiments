"""Offline B-001 spatial lineage. No host policy; check each physical event from its two logs."""
import sys,struct,json,hashlib,collections
import schedule as S
from schedule import need
from audit import identity,crc
from prepare import sha
D=S.ROOT/'runs/short';O=S.B/'lineage'/'life3'
read=lambda p:json.loads(p.read_bytes())
lat=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16]

def keep(path,data):
 path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists():need(path.read_bytes()==data,'archive changed '+str(path));return
 with path.open('xb') as f:f.write(data)
def dump(p,x):keep(p,json.dumps(x,ensure_ascii=False,indent=1).encode())
def rows(p,x):keep(p,(''.join(json.dumps(o,separators=(',',':'))+'\n' for o in x)).encode())

def physical():
 p=D/'physical';r=read(p/'receipt.json');need(r['ok'] and r['restored'] and r['verified']==2151 and r['pages']==len(S.J) and r['decisions']==S.TOTAL and r['replicationPassed'] and r['pilotPassed'],'incomplete run')
 for f,h in r['files'].items():need(sha(p/f)==h,'artifact drift: '+f)
 b=read(D/'build_receipt.json');need(sha(D/'build_receipt.json')==r['build'],'build mismatch')
 new=read(p/'load.json');ret=read(p/'recovered.json');old=ret['receipt'];rel=D/('release_'+b['bit'][:10]);
 need(new['sbit']==b['bit']==sha(rel/'twin_b.sbit') and new['svf']==b['svf']==sha(rel/'growth.svf'),'image')
 need(old['sbit']=='de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b' and all(x['done'] and x['bytes']==9188552 and x['id']==['0x603899']*3 for x in [new,old]),'receipt')
 before=read(p/'before.json')['frames'][1:];after=ret['frames'][-2151:];need(len(before)==2151 and list(map(identity,before))==list(map(identity,after)) and r['beforeSweeps']<=ret['target']<=r['afterSweeps'],'restore')
 data=bytearray();meta=[];store={};last=0;sn=None
 with (p/'wire.bin').open('rb') as f:
  for i in range(-3,len(S.J)+1):
   t,u,n,k=struct.unpack('<QQHH',f.read(20));a=f.read(n);b=f.read(k);num=int.from_bytes(a[3:5],'little')
   need(t>=last and u>=t and (sn is None or num==sn+1) and crc(a) and crc(b) and b[:5]==b'CY'+a[2:5],'wire CRC/seq/time');sn=num;last=u
   if i<0 or i==len(S.J):need(n==k==7 and a[:3]==b'CX?','challenge');continue
   id,name,op,pay,src,dst=S.J[i]
   if src:pay=store[src][:32]
   need(a[:3]==b'CX3' and n==568 and k==775 and a[5:-2]==S.base.tx(op,pay),'wrong stimulus')
   body=b[5:-2];data.extend(body)
   if src:need(body==store[src],'restore did not reproduce state')
   if dst:store[dst]=body
   meta.append(dict(page=i,id=id,op=op,name=name,seq=num,txStartNs=t,rxEndNs=u,source=src,save=dst))
   if i+1==S.GATE:need(json.loads(json.dumps(S.gates(data)))==read(p/'replication.json'),'replication receipt')
   if i+1==S.PILOT:S.pilot(data)
  need(not f.read(1),'extra bytes')
 need(data==(p/'board.bin').read_bytes()==S.sim(D),'board vs RTL')
 return bytes(data),meta

def policy_check(r,need1,w,lock=False,probe=False):
 currents=[17+(r>>(2+2*i)&3)+(1 if need1 else -1)*w[i]*(2 if lock else 1) for i in (0,1)]
 latency=[lat[x] for x in currents];draw=not probe and (r>>7&7)==0
 return currents,int(draw),(r>>6&1) if draw or latency[0]==latency[1] else int(latency[1]<latency[0])

def probes(page,s):
 need(not any(page[96:]),'probe padding');out=[]
 for i in range(16):
  packed,d0,d1,w0,w1,tag=struct.unpack_from('<BBBbbB',page,6*i);p=i//2;d=i&1;cue=S.OBJECTS[p];w=s['w'][cue*2:cue*2+2]
  drive,_,move=policy_check(s['rng'],d,w,False,True)
  need(tag==147 and packed==cue+16*d+32*move and [d0,d1]==drive and [w0,w1]==w,'unaligned probe')
  out.append(dict(position=p,need=d,cue=cue,rng=s['rng'],weather=s['weather'],weights=w,action=move,drives=drive))
 return out

def decode(ev,au,payload,current,page_index):
 s={**current,'w':current['w'].copy()};mode=payload[4]&7;arm=payload[4]>>3&3;n=[128,16,112][payload[8]];event=int.from_bytes(payload[6:8],'little');a=payload[5]&15;rr=[]
 s.update(wiring=payload[5],scene=mode)
 need(not any(ev[6*n:]+au[6*n:]),'log padding')
 for i,e in enumerate(S.base.events(ev[:6*n],s['age'])):
  off=i*6;t=e['t'];x=ev[off:off+6];aux=au[off:off+6];r,ex,low,high=struct.unpack('<HHBB',aux)
  need((r,ex,low&7,high>>1)==(s['rng'],s['weather'],s['pos'],mode),'rng/position/scene drift')
  first=bool(arm and t==event);clutch=arm==2 and first;arrival=(low>>3)&7;proposed=(low>>6)&1;action=e['action'];pos=low&7
  need(low>>7==first and high&1==clutch and action==(proposed^int(first)),'override mismatch')
  j=e['cue']+((x[4]>>6&1)<<2)+((x[5]>>6&1)<<3)
  wind=[-1,1,0,0][ex&3]
  if mode==6:
   expectedCue=S.OBJECTS[pos];nextpos=min(7,max(0,pos+2*(proposed if clutch else action)-1+wind));rule=a^(10 if j>=4 else 5)
  elif mode==0:
   expectedCue=r&3;nextpos=pos;rule=a^(3 if t>=128 else 0)
  else:
   expectedCue=((t^s['seed'])&3)+((8 if mode==3 and not t&16 else 4) if t&4 else 0)
   nextpos=pos;rule=a^(3 if mode in (2,3) and not t&16 else 0)
   if mode==3 and j>=4:rule^=((t>>4&7)*2)^14
  need(j==expectedCue and arrival==nextpos and e['need']==s['demand'],'sensory/transition mismatch')
  want=s['demand'];req=int(bool(s['pending'] or s['miss'] and s['seen']>>want&1));w=s['w'][2*j:2*j+2];drive,explore,motor=policy_check(r,want,w,req)
  need(req==e['request'] and [e['w0'],e['w1']]==w and motor==proposed and e['explore']==explore and [e['drive0'],e['drive1']]==drive,'unverified prediction or proposal')
  y=e['resource'];need(y==action^(rule>>(j&3)&1) and e['met']==(y==want),'bad feedback')
  address=j*2+action;new=min(6,max(-6,w[action]+(3 if y else -3)));need(new==e['after'],'incorrect synapse write')
  s['w'][address]=new
  s.update(age=t+1,prev=action,miss=1-e['met'],pending=req*(1-e['met']),demand=want^e['met'],seen=s['seen']|1<<y,pos=arrival,rng=((r*2)&65535)|((r>>15^r>>13^r>>12^r>>10)&1),weather=(ex>>1)^(0xb400 if ex&1 else 0))
  rr.append(dict(t=t,scene=mode,page=page_index,auxPage=page_index+1,word=i,event=x.hex(),aux=aux.hex(),rng=r,external=ex,gust=wind if mode==6 else None,position=pos,cue=j,need=want,repeat=req,read=w,drives=drive,explore=explore,proposed=proposed,forced=first,executed=action,positionOnlyByProposal=clutch,returned=y,met=e['met'],arrival=arrival,readAddresses=[2*j,2*j+1],writtenAddress=address,old=w[action],updated=new,afterDerived={**s,'w':s['w'].copy()}))
 return rr,s

def window(items,offset=128):
 bits=[i+offset for i,v in enumerate(items) if v]
 if not bits:return dict(count=0,first=None,last=None,firstEqualAfter=None,equalThroughEndFrom=None)
 return dict(count=len(bits),first=bits[0],last=bits[-1],firstEqualAfter=next((i+offset for i,x in enumerate(items) if not x and i+offset>bits[0]),None),equalThroughEndFrom=bits[-1]+1 if bits[-1]<offset+len(items)-1 else None)

def compare(x,y):
 need(len(x)==len(y)==128,'length');out={};edges=[];touch=[];pairdiff=[];ordinary=[]
 for a,b in zip(x,y):
  need((a['rng'],a['external'],a['t'])==(b['rng'],b['external'],b['t']),'unmatched randomness')
  u,v=a['afterDerived'],b['afterDerived'];edges.append(sum(i!=j for i,j in zip(u['w'],v['w'])))
  touch.append(u!=v);pairdiff.append(any(u[k]!=v[k] for k in ('w','miss','pending','demand','seen','prev')))
  ordinary.append(not a['forced'] and not b['forced'] and a['proposed']!=b['proposed'] and not a['explore'])
 for k in ('executed','proposed','arrival','cue','need','returned','writtenAddress'):
  out[k]=window([a[k]!=b[k] for a,b in zip(x,y)])
 out.update(weights=window(edges),state=window(touch),agent=window(pairdiff),unforced=window(ordinary),maxChangedWeights=max(edges),sameActionDifferentState=sum(a['executed']==b['executed'] and q for a,b,q in zip(x,y,touch)))
 out['exposureCounts']=[[sum(e['cue']==j for e in a) for j in range(8)] for a in (x,y)]
 out['observedObjects']=[sorted(set(e['cue'] for e in a)) for a in (x,y)]
 out['met']=[sum(e['met'] for e in a) for a in (x,y)]
 return out

def probe_diff(x,y):
 need(len(x)==len(y)==16 and all([a[k] for k in ('position','cue','need','rng','weather')]==[b[k] for k in ('position','cue','need','rng','weather')] for a,b in zip(x,y)),'unmatched probe state')
 return dict(weightPairsDifferent=sum(a['weights']!=b['weights'] for a,b in zip(x,y)),decisionsDifferent=sum(a['action']!=b['action'] for a,b in zip(x,y)),first=next(([a,b] for a,b in zip(x,y) if a['action']!=b['action']),None))
