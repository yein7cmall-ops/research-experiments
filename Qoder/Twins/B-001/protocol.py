"""B-001 trace and state protocol. The host never fills in a motor decision."""
import json, struct, hashlib, time, csv
from pathlib import Path
R=Path(__file__).resolve().parent
PLAN=json.loads((R/'experiment.json').read_bytes())
BIRTH, HALF, CONT, TAIL, DUMP, LOAD=range(160,166)
MAG=b'B001'
def need(ok,why):
 if not ok:raise RuntimeError(why)
def header(cfg,mode=0,fixed=False):
 return MAG+struct.pack('<HHBB',cfg['identity'],cfg['rng'],cfg['wiring']+(0 if fixed else 16*cfg['flip']),mode)
def schedule(cfg):
 h=header(cfg)
 yield 'main',BIRTH,h,0
 yield 'tail',TAIL,MAG,0
 yield 'final',DUMP,MAG,0
 yield 'paused',HALF,h,0
 yield 'mid',DUMP,MAG,1
 yield 'pausedRead',DUMP,MAG,0
 yield 'continue',CONT,MAG,0
 yield 'continueEnd',DUMP,MAG,0
 yield 'different',HALF,header({**cfg,'rng':cfg['rng']^0x4444,'identity':5000}),0
 yield 'differentEnd',DUMP,MAG,0
 yield 'resumeState',LOAD,b'',2
 yield 'resume',CONT,MAG,0
 yield 'resumeEnd',DUMP,MAG,0
 for name,mask in [('hold',2),('cut0',4),('cut2',8),('noRequest',16),('skip136',32)]:
  yield name+'State',LOAD,b'',2
  yield name,CONT,MAG+bytes([mask]),0
 for kind,mode,fixed in [('frozen',1,False),('stable',0,True),('noGoal',16,False)]:
  yield kind+'First',BIRTH,header(cfg,mode,fixed),0
  yield kind+'Last',TAIL,MAG,0
 # Recover the main individual's state at the end, not the last control's state.
 yield 'reloadMain',LOAD,b'',3
 yield 'savedMain',DUMP,MAG,0

def commands():
 for name in ['initial','heldout']:
  for k,op,payload,src in schedule(PLAN[name]):yield name,k,op,payload,src

def tx(op,payload):return (bytes([op])+payload).ljust(561,b'\0')
def write_vectors(path):
 with path.open('x') as f:
  for _,_,op,p,src in commands():print(f'{op:02x}',p.ljust(32,b'\0')[::-1].hex(),src,file=f)

def unpack_hex(path):
 b=b''.join(bytes.fromhex(x)[::-1] for x in path.read_text().splitlines());need(len(b)==len(list(commands()))*768,'wrong simulation length');return b

def unpack(raw):
 need(len(raw)==len(list(commands()))*768,'wrong log size');out={'initial':{},'heldout':{}}
 for n,(name,k,op,p,src) in enumerate(commands()):out[name][k]=raw[n*768:(n+1)*768]
 return out

def snapshot(page):
 need(len(page)==768 and not any(page[24:]) and page[:4]==MAG and page[23]==129,'bad snapshot')
 ident,rng,age,wiring,status=struct.unpack_from('<HHHBB',page,4)
 return dict(identity=ident,rng=rng,age=age,wiring=wiring,demand=status&1,pending=status>>1&1,miss=status>>2&1,seen=status>>3&3,
             weights=list(struct.unpack_from('<8b',page,12)),mode=page[20],seed=int.from_bytes(page[21:23],'little'))

def events(page,offset=0):
 out=[]
 for t,(a,w0,w1,n,d0,d1) in enumerate(struct.iter_unpack('<BbbbBB',page)):
  j=a>>4&1
  out.append(dict(t=t+offset,cue=a&3,need=a>>2&1,request=a>>3&1,action=j,resource=a>>5&1,met=a>>6&1,explore=a>>7,
    w0=w0,w1=w1,selected=(w0,w1)[j],after=n,drive0=d0&63,drive1=d1&63,blocked=d0>>7,frozen=d1>>7))
 return out

def measure(rows):
 hits=sum(e['met'] for e in rows);goals=sum(e['request'] for e in rows)
 return dict(n=len(rows),met=hits,requestsActive=goals,requestStarts=sum(e['request'] and (not i or not rows[i-1]['request']) for i,e in enumerate(rows)),requestsMet=sum(e['request']*e['met'] for e in rows),
  explored=sum(e['explore'] for e in rows),perCue=[ [sum(e['met'] for e in rows if e['cue']==j),sum(e['cue']==j for e in rows)] for j in range(4)])

