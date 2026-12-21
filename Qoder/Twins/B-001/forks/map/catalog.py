"""Offline life3 import. Reproduce: python -B -S catalog.py rtl | board"""
import hashlib,sys,json
from analyze import S,D,O,need,physical,read,rows,keep,dump,sha,decode,compare,probes,probe_diff

def archive(source):
 need(source in ('rtl','board'),'source must be explicit');z=O/source;z.mkdir(parents=True,exist_ok=True)
 build=read(D/'build_receipt.json');need(all(sha(D/k)==h for k,h in build['sources'].items()),'unmatched code')
 if source=='board':
  data,meta=physical();dump(z/'frame_index.json',meta)
  for n in ('wire.bin','board.bin','before.json','load.json','replication.json','recovered.json','receipt.json'):keep(z/n,(D/'physical'/n).read_bytes())
 else:
  data=S.sim(D)
  for n in ('commands.in','sim.hex','sim.log'):keep(z/n,(D/n).read_bytes())
 need(hashlib.sha256(data).hexdigest()==build['simSHA'],'mismatched observed words');S.verify(data)
 lookup=S.group(data);traces={};controls={};snapshot_index={};probe_index={};count=0
 for i,(id,key,op,p,src,dst) in enumerate(S.J):
  value=lookup[id][key];folder=z/str(id);env,part=key.split('_',1)
  if op in (S.GET,S.NEW,S.PUT):
   state=S.snap(value);need(state['id']==id,'identity mismatch')
   if op==S.GET:need(state==current,(key,'derived state vs measured state'))
   else:current=state
   origin=key;keep(folder/'snapshots'/(key+'.bin'),value[:32]);snapshot_index[f'{id}/{key}']=dict(page=i,sourceSlot=src,dest=dst,sha=hashlib.sha256(value[:32]).hexdigest(),state=state)
  elif op==S.PROBE:
   controls[id,key]=probes(value,current);probe_index[f'{id}/{key}']=dict(page=i,checks=controls[id,key])
  elif op==S.RUN:
   need(S.J[i+1][1]==key+'_aux','missing world telemetry')
   ev,current=decode(value,lookup[id][key+'_aux'],p,current,i);count+=len(ev)
   for e in ev:e.update(id=id,version='B-001/83',source=source,branch=key,origin=origin,environment=p.hex())
   traces[id,key]=ev;rows(folder/(key+'.jsonl'),ev);origin=key+' last observation'
 need(count==S.TOTAL,'incorrect number of actions')
 dump(z/'snapshots.json',snapshot_index);dump(z/'probes.json',probe_index)
 facts=[];old=[]
 for id,*_ in S.S:
  ref=traces[id,'old_natural'];alt=traces[id,'old_override'];old.append(dict(id=id,comparison=compare(ref,alt)))
  for env in S.NAMES:
   def get(arm):return traces[id,env+'_'+arm+'_a']+traces[id,env+'_'+arm+'_b']
   def case(a,b):
    row=compare(get(a),get(b))
    for t in (144,256):row['probe'+str(t)]=probe_diff(controls[id,env+'_'+a+'_probe'+str(t)],controls[id,env+'_'+b+'_probe'+str(t)])
    return row
   base,act,fixed=map(get,S.ARMS)
   # The movement-only contrast holds every other part of the first transition constant.
   u,v=act[0]['afterDerived'],fixed[0]['afterDerived'];need({k for k in u if u[k]!=v[k]}=={'pos'},'not an isolated movement effect')
   need(act[0]['proposed']==base[0]['proposed']==fixed[0]['proposed'] and act[0]['executed']==fixed[0]['executed']!=base[0]['executed'],'not matched')
   need(act[1]['cue']!=base[1]['cue']==fixed[1]['cue'],'no next perception contrast')
   for branch in [base,act,fixed]:
    need(all(not x['forced'] and x['executed']==x['proposed'] for x in branch[1:]),'host control leaked')
   facts.append(dict(id=id,environment=env,total=case('natural','override'),movementOnly=case('clutch','override'),outcomeOnly=case('natural','clutch')))
 def brief(label,arm):
  v=[x[arm] for x in facts]
  return dict(label=label,comparison=arm,pairs=len(v),differentNextCue=sum(x['cue']['first']==129 for x in v),laterCue=sum(x['cue']['count']>1 for x in v),otherLaterProposals=sum(bool(x['unforced']['count']) for x in v),differentWeights=sum(bool(x['weights']['count']) for x in v),
   diffAt144=sum(x['probe144']['decisionsDifferent']>0 for x in v),diffAt256=sum(x['probe256']['decisionsDifferent']>0 for x in v),sameFinal=sum(x['state']['last']!=255 for x in v),
   differentExposureCounts=sum(x['exposureCounts'][0]!=x['exposureCounts'][1] for x in v),differentObjectSet=sum(x['observedObjects'][0]!=x['observedObjects'][1] for x in v))
 sample=lambda name:traces[1001,'stable_'+name+'_a'][:3]
 summary={'old':old,'cases':facts,'first':{name:sample(name) for name in S.ARMS},'contrasts':[brief('所有影响','total'),brief('仅移动改变','movementOnly'),brief('位移按原提议，动作和对应返回改变','outcomeOnly')]}
 if source=='board':
  rtl=read(O/'rtl'/'metrics.json');need(summary['cases']==rtl['cases'] and summary['old']==rtl['old'],'measured scores differ')
 dump(z/'metrics.json',summary)
 index=dict(source=source,version='B-001/83',image=build['bit'],decisions=count,pages=len(S.J),base='Twins/B-001/forks/runs/b01/physical/board.bin',sample='1001、1002、1003、1004，各三种历史；每个起点内配对，不能当作12个独立个体。',
  fields='执行前 rng、external、position、提议、动作翻转、到达位置来自 AUX；线索、两权重、驱动、实际动作和反馈来自主日志。afterDerived 以实测事件重建，核对每个实测快照。环境阶段指令和干预单独记录。t=128 是零起算时刻。',
  limits='探针为同一组8位置×2需求固定请求=0、固定不探索。结果不用作随后学习。轨迹在255截断；未观察到持续合流不代表永久分化。设备只有两种动作，不推断目标、意识或稳定个性。',
  hashes={f.relative_to(z).as_posix():sha(f) for f in z.rglob('*') if f.is_file() and f.name!='index.json'},code={k:sha(S.ROOT/k) for k in ['learn.v','test.sv','plan.json','schedule.py','run_board.py','build_life.py','catalog.py','analyze.py']})
 dump(z/'index.json',index);print(source,count,summary['contrasts']);print('old cue differences',[x['comparison']['cue']['count'] for x in old]);print('first',[(a,[(e['t'],e['position'],e['cue'],e['need'],e['proposed'],e['executed'],e['returned'],e['arrival'],e['gust']) for e in v]) for a,v in summary['first'].items()]);print('first movement',facts[0]['movementOnly'])
if __name__=='__main__':archive(sys.argv[1])
