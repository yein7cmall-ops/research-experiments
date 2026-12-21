"""Offline only. Verify the wire, boundary counters, state references and read-only probes.
No board operations; index pages from zero. Only scored appearances are counted as experience.
"""
import struct,sys,io,json,time,hashlib
from collections import Counter,defaultdict
from copy import deepcopy
import zstandard as zstd
import acquire as A,model as M,prepare_fast as B
from model import D,P,R,OLD,H,U,need,read,sha,pack
from audit import crc,identity
TAGS=['compat','change','frozen','noise','stay','speed']

def blocks(name):
 with (P/name).open('rb') as f,zstd.ZstdDecompressor().stream_reader(f,read_across_frames=True) as r:
  data=r.read(A.BUDGET+1);need(0<len(data)<=A.BUDGET,'uncompressed limit')
 return data

def load_state(cp):
 need(cp['version']=='F01-v1' and cp['parent']==M.ANCHOR and cp['branch'] in TAGS,'wrong version')
 key=cp['wref'];need(len(key)==64 and all(x in '0123456789abcdef' for x in key),'invalid reference')
 path=P/(key+'.w16');need(sha(path)==key,'weight drift')
 s=M.initial(cp['branch']);s.update({k:cp[k] for k in M.state_fields(bytes(768))});s['changed']=s['t']>320
 s['w']=list(struct.unpack('<256h',path.read_bytes()));need(s['mode']==M.initial(cp['branch'])['mode'] and M.encode(s),'bad mount')
 return s

def decode_mount(packets):
 need([op for op,p in packets]==list(range(224,241)),'mount sequence')
 t,r,w,bits,body,noise,magic=struct.unpack('<IHHIHII',packets[-1][1]);need(magic==M.TAG and body<4096,'mount version')
 return dict(id=H.IDENT,t=t,rng=r,weather=w,stock=[bits>>(4*i)&15 for i in range(8)],reserve=body&31,pos=body>>5&7,demand=body>>8&1,mode=body>>9,noise=noise,changed=t>320,w=list(struct.unpack('<256h',b''.join(p for op,p in packets[:16]))))

def checks():
 r=read(P/'receipt.json');need(r['ok'] and r['restored'] and r['pilot'] and r['verified']==r['originalChecks']==2151 and r['netSession']<=120,'incomplete trial')
 need(r['parent']==M.ANCHOR and r['build']==A.BUILD==sha(D/'build_receipt.json') and r['runner']==sha(R/'acquire.py'),'runner drift')
 for f,h in r['files'].items():need(sha(P/f)==h,'changed file '+f)
 for f,h in read(OLD/'receipt.json')['files'].items():need(sha(OLD/f)==h,'changed baseline '+f)
 back=read(P/'recovered.json');prior=read(OLD/'recovered.json')['receipt'];load=read(P/'load.json');build=read(D/'build_receipt.json')
 for k in ('sbit','svf'):need(prior[k]==back['receipt'][k] and load[k]==build['bit' if k=='sbit' else k],'image')
 for x in (back['receipt'],load):need(x['id']==['0x603899']*3 and x['done'] and x['bytes']==9188552,'part')
 bef=read(P/'before.json')['frames'][1:];aft=back['frames'][-2151:];need(len(bef)==2151 and list(map(identity,bef))==list(map(identity,aft)) and r['beforeSweeps']<=back['target']<=r['afterSweeps'],'recovery')
 return r

def wire(r):
 stream=io.BytesIO(blocks('wire.zst'));last=0;sn=None;sig=hashlib.sha256();nframes=0
 def pair(tag,packet):
  nonlocal sn,last,nframes
  begin,end,n,k,code,i=struct.unpack(A.FORMAT,stream.read(struct.calcsize(A.FORMAT)));need(TAGS[i]==tag,'branch tag')
  tx,rx=A.restore_packet(P,code,stream.read(n),stream.read(k),tag);num=int.from_bytes(tx[3:5],'little')
  need(crc(tx) and crc(rx) and len(rx)==(775 if packet else 7) and begin>=last and end>=begin and (sn is None or num==sn+1),'wire CRC, sequence or time')
  need(tx[:3]==(b'CX3' if packet else b'CX?') and tx[5:-2]==packet and rx[:5]==b'CY'+tx[2:5],'wire command')
  last=end;sn=num;nframes+=1;sig.update(tx+rx);return rx[5:-2],begin,end
 for _ in range(3):pair('compat',b'')
 for index,(tag,op,p) in enumerate(A.transaction_list()):
  body,begin,end=pair(tag,M.S.base.tx(op,p));yield index,tag,op,p,body,begin,end
 pair('speed',b'');need(not stream.read() and nframes==r['records'] and index+1==r['pages'],'unread data');r['reconstructedIO']=sig.hexdigest()