def audit_one(data,cfg,folder=None):
 d=data
 need(d['main']==d['paused']==d['stableFirst'],'pre-change baseline mismatch')
 need(d['mid']==d['pausedRead']==d['resumeState'] and d['differentEnd']!=d['mid'],'invalid clean restart')
 for k in ['hold','cut0','cut2','noRequest','skip136']:need(d[k+'State']==d['mid'],'branch mismatch '+k)
 need(d['tail']==d['resume']==d['continue'],'resume events diverged')
 need(all(d[x]==d['final'] for x in ['resumeEnd','continueEnd','reloadMain','savedMain']),'final checkpoint diverged')
 for k in ('mid','final'):
  s=snapshot(d[k]);need(s['identity']==cfg['identity'] and s['age']==(128 if k=='mid' else 256) and s['seed']==cfg['rng'] and s['mode']==0,'checkpoint mismatch')
 trajectories={'main':events(d['main']+d['tail'])}
 for k in ['hold','cut0','cut2','noRequest','skip136']:trajectories[k]=events(d['main']+d[k])
 for k in ['frozen','stable','noGoal']:trajectories[k]=events(d[k+'First']+d[k+'Last'])
 # Verify state consists of a single, recurrent learning history. No solving or training by host.
 for label,tr in trajectories.items():
  w=[0]*8;demand=seen=miss=pending=0;rng=cfg['rng']
  for e in tr:
   t,j,a=e['t'],e['cue'],e['action'];phase=t>=128
   no=label=='noGoal' or (label=='noRequest' and phase)
   stopped=label=='frozen' or (label=='hold' and phase) or (label=='skip136' and t==136)
   blocked=phase and ((label=='cut0' and j==0) or (label=='cut2' and j==2))
   wire=cfg['wiring']^(cfg['flip'] if phase and label!='stable' else 0)
   need(j==rng&3 and e['need']==demand and [e['w0'],e['w1']]==w[2*j:2*j+2],('next read',label,t))
   need(e['resource']==(a^(wire>>j&1)) and e['met']==int(e['resource']==demand),('outcome',label,t))
   need(e['blocked']==blocked and e['frozen']==stopped and e['explore']==((rng>>7&7)==0),('control',label,t))
   req=int(not no and (pending or (miss and (seen>>demand&1))))
   need(e['request']==req,('request mismatch',label,t))
   for b in (0,1):
    contribution=0 if blocked else (1 if demand else -1)*w[2*j+b]*(1+req)
    need(e['drive'+str(b)]==17+contribution+(rng>>(2+2*b)&3),('drive',label,t,b))
   if not stopped:w[2*j+a]=max(-6,min(6,w[2*j+a]+(3 if e['resource'] else -3)))
   need(e['after']==w[2*j+a],('write',label,t))
   rng=(rng*2&65535)|((rng>>15^rng>>13^rng>>12^rng>>10)&1)
   seen|=1<<e['resource'];miss=1-e['met'];pending=miss*req;demand^=e['met']
   if label=='main' and t in (127,255):
    s=snapshot(d['mid' if t==127 else 'final']);need(all(s[k]==v for k,v in dict(weights=w,rng=rng,age=t+1,miss=miss,pending=pending,demand=demand,seen=seen,wiring=cfg['wiring']+16*cfg['flip']).items()),'incomplete snapshot')
 main=trajectories['main'];hold=trajectories['hold'];old=trajectories['stable'];frozen=trajectories['frozen']
 def first_diff(branch):return next((e['t'] for e,f in zip(main,trajectories[branch]) if e['action']!=f['action']),None)
 indices={k:first_diff(k) for k in trajectories if k!='main'}
 def witness():
  for e in main[128:]:
   if e['cue']>1 or e['met'] or e['selected']==e['after']:continue
   t=e['t'];n=next((q for q in main[t+1:] if q['cue']==e['cue']),None)
   if n is None:continue
   yield {'failure':e,'nextRead':n,'frozenTwin':hold[n['t']],'readback':n['w'+str(e['action'])]==e['after']}
 trials=list(witness());need(all(x['readback'] for x in trials),'lost learning')
 single=trajectories['skip136']
 need(main[:136]==single[:136] and all(main[136][a]==single[136][a] for a in main[136] if a not in ('after','frozen')),'single intervention drift')
 first=indices['hold'];divergence=None
 if first is not None:
  prev=next((x for x in reversed(main[128:first]) if x['cue']==main[first]['cue'] and x['selected']!=x['after']),None)
  divergence={'priorChange':prev,'normal':main[first],'frozen':hold[first]}
  need(main[first]['need']==hold[first]['need'] and main[first]['request']==hold[first]['request'],'not a matched choice')
 for label,channel in [('cut0',0),('cut2',2)]:
  t=indices[label];need(t is None or main[t]['cue']==channel,'non-specific lesion start')
 segments={k:{'first64':measure(t[:64]),'pre64':measure(t[64:128]),'switch16':measure(t[128:144]),'post64':measure(t[192:]),'post128':measure(t[128:]),'all':measure(t)} for k,t in trajectories.items()}
 succ=lambda t:sum(e['met'] for e in t)
 delta1=succ(main[64:128])-succ(frozen[64:128]);delta2=succ(main[192:])-succ(hold[192:]);
 counts={k:segments[k]['post128']['perCue'][0][0] for k in ('main','cut0','cut2')}
 if folder:
  with (folder/'trace.csv').open('x',encoding='utf-8-sig',newline='') as f:
   writer=csv.DictWriter(f,fieldnames=['branch',*main[0].keys()]);writer.writeheader()
   for name,tr in trajectories.items():writer.writerows(dict(branch=name,**e) for e in tr)
  (folder/'state.bin').write_bytes(d['final'][:24]);(folder/'mid.bin').write_bytes(d['mid'][:24]);
 return dict(id=cfg['identity'],mid=snapshot(d['mid']),end=snapshot(d['final']),measures=segments,firstActionDiff=indices,
  singleWrite={'normal':main[136:138],'suppressed':single[136:138]},matchedDivergence=divergence,firstFailure=trials[0] if trials else None,firstEffect=next((e for e in main[128:] if e['resource']!=old[e['t']]['resource'] and e['action']==old[e['t']]['action']),None),
  gainVsBlank=delta1/64,gainVsFrozenSwitch=delta2/64,cue0Success=counts,
  gates={'acquisition':delta1/64>=.15,'adaptation':delta2/64>=.15,'sameConnections':bool(divergence and divergence['priorChange']),'specificity':counts['cut0']<counts['cut2'] and counts['cut0']<counts['main'],'resume':True},
  scope='Repeated needs are engineered. No claim of novel goal invention or power-cycle retention.')

def score(raw,where=None):
 out={}
 for name,d in unpack(raw).items():
  folder=where/name if where else None
  if folder:folder.mkdir()
  out[name]=audit_one(d,PLAN[name],folder)
 return out
