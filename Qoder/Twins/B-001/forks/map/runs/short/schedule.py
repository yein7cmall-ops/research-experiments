"""B-001.life3. The previous life2 histories are the pre-intervention baselines.
Only version, world, one experimental override, and checkpoint commands are sent.
"""
from pathlib import Path
import hashlib,json,struct,sys
ROOT=Path(__file__).resolve().parent;B=ROOT.parents[1];sys.path.insert(0,str(B))
import protocol as base
from protocol import need
PLAN=json.loads((ROOT/'plan.json').read_bytes());S=PLAN['seeds']
OLD=ROOT.parent/'runs/b01/physical';NAMES=['stable','volatile','rich'];ARMS=['natural','override','clutch']
NEW,PUT,GET,RUN,AUX,PROBE=176,177,178,179,181,182
MAG=b'B003';OBJECTS=(3,6,0,7,2,4,1,5)
need(len(S)==4 and len({x[0] for x in S})==4,'bounded sample')

def go(w,env=0,arm=0,n=128):
 return MAG+struct.pack('<BBHB',env+8*arm,w+48,128 if arm else 65535,{128:0,16:1,112:2}[n])

def gate_jobs():
 for i,(id,seed,w,external) in enumerate(S):
  b,m=1+i,5+i
  def add(k,op,p=MAG,src=0,dst=0):return id,'old_'+k,op,p,src,dst
  yield add('birth',NEW,MAG+struct.pack('<HHHB',id,seed,external,w+48),dst=b)
  yield add('grow',RUN,go(w));yield add('grow_aux',AUX);yield add('mid',GET,dst=m)
  for key,arm in [('natural',0),('replay',0),('override',1)]:
   if key!='natural':yield add(key+'_origin',PUT,src=m)
   yield add(key,RUN,go(w,0,arm));yield add(key+'_aux',AUX);yield add(key+'_end',GET)

def history_jobs(i,name):
 id,seed,w,_=S[i];b,m=1+i,5+i
 def add(k,op,p=MAG,src=0,dst=0):return id,name+'_'+k,op,p,src,dst
 yield add('birth',PUT,src=b)
 yield add('grow',RUN,go(w,NAMES.index(name)+1));yield add('grow_aux',AUX);yield add('mid',GET,dst=m)
 yield add('unbroken',RUN,go(w,6));yield add('unbroken_aux',AUX);yield add('unbroken_end',GET)
 for arm,key in enumerate(ARMS):
  yield add(key+'_origin',PUT,src=m)
  yield add(key+'_a',RUN,go(w,6,arm,16));yield add(key+'_a_aux',AUX);yield add(key+'_at144',GET,dst=9)
  yield add(key+'_probe144',PROBE);yield add(key+'_unchanged144',GET)
  # Replace the entire state by the parent before loading the true branch checkpoint.
  yield add(key+'_overwrite',PUT,src=m);yield add(key+'_resume',PUT,src=9)
  yield add(key+'_b',RUN,go(w,6,0,112));yield add(key+'_b_aux',AUX);yield add(key+'_end',GET)
  yield add(key+'_probe256',PROBE);yield add(key+'_unchanged256',GET)

J=list(gate_jobs());GATE=len(J);J.extend(j for i in range(4) for n in NAMES for j in history_jobs(i,n));PILOT=GATE+len(list(history_jobs(0,NAMES[0])))
TOTAL=sum([128,16,112][p[8]] for _,_,op,p,_,_ in J if op==RUN)
need(GATE==60 and PILOT==106 and len(J)==612 and TOTAL==9728,'budget')

def vectors(d):
 with (d/'commands.in').open('x') as f:
  for _,_,op,p,src,dst in J:print('%02x'%op,p.ljust(32,b'\0')[::-1].hex(),src,dst,file=f)
def sim(d):
 data=b''.join(bytes.fromhex(x)[::-1] for x in (d/'sim.hex').read_text().splitlines());need(len(data)==768*len(J),'RTL size');return data
