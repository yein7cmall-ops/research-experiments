"""S01-select-1. Single foreground process, no UART, no configuration interface."""
import datetime,json,struct,time,random,shutil,subprocess,sys
from itertools import product
from collections import Counter,defaultdict
import third as T, schedule as S, evaluate as E
from schedule import ROOT,need,sha
F=ROOT/'runs'/'select1';plan=ROOT/'selection_plan.json'
need(sha(plan)=='c82646a8e3713a08bb71d0e458edf7bad4f98290bb9c7036faf42cf176820623' and sha(ROOT/'third.py')=='4bb44ef68994a0e9e0576d4698595e2f7729cf8d6dd39c956ed25c9caf7a773b','locked plan / model')

def world(index,h):
 seed=5101+index;rev=[0,1,1,0][index];side=index//2;r=random.Random(seed);wire=r.sample(range(16),16)
 code=lambda cells:sum(1<<wire[i] for i in cells)
 rows=[code(range(4*i,4*i+4)) for i in range(4)];cols=[code(range(i,16,4)) for i in range(4)]
 ends=[code(4*i+((i+j)%4) for i in range(4)) for j in range(2)]
 def probes(hold):
  for c,d,b,z in product(range(4),range(2),range(2),range(2)):
   g=(c&1)^h;pol=(z if g else b)^(c>>1)^rev^side
   yield dict(x=(rows[c],cols[b],cols[2+z],ends[(c>>1)^(c&1)^hold]),d=d,side=side,polarity=pol,g=g,c=c,b=b,z=z)
 queries=list(probes(1));seen=list(probes(0));train=[];rng=r.randint(1,65535)
 for _ in range(3):
  seq=seen[:];r.shuffle(seq);train.extend(seq)
 need(not {e['x'] for e in seen}&{e['x'] for e in queries},'overlap')
 for seq in (seen,queries):
  for t in range(4):
   groups=defaultdict(Counter)
   for e in seq:groups[e['x'][t],e['d']][e['d']^e['polarity']]+=1
   need(all(v[0]==v[1]>0 for v in groups.values()),'single tick shortcut')
 return dict(seed=seed,h=h,rev=rev,layout=side,rng=rng,train=train,test=queries,seen=seen,position=queries,fresh=queries)

def score(probes,ans):
 stats=Counter(n=len(ans),choices=sum(a['choice'] for a in ans),predictions=sum(a['prediction'] for a in ans),unknown=sum(a['unknown'] for a in ans),groups=0,choiceGroups=0,predictionGroups=0,strictUseful=0,strictIrrelevant=0)
 good=[]
 for j in range(0,32,4):
  q=ans[j:j+4];g=probes[j]['g'];ok=all(a['both'] for a in q);good.append(int(ok))
  stats['groups']+=ok;stats['choiceGroups']+=all(a['choice'] for a in q);stats['predictionGroups']+=all(a['prediction'] for a in q)
  stats['strictUseful' if g else 'strictIrrelevant']+=ok
  if 'motor' not in q[0]:continue
  for label,pairs in [('Z',[(0,1),(2,3)]),('B',[(0,2),(1,3)])]:
   useful=int(label=='Z')==g;role=label+('Useful' if useful else 'Irrelevant')
   for i,k in pairs:
    a,b=q[i],q[k];need((probes[j+i]['polarity']!=probes[j+k]['polarity'])==useful,'bad intervention')
    stats[role+'Flip']+=a['motor']!=b['motor'];stats[role+'BothPredicted']+=a['prediction'] and b['prediction'];stats[role+'Pairs']+=1
    stats[role+'ScoreShift']+=sum(abs(v-u) for v,u in zip(a['scores'],b['scores']))
 return dict(stats),good

def run(c,cmd,old=False):
 metrics={};cases={};choices=[];explore={};rng0=c['rng'];ids=[]
 def emit(op,p=b'',pol=0,res=None):
  if cmd is not None:cmd.append((op,p,pol,r,[row[:] for row in w],res,age))
 def sense(e,quiet=False):
  x,d,side=e['x'],e['d'],e['side'];res=T.readout(w,x,d,side,r,quiet)
  emit(S.SENSE,struct.pack('<5HB',*x,0,d+2*side+4*quiet),0,res);return res
 def test(tag,questions,quiet=False):
  rows=[];explore[tag]=int(r>>7&7==0)
  for e in questions:
   m,v,*_=sense(e,quiet);emit(S.CANCEL);rows.append(dict(motor=m,scores=v,**E.result(e,m,v)))
  cases[tag]=rows
  if not old:metrics[tag],good=score(questions,rows)
  if tag=='hold':ids.extend(good)
 for freeze in ([False] if old else [False,True]):
  r=rng0;age=0;w=[[0]*16 for _ in range(16)];emit(S.NEW,struct.pack('<H',r))
  if not freeze and not old:test('birth',c['test'])
  for i,e in enumerate(c['train']):
   res=sense(e);y=res[0]^e['polarity']
   if not freeze:T.update(w,res,e['side'],y);choices.append(res[0])
   r=E.next_rng(r);age+=1;emit(S.RESULT,bytes([2*freeze]),e['polarity'])
   if i==31 and not freeze and not old:test('step32',c['test'])
  if old:
   e=c['test'][2];J,xyz,_=T.patterns(c);K,L,M=xyz;need(e['x'][2]==K,'old K')
   test('old',[dict(e,x=(*e['x'][:2],p,J)) for p in (K,0,M,L)])
  elif freeze:test('frozen',c['test'])
  else:
   test('hold',c['test']);test('seen',c['seen']);test('noRec',c['test'],True)
 if old:return cases
 for key,ticks in {'C':[0],'B':[1],'Z':[2],'J':[3],'CB':[0,1],'BZ':[1,2],'CZ':[0,2],'CBZ':[0,1,2]}.items():
  a=E.simple(c,lambda e:tuple(e['x'][t] for t in ticks))['test'];metrics[key]=score(c['test'],a)[0]
 z=metrics['hold'];passed=min(z['strictUseful'],z['strictIrrelevant'])>=3 and z['ZUsefulFlip']>=6 and z['ZIrrelevantFlip']<=2 and z['groups']>max(metrics[k]['groups'] for k in ('birth','frozen','C','B','Z','J'))
 return dict(seed=c['seed'],history=c['h'],metrics=metrics,good=ids,passed=passed,trainingAction1=sum(choices),explore=explore,answers=cases,questions=c['test'])

