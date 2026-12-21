"""Read-only evidence checker; optional post-hoc same-source RTL of actual challenges. No device access."""
import io,json,struct,sys,time,hashlib
from collections import Counter
from pathlib import Path
import zstandard as zstd
import experiment as X,build_relay as K
from experiment import R,D,P,S,E,read,write,sha,pack,need
from audit import crc,identity
POST=R/'post'

def guard():
 r=read(P/'receipt.json');need(r['ok'] and r['restored'] and r['smallPassed'] and r['verified']==r['originalChecks']==2151 and r['pages']==135 and r['teachers']==r['cut']==r['locked']==27 and r['sessionWall']<=120,'no complete result')
 need(r['runner']==sha(R/'board_relay.py') and r['build']==sha(D/'build_receipt.json'),'drift')
 for name,h in r['files'].items():need(sha(P/name)==h,'file '+name)
 back=read(P/'recovered.json');old=read(X.guard_model.P/'recovered.json')['receipt'];load=read(P/'load.json');build=read(D/'build_receipt.json')
 for key in ('sbit','svf'):need(old[key]==back['receipt'][key] and load[key]==build['bit' if key=='sbit' else key],'image mismatch')
 for im in [back['receipt'],load]:need(im['done'] and im['bytes']==9188552 and im['id']==['0x603899']*3,'part')
 pre=read(P/'before.json')['frames'][1:];aft=back['frames'][-2151:];need(len(pre)==2151 and list(map(identity,pre))==list(map(identity,aft)) and r['beforeSweeps']<=back['target']<=r['afterSweeps'],'recovery')
 return r

def wire():
 r=guard();sim=K.preflight();timeline=[json.loads(x) for x in (P/'timeline.jsonl').read_bytes().splitlines()];need(len(timeline)==108,'timing receipts')
 with (P/'wire.zst').open('rb') as f,zstd.ZstdDecompressor().stream_reader(f,read_across_frames=True) as reader:
  data=reader.read(4*1024*1024+1);need(len(data)==135*1363+4*34,'wire length')
 f=io.BytesIO(data);sn=None;prev=0;times=[];questions=[];raw=bytearray();draws={};allcases=X.cases()
 def exchange(packet=b''):
  nonlocal sn,prev
  t,end,n,m=struct.unpack('<QQHH',f.read(20));tx=f.read(n);rx=f.read(m);s=int.from_bytes(tx[3:5],'little')
  need(crc(tx) and crc(rx) and (sn is None or s==sn+1) and prev<=t<=end and n==(568 if packet else 7) and m==(775 if packet else 7),'wire serial, CRC or clock')
  need(tx[:3]==(b'CX3' if packet else b'CX?') and tx[5:-2]==packet and rx[:5]==b'CY'+tx[2:5],'wire input or response')
  sn=s;prev=end;return rx[5:-2],t,end
 for _ in range(3):exchange()
 for k,c in enumerate(allcases):
  a,b,d,e=timeline[4*k:4*k+4];need([x['label'] for x in [a,b,d,e]]==['teacher','erased','fresh' if c['variant']=='base' else 'matched','committed'] and all(x['k']==k for x in [a,b,d,e]),'milestones')
  q=d['challenge'];X.valid_questions(q);pair=c['pair'];questions.append(q)
  if c['variant']=='base':draws[pair]=q
  need(q==draws[pair],'reverse mismatch')
  p=[];ticks=[]
  for j,(op,payload) in enumerate(X.sequence(c,q)):
   body,t,end=exchange(S.base.tx(op,payload));p.append(body);ticks.append((t,end));n=5*k+j
   if j<4:need(body==sim[n*768:(n+1)*768],'preflight difference')
   raw.extend(body)
  need(X.teacher_gate(c,p)['score']==a['score']==28 and X.fence(c,p),'phase checks')
  need(ticks[1][1]<=a['ns']<=ticks[2][0] and ticks[3][1]<=b['ns']<=d['ns']<=ticks[4][0] and ticks[4][1]<=e['ns'],'ordering')
  need(E.short(p[3])==b['snapshot'] and E.short(p[4])==e['page'] and p[3][6:96]==p[4][6:96],'B changed')
  times.append(dict(case=k,teacherReply=ticks[1][1],teacherVerified=a['ns'],firstComm=ticks[2][0],cutReply=ticks[3][1],cutVerified=b['ns'],challengeLogged=d['ns'],challengeSent=ticks[4][0],decisionReply=ticks[4][1],decisionSealed=e['ns']))
 exchange();need(not f.read() and len(draws)==13,'trailing inputs')
 return r,allcases,questions,bytes(raw),times

