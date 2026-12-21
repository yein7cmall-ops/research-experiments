"""Post hoc, never connects to the board. Signed integer replica for four sensory ticks."""
from itertools import combinations,product
from collections import Counter,defaultdict
import json,time,datetime
import schedule as S,evaluate as E
from schedule import ROOT,need,sha
from evaluate import clamp,sign
D=ROOT/'runs'/'short'; P=D/'physical'
I=range(16);R=[1 if not i&2 else -1 for i in I];Dsign=[1-2*(i&1) for i in I]

def write(path,item):
 with path.open('x',encoding='utf8') as f: json.dump(item,f,ensure_ascii=False,indent=1)

def readout(w,x,d,side,r,quiet=False,mask=0):
 h=[0]*16;history=[]
 for t,frame in enumerate(x):
  sources=[(j,sign(a)) for j,a in enumerate(h) if abs(a)>=2 and not mask>>j&1] if t and not quiet else []
  h=[clamp(12*(frame>>i&1)-sign(a)*(abs(a)*3//4)+(sign(sum(w[i][j]*s for j,s in sources)) if sources else 0),-31,31) for i,a in enumerate(h)]
  history.append(h)
 field=[sign(a) if abs(a)>=2 and not mask>>j&1 else 0 for j,a in enumerate(h)]
 active=[(j,v) for j,v in enumerate(field) if v];out=[[],[]]
 for i,row in enumerate(w):
  even=odd=0
  for j,s in active:
   if j&1:odd+=row[j]*s
   else:even+=row[j]*s
  out[0].append(even+odd);out[1].append((even-odd)*Dsign[i])
 v=[sum(a*b for a,b in zip(row,R)) for row in out]
 if side:v.reverse()
 cur=[clamp(20+(2*d-1)*sign(a)*((abs(a)+7)//8),4,38) for a in v]
 return E.decision(cur,r),v,field,out,history

def update(w,res,side,y):
 m,v,field,out,_=res;phase=m^side
 for i,row in enumerate(w):
  target=(2*y-1)*R[i]
  if target*out[phase][i]>8:continue
  for j,s in enumerate(field):
   if s:row[j]=clamp(row[j]+target*s*(Dsign[i]*Dsign[j] if phase else 1),-15,15)

def check(page,w,r,res):
 h,op,age,rng,weights=E.decode(page);m,v,_,out,hist=res
 need(w==weights and rng==r and op==S.SENSE and m==h&1 and v==[E.sg(h>>8,14),E.sg(h>>22,14)] and hist==E.trace(page),'readout drift')
 for j in I:
  word=E.get(page[288+6*j:294+6*j]);need([E.sg(word>>k,10) for k in (0,10)]==[row[j] for row in out],'local drift')

def patterns(c):
 J=c['test'][0]['x'][3];cols=[c['test'][i]['x'][0] for i in (0,1,4,5)]
 xyz=[c[tag][i]['x'][2] for tag,i in [('train',next(i for i,e in enumerate(c['train']) if not e['d'])),('test',0),('fresh',0)]]
 need(sum(xyz)+J==65535 and len(set(xyz))==3,'identity')
 bank=defaultdict(list)
 for bits in combinations(I,4):
  u=sum(1<<j for j in bits);ov=sorted((u&col).bit_count() for col in cols);touch=(u&J).bit_count()
  if ov==[1]*4 and touch<=1:bank['J1' if touch else 'unseenMatched' if u not in xyz else 'KLM'].append(u)
  if not touch and ov==[0,0,2,2]:bank['twoColumns'].append(u)
 need({k:len(v) for k,v in bank.items()}==dict(KLM=3,unseenMatched=78,J1=108,twoColumns=54),'pattern census')
 return J,xyz,bank

def contrib(w,e,field,m):
 phase=m^e['side'];return [field[j]*sum(R[i]*w[i][j]*(Dsign[i]*Dsign[j] if phase else 1) for i in I) for j in I]

def main():
 start=time.perf_counter();raw=(P/'board.bin').read_bytes();digest=E.short(raw)
 need(digest=='9b07e4e4a9e3fcdf32cb8f3aceb984afea6c087abb45fc9d1bcf7fee9055baa5','board hash')
 build=json.loads((D/'build_receipt.json').read_bytes());need(sha(ROOT/'evaluate.py')==build['audit'] and all(sha(ROOT/k)==v for k,v in build['sources'].items()),'source drift')
 sums=defaultdict(Counter);trainTotals=defaultdict(Counter);paired=[];cross=[];details=[];base=defaultdict(Counter);strata=defaultdict(Counter)
 for ci,c in enumerate(S.CASES[8:],8):
  def page(i):
   pos=(ci*S.PAGES+i)*768;return raw[pos:pos+768]
  _,op,n,r,w=E.decode(page(193));need(op==S.SAVE and n==96,'checkpoint')
  J,xyz,bank=patterns(c);K,L,M=xyz
  for t in range(4):base[t].update(E.count(E.simple(c,lambda e:e['x'][t])['test']))
  for quiet in (False,True):
   prefix='noRec/' if quiet else ''
   for label,fillers in {'original':[None],'trainedPair':[None],'zero':[0],'K':[K],'L':[L],'M':[M],**{k:v for k,v in bank.items() if k!='KLM'}}.items():
    for u in fillers:
     z=[]
     for k,e in enumerate(c['test']):
      a,b,orig,_=e['x'];d=e['d'];pat=(orig if label=='original' else xyz[d]) if u is None else u
      res=readout(w,(a,b,pat,J),d,c['layout'],r,quiet);m,v,field,out,hist=res;score=E.result(e,m,v);z.append(score)
      if label=='original':check(page(194+10*k+8*quiet),w,r,res)
      if label=='M' and not quiet:check(page(274+2*k),w,r,res)
      if label in bank:
       key=prefix+label+':'+str(((a&pat).bit_count(),(b&pat).bit_count(),(pat&J).bit_count()));strata[key].update(dict(n=1,**score));continue
      key=(ci,k);paired.append(dict(world=ci,seed=c['seed'],rev=c['rev'],layout=c['layout'],query=k,condition=prefix+label,third=pat,d=d,target=d^e['polarity'],motor=m,scores=v,**score))
      if not quiet and label=='original' and not score['prediction']:
       traces={}
       for name,stim in [('original',orig),('zero',0),('M',M),('trainedPair',xyz[d])]:
        ar=readout(w,(a,b,stim,J),d,c['layout'],r);con=contrib(w,e,ar[2],m);need(sum(con)==ar[1][m],'attribution')
        traces[name]=dict(pattern=stim,motor=ar[0],scores=ar[1],activity=ar[4],originalMotorBySource=con)
       details.append(dict(world=ci,query=k,page=ci*S.PAGES+194+k*10,originalMotor=m,need=d,traces=traces))
     sums[prefix+label].update(E.count(z));sums[prefix+label]['n']+=8
  # Cross identity with exposure, permutation and conditional association on the same random tape.
  for pair in combinations(range(3),2):
   for mode in ('direct','inverse','balanced0','balanced1'):
    wr=[[0]*16 for _ in I];rr=c['rng'];counts=Counter();reference=pair==(0,1) and mode=='direct';actions=0
    for i,e in enumerate(c['train']):
     d=e['d'];t=d^int(mode=='inverse') if not mode.startswith('balanced') else d^(i//8%2)^int(mode[-1]);ix=pair[t];counts[ix,d,e['family'],e['order']]+=1
     x=(*e['x'][:2],xyz[ix],J);out=readout(wr,x,d,c['layout'],rr);actions+=out[0]
     if reference:need(x==e['x'],'reference stimulus');check(page(1+i*2),wr,rr,out)
     update(wr,out,c['layout'],out[0]^e['polarity']);rr=E.next_rng(rr)
     if reference:need(E.decode(page(2+i*2))[3:]==(rr,wr),'training drift')
    need(set(counts.values())==({6} if mode.startswith('balanced') else {12}) and rr==r,'balance')
    if reference:need(wr==w,'endpoint drift')
    for ix,pat in enumerate(xyz):
     z=[];scores=[]
     for k,e in enumerate(c['test']):
      m,v,*_=readout(wr,(*e['x'][:2],pat,J),e['d'],c['layout'],rr);sc=E.result(e,m,v);z.append(sc);scores.append([m,*v])
      role=('balanced' if mode.startswith('balanced') else 'linked') if ix in pair else ('unseenBal' if mode.startswith('balanced') else 'unseenLink')
      if role=='linked':role='matched' if pair[e['d']^int(mode=='inverse')]==ix else 'swapped'
      if k&1:
       for group in (role,role+'/'+'KLM'[ix]):trainTotals[group].update(dict(n=2,pairs=int(z[-1]['both'] and z[-2]['both']),choices=sum(x['choice'] for x in z[-2:]),predictions=sum(x['prediction'] for x in z[-2:])))
     cross.append(dict(world=ci,trainPair=pair,mode=mode,trainingActions1=actions,test=ix,scores=scores,**E.count(z)))
 errors={k:[[x['world'],x['query']] for x in paired if x['condition']==k and not x['prediction']] for k in sorted({x['condition'] for x in paired})}
 report=dict(source='archived FPGA checkpoints + offline counterfactuals; worlds 8..31, zero-based',boardSHA=digest,planSHA=sha(ROOT/'third_plan.json'),scriptSHA=sha(ROOT/'third.py'),finished=datetime.datetime.now().astimezone().isoformat(),seconds=round(time.perf_counter()-start,3),singleTick=base,fixed=sums,failedPrediction=errors,overlap=strata,retraining=trainTotals,traces=details)
 folder=ROOT/'runs'/'third';folder.mkdir();write(folder/'paired.json',paired);write(folder/'cross.json',cross);write(folder/'report.json',report)
 for k in ('seconds','singleTick','fixed','failedPrediction','retraining'):print(k,json.dumps(report[k]))
 print('example',[(x['page'],[v['scores'] for v in x['traces'].values()]) for x in details])
if __name__=='__main__':main()