def verify(cmd):
 # test.sv is unchanged. Only feedback pages have testbench-only polarity.
 dest=F/'rtl';dest.mkdir();source=json.loads((T.D/'build_receipt.json').read_bytes())['sources']
 for name in S.project():
  if name.endswith(('.v','.sv','.sh')):
   shutil.copyfile(ROOT/name,dest/name);need(sha(dest/name)==source[name],'RTL drift')
 with (dest/'commands.in').open('x') as f:
  for op,p,y,*_ in cmd:
   need(op==S.RESULT or y==0,'leak');print(f'{op:02x}',p.ljust(32,b'\0')[::-1].hex(),y,file=f)
 with (dest/'sim.log').open('xb') as f:subprocess.run(['wsl.exe','--exec','bash','sim.sh'],cwd=dest,stdout=f,stderr=f,check=True,timeout=120)
 raw=S.rtl(dest);need(len(raw)==768*len(cmd),'page count');sense=0;actual=None
 for i,(op,p,pol,r,w,res,n) in enumerate(cmd):
  page=raw[i*768:i*768+768];h,echo,age,rng,W=E.decode(page);need((op,n,r,w)==(echo,age,rng,W),('state mismatch',i))
  if op==S.SENSE:
   T.check(page,w,r,res);sense+=1;actual=h&1
   need(E.check_steps(page,p,w)[-1]==res[1],'reconstruction')
  elif op==S.RESULT:need(actual==h&1 and h>>1&1==actual^pol and h>>2&1==p[0]>>1,'feedback')
 return dict(pages=len(cmd),decisions=sense,rtlSHA=E.short(raw),commandSHA=sha(dest/'commands.in'),source='same RTL: 5101 histories 0 and 1, 4102 rev0 layout0 K zero M L; no hardware')

def main():
 start=time.perf_counter();F.mkdir();cmd=[];rows=[];tot=defaultdict(Counter);passed=[]
 for i in range(4):
  worlds=[world(i,h) for h in (0,1)]
  for tag in ('train','test'):
   need(all((a['x'],a['d'],a['side'])==(b['x'],b['d'],b['side']) and a['g']!=b['g'] for a,b in zip(*(c[tag] for c in worlds))),'different stimuli')
  for c in worlds:
   row=run(c,cmd if i==0 else None);rows.append(row)
   for name,metric in row['metrics'].items():tot[name].update(metric)
  a,b=rows[-2:];joint=sum(x*y for x,y in zip(a['good'],b['good']));passed.append(dict(seed=c['seed'],both=joint,passed=bool(a['passed'] and b['passed'] and joint>=6)))
 old=run(S.CASES[12],cmd,True);need([a['scores'] for a in old['old']]==[[-184,-88],[-320,224],[-256,160],[-240,272]],'counterfactual reference')
 meta=dict(plan=sha(plan),script=sha(ROOT/'select_test.py'),model=sha(ROOT/'third.py'),source='offline integer model and offline table controls',seconds=round(time.perf_counter()-start,3),totals=tot,byWiring=passed,weak=sum(a['passed'] for a in passed)>=3,oldCheck=old)
 T.write(F/'simulation.json',dict(meta,rows=rows));print('offline seconds',meta['seconds'],passed);print('training actions 1',[r['trainingAction1'] for r in rows]);print('exploration',[r['explore'] for r in rows]);print(json.dumps(tot))
 need(len(cmd)==2*(2+2*192+6*64)+201,'RTL budget')
 t=time.perf_counter();rtl=verify(cmd);rtl.update(seconds=round(time.perf_counter()-t,3),finished=datetime.datetime.now().astimezone().isoformat(),simulationSHA=sha(F/'simulation.json'));T.write(F/'verification.json',rtl);print(rtl)
if __name__=='__main__':main()