def probe_values(page,p,tag,t):
 pos=p[0]&7;a=p[0]>>3&1;l=p[0]>>4&1
 q=[M.E.sg(M.word(page,k),32) for k in [10,11]];h=M.word(page,12)
 # A probe after t completed episodes receives NO feedback. Measure both: retention
 # of the block just completed (input age t-1) and the next block (input age t).
 # At the anchor score against the incoming novel regime. Noise has no fixed target.
 mode=TAGS.index(tag)-1
 def left(age):return M.feedback(pos,age,mode,l,0) if not (tag=='noise' and l) else None
 pol=left(max(4446,t-1));nextpol=left(t)
 pred=[int(x>0) if x else None for x in q]
 def match(y):return None if y is None else pred==[y,1-y]
 return dict(pos=pos,ready=a,lit=l,scores=q,predictions=pred,expectedLeft=pol,correct=match(pol),nextLeft=nextpol,nextCorrect=match(nextpol),choice=2 if h&2 else h&1,explore=bool(h&4))

def decode_event(page,k,age,index):
 raw=[M.word(page,16+4*k+i) for i in range(4)];a,b,c,d=raw;sc=[M.E.sg(x,32) for x in (b,c)];m=a&1;rest=bool(a&2)
 return dict(page=index,slot=k,t=age+1+(a>>32),pos=a>>8&7,ready=a>>5&1,lit=a>>6&1,need=a>>4&1,power=a>>14&31,rng=b>>32,weather=c>>32,explore=bool(a&4),motor=2 if rest else m,scores=sc,observed=None if rest else a>>3&1,correct=bool(a>>24&1),update=bool(a&128),acquired=bool(a>>25&1),edge01=[M.E.sg(d,16),M.E.sg(d>>16,16)])

def effect(matrix,e):
 h,vals,drive,_=H.predict(dict(w=matrix,rng=e['rng'],reserve=e['power'],demand=e['need']),M.sense(e['pos'],e['ready'],e['lit']))
 return dict(motor=2 if h&16 else h&1,scores=vals,drive=drive)

