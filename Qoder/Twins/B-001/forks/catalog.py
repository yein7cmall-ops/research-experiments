"""Archive offline; each physical episode keeps its true start state and raw page address."""
import collections,json,os,hashlib,sys,time,shutil
import evaluate as E,schedule as S
from evaluate import D,sha,dump,load,need
Z=S.B/'lineage'/'life2';P=D/'physical'

def save(path,raw):
 if path.exists():need(path.read_bytes()==raw,'archive drift: '+str(path))
 else:
  with path.open('xb') as f:f.write(raw)
def rows(path,rr):save(path,(''.join(json.dumps(e,ensure_ascii=False,separators=(',',':'))+'\n' for e in rr)).encode())
def decode(data,source,z):
 groups=S.group(data);stats={};lives={};snapshots={};count=0
 for n,(id,name,op,p,src,dst) in enumerate(S.J):
  b=groups[id][name];folder=z/str(id);folder.mkdir(exist_ok=True,parents=True)
  if op in (S.NEW,S.PUT,S.GET):
   actual=S.snap(b);need(actual['id']==id,'identity changed')
   if op==S.GET:need(s==actual,('reconstruction failed',source,id,name))
   else:s=actual
   origin=name;save(folder/(name+'.bin'),b[:30]);snapshots[f'{id}/{name}']=dict(page=n,op=op,originSlot=src,savedSlot=dst,state=actual,sha=hashlib.sha256(b[:30]).hexdigest());continue
  if op==S.RUN:ctrl=p
  rr,s=E.replay_page(b,s,ctrl,n);count+=len(rr)
  if name in ['direct','tail']:branch='reference'
  elif name in ['split','continued']:branch='split'
  elif name=='resumed':branch='mid_recovery'
  else:branch=name.rsplit('_',1)[0]
  item=lives.setdefault((id,branch),[])
  for e in rr:
   e.update(individual=id,version='B-001.life2 0x82',source=source,branch=branch,parentSnapshot=origin,condition=ctrl.hex(),role='reference' if branch=='reference' else 'control' if branch in ('mid_recovery','split') or branch.endswith('_b') else 'fork')
  item.extend(rr);origin=name+' last event'
 need(count==S.TOTAL,'wrong decision count')
 for (id,branch),tr in lives.items():
  need([x['t'] for x in tr]==list(range(128 if branch=='mid_recovery' else 0,256)),'gap in '+branch)
  rows(z/str(id)/(branch+'.jsonl'),tr)
 dump(z/'snapshots.json',snapshots)
 for id,seed,wiring in S.S:
  series=lambda key:lives[id,key]
  ref=series('reference');need([x['raw'] for x in ref]==[x['raw'] for x in series('split')],'split replay drift')
  need([x['raw'] for x in ref[128:]]==[x['raw'] for x in series('mid_recovery')],'restore drift')
  stats[id]={'history':{},'intervention':{}};common=None;anchor=None
  for name in S.NAMES:
   a=series(name+'_a');b=series(name+'_b')
   need([x['raw'] for x in a]==[x['raw'] for x in b],'repetition mismatch')
   tape=[(x['cue'],x['rule'],x['rngDerived'],x['explore']) for x in a[128:]]
   if common is None:common=tape
   need(common==tape,'unmatched common environment')
   hist=[(x['t'],x['cue'],x['rngDerived']) for x in a[:128] if x['cue']<4]
   if anchor is None:anchor=hist
   need(hist==anchor and len(hist)==64,'anchor exposure imbalance')
   need(len(set(x['cue'] for x in a[:128]))==(12 if name=='rich' else 8),'unexpected training breadth')
   need(not {12,13,14,15}.intersection(set(x['cue'] for x in a[:128])),'test identity leak')
   need(all(x['rule']!=wiring^5 for x in a[:128] if x['cue']<4),'test rule leak')
   s=E.metrics(a,wiring)
   # Count concordance when incoming evidence uniquely favors one action at the actual demand.
   w=a[127]['afterStateDerived']['w'];eligible=agree=0
   for x in a[128:160]:
    j=x['cue'];need1=x['need']
    if j not in (0,2) or x['explore'] or w[2*j]==w[2*j+1]:continue
    old=int((w[2*j+1]-w[2*j])*(2*need1-1)>0);eligible+=1;agree+=old==x['action']
   s['entryWeightAgree']=[agree,eligible];s['entryWeights']=w;s['entryRng']=a[128]['rngDerived'];stats[id]['history'][name]=s
  for label,t in [('posthoc',136),('matched',11),('contingent',11)]:
   main=series('contingent_base') if label=='contingent' else ref
   for mode in ['flip','skip']:
    key=label+'_'+mode;tr=series(key);report,curve=E.effect(main,tr,t)
    report.update(first=[{k:x[t][k] for k in ('cue','need','action','returned','address','selected','after','flip','skip')} for x in (main,tr)],last16=sum(x['action'] for x in curve[-16:]))
    stats[id]['intervention'][key]=report
    rows(z/str(id)/(key+'_diff.jsonl'),curve)
  # Establish the historical positive and null effects with the actual absolute step.
  if id in (1001,1002):need(stats[id]['intervention']['posthoc_skip']['action']['first']==(137 if id==1001 else None),'old exception lost')
 dump(z/'metrics.json',stats);return stats