def snap(z):
 need(len(z)==768 and z[:2]==b'B3' and not any(z[32:]) and z[29]==131,'snapshot format')
 id,rng,age,seed=struct.unpack_from('<HHHH',z,4);v=z[12]
 w=[((z[13+j//2]>>(4*(j%2))&15)^8)-8 for j in range(32)]
 need(v<64 and id and rng and seed and max(map(abs,w))<=6 and z[2]<64,'snapshot fields')
 return dict(id=id,rng=rng,age=age,seed=seed,demand=v&1,pending=v>>1&1,miss=v>>2&1,seen=v>>3&3,prev=v>>5&1,w=w,weather=int.from_bytes(z[30:32],'little'),pos=z[2]>>3,scene=z[2]&7,wiring=z[3])
def group(blob):
 need(len(blob)%768==0,'truncated page');out={id:{} for id,*_ in S}
 for n,(id,k,*_) in enumerate(J[:len(blob)//768]):out[id][k]=bytes(blob[n*768:n*768+768])
 return out

def old():
 need(hashlib.sha256((OLD/'board.bin').read_bytes()).hexdigest()=='eb5b60d484b969c2d65d44233857b4c21c13a8e7f28a7c753b3fef1621f3b44d','old physical archive changed')
 return (OLD/'board.bin').read_bytes()

def gates(data):
 need(len(data)>=GATE*768,'gate incomplete');g=group(data[:GATE*768]);prior=old();out={}
 for i,(id,seed,w,external) in enumerate(S):
  x=g[id];birth=snap(x['old_birth']);need(birth==dict(id=id,seed=seed,rng=seed,age=0,demand=0,pending=0,miss=0,seen=0,prev=0,w=[0]*32,weather=external,pos=3,scene=0,wiring=w+48),'birth')
  need(x['old_mid']==x['old_replay_origin']==x['old_override_origin'],'legacy origin')
  for suffix in ('','_aux','_end'):need(x['old_natural'+suffix]==x['old_replay'+suffix],'legacy replay')
  need(x['old_grow']+x['old_natural']==prior[(12*i+1)*768:(12*i+3)*768],'old legacy actions')
  a,b=map(lambda k:base.events(x[k]),('old_natural','old_override'))
  need(a[0]['action']!=b[0]['action'] and all(z['cue']==u['cue'] for z,u in zip(a,b)),'independent-cue negative control')
  out[id]=dict(birth=x['old_birth'][:32].hex(),legacy=True,reproduced=True)
 return out

def check_history(x,i,name):
 y=lambda k:x[name+'_'+k];n=48+(i*3+NAMES.index(name))*8
 need(y('birth')==x['old_birth'] and y('grow')==old()[(n+1)*768:(n+2)*768],(name,'training drift'))
 need(snap(y('mid'))['age']==128 and snap(y('mid'))['pos']==3,'intervention checkpoint')
 for key in ARMS:
  at=lambda k:y(key+'_'+k)
  need(at('origin')==at('overwrite')==y('mid') and at('resume')==at('at144')==at('unchanged144') and at('end')==at('unchanged256'),'checkpoint mutation')
  need(snap(at('end'))['age']==256 and snap(at('at144'))['age']==144,'age')
  for tail in ('','_aux'):
   need(not any(at('a'+tail)[96:]) and not any(at('b'+tail)[672:]),'padding')
   if key=='natural':need(at('a'+tail)[:96]+at('b'+tail)[:672]==y('unbroken'+tail),'reloaded sequence mismatch')
  need(not any(at('probe144')[96:]) and not any(at('probe256')[96:]),'probe overflow')
 need(y('unbroken_end')==y('natural_end'),'unbroken endpoint')
 a,b,c=[y(k+'_a')[:6] for k in ARMS]
 need(b==c and a[0]&15==b[0]&15 and ((a[0]^b[0])&16) and a[1:3]==b[1:3],'intervention misaligned')
 need(y('clutch_a_aux')[4]&63==y('natural_a_aux')[4]&63 and y('override_a_aux')[4]&63!=y('natural_a_aux')[4]&63,'clutch location')
 for key,forced,clutch in [('natural',False,False),('override',True,False),('clutch',True,True)]:
  aux=y(key+'_a_aux')[:96]+y(key+'_b_aux')[:672];normal=y('unbroken_aux')
  for t in range(128):
   k=t*6;v=aux[k+4];need(aux[k:k+4]==normal[k:k+4],'random streams drift')
   need(bool(v&128)==(t==0 and forced) and bool(aux[k+5]&1)==(t==0 and clutch),'non-single override')
   if t:need(aux[k+4]&7==(aux[k-2]>>3)&7,'position lost')

def pilot(data):
 need(len(data)==PILOT*768,'pilot budget');check_history(group(data)[S[0][0]],0,'stable')

def verify(data):
 need(len(data)==len(J)*768,'incomplete');origins=gates(data);g=group(data)
 for i,(id,*_) in enumerate(S):
  for name in NAMES:check_history(g[id],i,name)
 return origins