def chain(events):
 # Test single-update necessity and sufficiency at the later real observation, not a new board run.
 history=[];state=M.initial('change');w=state['w'];out=[]
 for e in events:
  if e['lit'] and e['motor']!=2 and not e['explore'] and e['correct'] and e['observed']==e['need']:
   now=effect(w,e);need(now['scores']==e['scores'] and now['motor']==e['motor'],'matched state')
   for j,(q,pre,post) in enumerate(history):
    if not q['lit'] or q['correct'] or q['motor']==e['motor'] or q['need']!=e['need'] or q['pos']!=e['pos'] or q['ready']!=e['ready'] or (q['t']<=5470)!=(e['t']<=5470):continue
    before=effect(pre,e);after=effect(post,e);without=effect([x-b+a for x,a,b in zip(w,pre,post)],e)
    if before['motor']!=q['motor'] or after['motor']!=e['motor'] or without['motor']!=q['motor']:continue
    loc=max(range(256),key=lambda i:abs(post[i]-pre[i]));out.append(dict(trigger=q,later=e,editsBetween=len(history)-j-1,weight=dict(pre=loc%16,post=loc//16,old=pre[loc],new=post[loc]),fixedLaterConditions=dict(actual=now,before=before,after=after,removeOneUpdate=without)))
  if e['update']:
   before=w;v=U.trace(M.sense(e['pos'],e['ready'],e['lit']));a=H.matrix(dict(w=w));U.update(a,v,e['motor'],e['observed']);w=a.ravel().tolist();need([before[1],w[1]]==e['edge01'],'edge')
   history.append((e,before,w))
 return sorted(out,key=lambda x:(x['trigger']['explore'],x['editsBetween'],x['later']['t']))

def summarize_probes(probes):
 result={}
 for tag,stages in probes.items():
  result[tag]={}
  for t,rows in stages.items():
   need(len(rows)==20,'probe count');d={}
   for lit in (0,1):
    for ready in (0,1):
     a=[x for x in rows if x['lit']==lit and x['ready']==ready];d[('lit' if lit else 'ordinary')+str(ready)]={x['pos']:x['correct'] for x in a}
   d['retainedBoth']=sum(all(d['ordinary'+str(i)][p] for i in (0,1)) for p in range(8));result[tag][t]=d
 return result

def audit():
 r=checks();raw=B.preflight();nrtl=len(raw)//768;cb=M.legacy_observer();probes=defaultdict(lambda:defaultdict(list));events=defaultdict(list);totals=defaultdict(Counter);stage=defaultdict(Counter);timing=[];states={};refs={};firstspeed=None;prev=None;nextFrom=None;countsByHalf=defaultdict(Counter)
 cps=[json.loads(x) for x in blocks('checkpoints.zst').splitlines()];points={x['page']:x for x in cps};need(len(points)==len(cps),'duplicate checkpoint')
 lastcp=None;continued=False;matched=0
 for i,tag,op,p,page,begin,end in wire(r):
  if tag!=prev:s=M.initial(tag);cache={};prev=tag;wkey=None
  if i<nrtl:need(page==raw[768*i:768*i+768],('RTL',i))
  oldAge=s['t'];M.validate(s,op,p,page,cache,cb if tag=='compat' else None)
  if op==240:need(M.digest(M.legacy(s))==M.ANCHOR or tag=='compat','anchor')
  if op==242:
   wkey=M.E.short(M.image(s));refs[tag+':'+str(s['t'])]=wkey
   if tag=='compat' and s['t']==4446:need(M.digest(M.legacy(s))==M.ANCHOR,'legacy endpoint')
  if op==243:
   row=probe_values(page,p,tag,s['t']);row.update(page=i);probes[tag][s['t']].append(row)
  if op==241:
   c=M.counts(page);totals[tag].update(c);need(c['cycles']==778*c['steps']+512*c['moves'] and c['overflow']==0,'step/cycle discrepancy')
   if c['updates']:wkey=None
   if tag=='speed':
    if not timing:firstspeed=c
    timing.append([begin,end]);need(r['startNs']<=begin<=end<=r['endNs'],'timed envelope')
    if len(timing)%96==0:print('verified FPGA blocks',len(timing),totals[tag]['steps'],flush=True)
    if len(timing)==192:nextFrom=i
    if nextFrom==i-1:
     recovered=decode_mount(list(M.mount(load_state(points[i-1]))));M.validate(recovered,op,p,page,{});need(recovered==s,'resume block');continued=True
   if tag in TAGS[1:5]:
    need(c['steps']==M.u16(M.word(page,9)),'missing decision detail')
    half=1 if oldAge<5470 else 2;countsByHalf[tag+str(half)].update(c)
    for k in range(c['steps']):
     e=decode_event(page,k,oldAge,i)
     if e['lit'] and e['motor']!=2:events[tag].append(e)
  if i in points:
   need(op in (241,242) and points[i]==A.savepoint(tag,page,wkey,i),'journal reference')
   cp=load_state(points[i]);need(cp==s and decode_mount(list(M.mount(cp)))==s,'checkpoint codec');matched+=1
   # Frozen segments reference their last verified matrix instead of sending another copy.
   if tag=='frozen' and s['t'] in (5470,6494):refs[tag+':'+str(s['t'])]=points[i]['wref']
  states[tag]=dict(age=s['t'],digest=M.digest(M.legacy(s)),versioned=M.digest(s),lastPage=i)
 need(matched==len(cps) and continued and r['counts']==totals['speed'] and r['lastStep']==states['speed']['age'] and r['steps']==sum([2048]+[4096]*(r['blocks']-1)),'counter reconciliation')
 need(r['elapsed']>0 and abs((r['endNs']-r['startNs'])/1e9-r['elapsed'])<0.1,'clock mismatch')
 for tag in TAGS[1:5]:
  need(len(events[tag])==totals[tag]['active'] and sum(x['correct'] for x in events[tag])==totals[tag]['activeCorrect'],'opportunity tally')
  need(all(e['ready'] for e in events[tag]),'holdout leakage')
 if len(events['change'])!=0:
  # Include intervening ordinary updates if any, not just illuminated encounters.
  full=[]
  for i,(tag,op,p) in enumerate(M.schedule()):
   if tag=='change' and op==241:
    page=raw[i*768:i*768+768];n=M.counts(page)['steps'];age=M.state_fields(page)['t']-n
    full.extend(decode_event(page,k,age,i) for k in range(n))
  pairs=chain(full)
 else:pairs=[]
 q=summarize_probes(probes);test=q['change'];anchor,half,last=[test[t] for t in (4446,5470,6494)]
 # Stay and change can BOTH be correct at 6494: their mappings differ.
 def lit_preds(tag,t):return {x['pos']:x['predictions'] for x in probes[tag][t] if x['lit'] and x['ready']}
 mid=lit_preds('change',5470);finish=lit_preds('change',6494);stable=lit_preds('stay',6494)
 corrected=mid[2]==finish[2] and mid[5]==finish[5][::-1] and mid==stable
 passes=dict(newRelation=not all(anchor['lit1'].values()) and all(half['lit1'].values()),revised=all(half['lit1'].values()) and all(last['lit1'].values()) and corrected,heldOut=all(all(z['lit0'].values()) for z in (half,last)),retained=min(z['retainedBoth'] for z in (half,last))>=7,frozenFails=not all(all(q['frozen'][t]['lit1'].values()) for t in (5470,6494)),choiceEvidence=bool(pairs))
 seconds=r['elapsed'];cpu=totals['speed']['cycles']/50_000_000;rate=r['steps']/seconds;size=r['timedBytes']+r['timedCheckpoints'];prior=read(OLD/'receipt.json');wait=(timing[-1][1]-timing[0][0])/1e9
 speed=dict(steps=r['steps'],seconds=seconds,wireInterval=wait,rate=rate,ratio=rate/prior['rate'],per20minEstimate=rate*1200,cyclesSecondsAt50MHz=cpu,otherSeconds=seconds-cpu,uartMinimumAt1Mbps=r['blocks']*1343/100000,stepsPerSecondWithoutTransportAt50MHz=r['steps']/cpu,bytesIncrements=size,wireBytes=r['timedBytes'],checkpointBytes=r['timedCheckpoints'],estimated20minMiB=size*1200/seconds/2**20,rawTimedUART=r['blocks']*1343,oldBytesPerStep=prior['timedBytes']/prior['steps'],rateChangeDetailed=2048/r['detailedSeconds']['change'],netSession=r['netSession'],includingGuard=r['wall'],acquisitionDirectoryBytes=M.size(P))
 result=dict(protocol='F01-v1; age absolute, UART page and slot zero-based; growth, speed and controls fork independently after 4446',source='FPGA; choices/scores logged before feedback, complete detailed growth pages, stable blocks reconciled offline. Counterfactuals are offline only.',parent=M.ANCHOR,wireSHA=sha(P/'wire.zst'),checkpointSHA=sha(P/'checkpoints.zst'),runner=r['runner'],verified=dict(pages=r['pages'],rtlPages=nrtl,wireHash=r['reconstructedIO'],legacySteps=4446,checkpoints=matched,resumeNextBlock=continued,weightsStored=len(list(P.glob('*.w16'))),restored=r['verified'],sweeps=[r['beforeSweeps'],r['afterSweeps']]),speed=speed,stableFirst2048=firstspeed,totals=totals,phases=countsByHalf,states=states,gates=passes,probeSummary=q,probes=probes,causalPairs=len(pairs),examples=pairs[:3],activeEvents=events)
 # Assert matched states before the fork and a different sign pair after it.
 need(refs['change:5470']==refs['stay:5470'] and refs['frozen:6494']==refs['change:4446'] and refs['speed:1575262']==refs['change:4446'],'matched weights')
 need(all(x['ready'] for x in full if x['lit']),'untrained combinations')
 result.update(auditVersion=2,scoringNote='No-feedback probes at 5470 have two labels: correct scores steps 4447..5470, nextCorrect scores 5471 onwards. Stay and change targets differ after the switch. Noise has no deterministic lit target.',weightRefs=refs,pairedPredictions=dict(before=mid,after=finish,unchangedControl=stable),wireOnlyAndCheckpointsPerStep=size/r['steps'],maxBlocksAllowed=A.SPEED_BLOCKS)
 need(len(pack(result))<1<<20,'analysis size cap');out=R/'evidence.json'
 if out.exists():need(read(out)==json.loads(pack(result)),'report drift')
 else:H.T.write(out,result)
 print('speed',speed);print('verified',result['verified']);print('gates',passes,'paired examples',len(pairs));print('first pair',pairs[:1]);print('change probes',test);print('control at final',q['stay'][6494]);print('by half',dict(countsByHalf));print('published',sha(out))
if __name__=='__main__':audit()