def baseline(c,q,stream):
 # Simple reference equivalence table. No teacher evidence or candidate answer as input.
 groups=[set() for _ in range(12)]
 for x in stream:groups[x//4].add(x%4)
 need(all(len(g)==2 for g in groups),'invalid reference classes')
 return sum(int((d^int(groups[i]!=groups[j]))==d^X.answer(c['mask'],i,j)) for i,j,d in q)

def save(name,obj):
 f=R/name
 if f.exists():need(read(f)==json.loads(pack(obj)),'different result: '+name)
 else:write(f,obj)

def main():
 r,cases,q,raw,times=wire()
 if not POST.exists():same=K.simulate(POST,cases,q)
 else:same=K.check(POST,cases,q)
 need(raw==same and read(POST/'rtl.json')['rawSHA']==E.short(raw),'FPGA vs RTL mismatch')
 rows=[];simple=[];erased=[]
 for k,c in enumerate(cases):
  pages=[raw[(k*5+i)*768:(k*5+i+1)*768] for i in range(5)]
  z=X.score(c,q[k],pages);rows.append(z)
  if k>=3:
   simple.append(baseline(c,q[k],z['tokens']['normal']))
   erased.append(sum(t['silent']['choice'] for t in z['questions']))
 need(rows[0]['tokens']==rows[2]['tokens'] and rows[0]['retained']==rows[2]['retained'] and all(a[2]!=b[2] for a,b in zip(rows[0]['teacher']['attempts'],rows[2]['teacher']['attempts'])),'complement')
 # The locked aggregator compares the 'silent' response dictionaries, but the
 # original caller included the external grade in each one. Use raw output fields
 # only for the invariance check, leaving all frozen grading/counts untouched.
 audit_inputs=[];unchanged=0
 for z in rows:
  prompts=[dict(v,silent={k:v['silent'][k] for k in ('score','motor')}) for v in z['questions']]
  audit_inputs.append(dict(z,questions=prompts))
 for a,b in zip(rows[3::2],rows[4::2],strict=True):
  for v,w in zip(a['questions'],b['questions'],strict=True):
   need(v['silent']['choice']+w['silent']['choice']==1 and v['target']!=w['target'],'incorrect reversal grading')
   need(all(v['silent'][k]==w['silent'][k] for k in ('score','motor')),'silent response leakage');unchanged+=1
 summary=X.whole(audit_inputs);summary['silentRawMatches']=unchanged
 summary['auditNote']='Anti-leak test compares raw motor and scores, not grades. Each paired silent motor has exactly one correct grade. Frozen scoring thresholds unchanged.'
 example=rows[3];t=next((t for t in example['questions'] if t['normal']['strict'] and not t['silent']['choice'] and not t['shuffle']['choice']),example['questions'][0]);slot=example['questions'].index(t)
 trace=dict(pair=1,variant='base',pagesZeroBased=dict(train=15,teacherCheck=16,communication=17,cut=18,test=19),slotZeroBased=slot,promptAndResponse=t,byItem={})
 for i in (t['x'],t['y']):
  pairs=[dict(slot=j,symbol=s,bits=format(s,'06b'),reference=12+s%4) for j,s in enumerate(example['tokens']['normal']) if s//4==i]
  trace['byItem'][i]=dict(teacherExperience=[a for a in example['teacher']['attempts'] if a[0]==i],verified=example['teacher']['exam'][i],sent=pairs,listenerBefore=example['initial'][i],listenerAfter=example['retained']['normal'][i])
 deltaKeys=['strict-silent','strict-shuffle','choice-silent','choice-shuffle']
 summary.update(protocol='K01; scoring is offline after session seal and restoration; no oracle during TEST',plan=X.PLAN,assignmentSHA=sha(R/'assignments.json'),wireSHA=sha(P/'wire.zst'),allResponseSHA=E.short(raw),source='FPGA measurements, board decisions; software aggregation only',matchedTestRTL=True,preflightPages=135,formalPages=120,hardwareSeconds=r['sessionWall'],includingProtectionSeconds=r['wall'],restored=r['verified'],teacherFormal=dict(correct=sum(x['teacher']['score'] for x in rows[3:]),n=24*28),simpleTableOffline=sum(simple),complementPilotInvariant=True,deltaCounts={k:sum(v['delta'][k] for v in summary['repeats']) for k in deltaKeys},uncertaintyUnit='12 paired independent starts, two directions and all challenges clustered; percentile bootstrap with 20000 resamples; Wilson on repeat pass rate',episodeTiming=times)
 save('trace.json',trace);save('results.json',summary);save('trials.json',rows)
 print('totals',summary['total'],'delta',summary['deltaCounts'],'CI',summary['clusterCI'],'pass',summary['passed'],summary['wilson'],summary['gate'],'simple',summary['simpleTableOffline'])
 for i in summary['repeats']:print(i['pair'],[(i['totals'][a]['strict'],i['totals'][a]['choice']) for a in X.ARMS],i['passed'])
 print('trace',json.dumps(trace));print('output',sha(R/'results.json'))
if __name__=='__main__':main()