def main(source):
 need(source in ['rtl','board'],'only recorded sources')
 z=Z/source;z.mkdir(parents=True,exist_ok=True)
 if source=='board':
  data,frames=E.packet_check(P);dump(z/'frame_index.json',frames)
  pins={str(p.relative_to(S.B)):sha(p) for p in P.iterdir() if p.is_file()}
  for f in ('board.bin','wire.bin','load.json','receipt.json','replication.json','recovered.json','before.json'):save(z/f,(P/f).read_bytes())
 else:
  data=S.sim(D);pins={str((D/f).relative_to(S.B)):sha(D/f) for f in ('sim.hex','commands.in','sim.log','build_receipt.json')}
  for f in ('sim.hex','commands.in','sim.log'):save(z/f,(D/f).read_bytes())
 S.verify(data);result=decode(data,source,z)
 if source=='board':need(load(Z/'rtl/metrics.json')==load(z/'metrics.json'),'source comparison')
 backup=load(D/'build_receipt.json');only=lambda name:sha(S.ROOT/name)
 index=dict(source=source,version='B-001.life2/82',build=backup['bit'],originals=pins,fileHashes={f.relative_to(z).as_posix():sha(f) for f in z.rglob('*') if f.is_file() and f!=z/'index.json'},
  scripts={k:only(k) for k in ('schedule.py','run_board.py','build_life.py','evaluate.py','catalog.py')},
  branches='1001 是旧主个体出生条件的同源重建，不是从旧终态继续。1002 为旧复验，1003/1004 为新起点。每个目录内 reference 是不中断基线；split、mid_recovery 是复制验证；stable/volatile/rich 下 a 是分支，b 为同史复跑。其他是单次干预的副本，绝不拼接。',
  snapshot='30字节，0x82 版完整行为状态：个体号、随机状态、步龄、随机种子、需求、未决请求、上次未满足、已见返回值、上次动作以及32个4位有符号连接。环境表由当段 condition 单独记录，不属于个体；日志缓存不作为行为记忆。',
  records='raw 为原始6字节；page、word 指向源包。每一步 cue/need/action/returned/两条读值w0和w1/写后after/驱动/干预标志来自记录。时刻按0起算，快照age为已完成步数。随机状态、接线、未选连接与状态差由控制命令和动作逐条重建，并经终态实读核对。',
  gaps=['本轮未做断电或跨固件自动恢复。没有每个动作的墙钟时间。','探索标志由随机流预定，不能据此推断性格。受控改变的是线索多样性及局部映射，不是开放环境。','单次实验只观察到 t=255；未检出差异不能推出永久一致。有行为或权重差异不等于技能提高。'],
  errors=['开发期主机核算器最初把新侧线索错误地按锚接线再异或 10，页50、t=133 不符；在上板前按环境源码独立重建并逐步重验，未改 RTL 或筛选种子。'],decisions=S.TOTAL,pages=len(S.J),startPoints=[x[0] for x in S.S])
 dump(z/'index.json',index);print(source,index['pages'],index['decisions'],'hashes',len(index['fileHashes']))
 for id,r in result.items():
  print(id,'history',[(k,h['explore'],h['nonGreedy'],h['earlyOld'],h['afterMiss'],h['met']) for k,h in r['history'].items()]);print('event',[(k,m['action']['first'],m['action']['last'],m['action']['count'],m['state']['count'],m['opportunity']['count'],m['maxEdges'],m['endWeightsDiffer']) for k,m in r['intervention'].items()])
if __name__=='__main__':main(sys.argv[1])
