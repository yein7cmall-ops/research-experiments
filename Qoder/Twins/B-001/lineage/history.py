"""Read-only import of B-001 first. Raw logs are copied exactly, never rewritten."""
import sys,struct,hashlib,json,contextlib,io,shutil
from pathlib import Path
L=Path(__file__).resolve().parent;ROOT=L.parent
sys.path.insert(0,str(ROOT));import audit, protocol as P
from protocol import need
B=ROOT/'runs/first';D=B/'board_20261220_210833_673431';Z=L/'first'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def text(p,o):
 with p.open('x',encoding='utf8') as f:json.dump(o,f,ensure_ascii=False,indent=1)
def step(rng):return (rng*2&65535)|((rng>>15^rng>>13^rng>>12^rng>>10)&1)
def link_files(paths,root):return {x.relative_to(root).as_posix():sha(x) for x in paths}

def main():
 need(sha(D/'wire.bin')=='635bafe7bc8af7cb435ef28fdb1ed53db3486f0ad18658e28695ab000e286fb3','not the initial UART')
 with contextlib.redirect_stdout(io.StringIO()):checked=audit.audit(D)
 need(checked==audit.read(D/'checked.json'),'old audit mismatch')
 need(sha(ROOT/'board.py')==audit.read(D/'receipt.json')['runner'],'runner changed')
 build=audit.read(B/'build_receipt.json');old=build['bit'];files=[f for f in B.rglob('*') if f.is_file()]
 pins=link_files(files,ROOT)
 if Z.exists():
  manifest=audit.read(Z/'index.json');need(pins==manifest['originalFiles'] and all(sha(Z/k)==v for k,v in manifest['copies'].items()),'archive drift');print('verified',len(pins),manifest['streams']);return
 Z.mkdir();raw=Z/'raw';raw.mkdir()
 for source in [D/'wire.bin',D/'board.bin',D/'receipt.json',D/'load.json',D/'checked.json',D/'before.json',D/'recovered.json',B/'build_receipt.json',B/'experiment.json',B/'sim.hex',B/'commands.in']:
  shutil.copyfile(source,raw/source.name);need(sha(raw/source.name)==sha(source),'copy failed')
 packets=[]
 with (D/'wire.bin').open('rb') as f:
  while True:
   h=f.read(20)
   if not h:break
   t,u,n,k=struct.unpack('<QQHH',h);tx=f.read(n);ans=f.read(k)
   if n==568:packets.append(dict(txStartNs=t,rxEndNs=u,sequence=int.from_bytes(tx[3:5],'little'),op=tx[5]))
 need(len(packets)==62,'packet count')
 refs=list(P.commands());meta=[]
 for i,(name,key,op,payload,src) in enumerate(refs):
  need(packets[i]['op']==op,'page map')
  meta.append(dict(page=i,subject=name,branch=key,sourcePageInGroup=src,**packets[i]))
 text(raw/'frame_index.json',meta)
 labels={'main':'birth','paused':'same_birth_replay','continue':'paused@128','different':'overwrite_check','resume':'mid@128','hold':'mid@128','cut0':'mid@128','cut2':'mid@128','noRequest':'mid@128','skip136':'mid@128','frozenFirst':'same_birth_frozen','stableFirst':'same_birth_no_switch','noGoalFirst':'same_birth_request_disabled'}
 sections={};events={}
 for source,blob in [('board',(D/'board.bin').read_bytes()),('rtl',P.unpack_hex(B/'sim.hex'))]:
  pages=P.unpack(blob)
  for name,group in pages.items():
   folder=Z/source/name;folder.mkdir(parents=True);cfg=P.PLAN[name];id=cfg['identity']
   text(folder/'origin.json',dict(version=old,subject=name,identity=id,source=source,origin='derived from birth command and reset RTL, not a measured birth snapshot',seed=cfg['rng'],wiring=cfg['wiring'],flip=cfg['flip'],age=0,weights=[0]*8,seen=0,pending=0,demand=0,miss=0,measuredBirth=None))
   snapshots={}
   for key,opage in group.items():
    if opage[:4]==P.MAG:
     snapshots[key]=P.snapshot(opage);(folder/(key+'.bin')).write_bytes(opage[:24])
   text(folder/'snapshots.json',snapshots)
   count=0
   for key,parent in labels.items():
    k=next(i for i,x in enumerate(refs) if x[:2]==(name,key));payload=refs[k][3];isnew=refs[k][2] in [P.BIRTH,P.HALF]
    blocks=2 if refs[k][2]==P.BIRTH else 1
    if isnew:
     ident,rng,cfgwire,mode=struct.unpack_from('<HHBB',payload,4);w=[0]*8;age=0;miss=pending=seen=0
    else:
     c=snapshots['mid'];ident=id;rng=c['rng'];age=128;cfgwire=c['wiring'];mode=payload[4] if len(payload)>4 else 0
     w=c['weights'].copy();miss=c['miss'];pending=c['pending'];seen=c['seen']
    body=blob[k*768:(k+blocks)*768];rows=[]
    for z,e in enumerate(P.events(body,age)):
     t=e['t'];cue=e['cue'];a=e['action'];y=e['resource'];ix=2*cue+a;page=k+z//128;wire=cfgwire&15 if t<128 else (cfgwire&15)^(cfgwire>>4)
     need(w[2*cue:2*cue+2]==[e['w0'],e['w1']] and rng&3==cue,'bad lineage')
     next_rng=step(rng);frozen=e['frozen'];before=w.copy();w[ix]=e['after']
     event=dict(individual=ident,version=old,source=source,role='primary' if name=='initial' and key=='main' else 'repeat' if name=='heldout' and key=='main' else 'control',branch=key,parent=parent,t=t,environment=wire,mode=mode,rngDerived=rng,nextRngDerived=next_rng,
       page=page,word=z%128,uartSequence=packets[page]['sequence'] if source=='board' else None,rawHex=body[z*6:z*6+6].hex(),cue=cue,need=e['need'],request=e['request'],action=a,returned=y,met=e['met'],explorationFlag=e['explore'],drives=[e['drive0'],e['drive1']],read=[2*cue,2*cue+1],readValues=[e['w0'],e['w1']],blocked=e['blocked'],address=ix,writeEnabled=not frozen,old=e['selected'],after=e['after'],changed=e['selected']!=e['after'],stateBeforeDerived=before,stateAfterDerived=w.copy(),seenBeforeDerived=seen,missBeforeDerived=miss,pendingBeforeDerived=pending,annotation='posthoc write intervention' if t==136 and key=='skip136' else None)
     rows.append(event);rng=next_rng;miss=1-e['met'];pending=miss*e['request'];seen|=1<<y
    with (folder/(key+'.jsonl')).open('x',encoding='utf8') as f:
     for e in rows:f.write(json.dumps(e,separators=(',',':'))+'\n')
    count+=len(rows);events[source,name,key]=rows
   sections[source+'/'+name]=count
   need(count==2176,'missing development events')
 diagnostics={}
 for sub in pages:
  a=events['board',sub,'main'];b={e['t']:e for e in events['board',sub,'skip136']}
  need(sorted(b)==list(range(128,256)) and b[136]['writeEnabled']==False,'wrong origin')
  diagnostics[sub]=dict(posthoc=True,normal=a[136:138],skip=[b[136],b[137]],firstDifferentAction=next((i for i in b if a[i]['action']!=b[i]['action']),None),changedAt136=a[136]['changed'])
  need(diagnostics[sub]['firstDifferentAction']==(137 if sub=='initial' else None),'diagnostic vs archived control')
 text(Z/'diagnostic136.json',diagnostics)
 manifest=dict(individual='B-001/1001',other='1002 独立复验，5000 覆盖检查',rawPath=D.relative_to(ROOT).as_posix(),originalFiles=pins,version=old,streams=sections,recordOrigin='原始板端帧和独立RTL分目录。每份主个体只取 initial/main.jsonl 256 步。对照不计入主线。时刻从0计，快照age为已完成次数。',
  provenance='线索、需求、动作、结果、驱动、两条读取值、选中连接写入后的值来自每个6字节记录。连接地址=2×线索+动作；其余完整矩阵、环境接线和随机状态从版本及记录确定性重建。板上实际只看到当前线索。',
  gaps=['旧版未导出出生时刻的实板快照。初态仅依据命令及RTL重建。','没有逐动作墙钟时刻，仅有串口请求/回复时间，256步主线的尾页只是读回。','缺失的早期开发镜像不补造；原版非断电恢复。','原始控制字不同不计为个体学习；仅冻结一次写入也不等于替换一次外部反馈。'],
  exceptions=['t=136 为事后干预，1001 下一步不同；1002 权重达下限，未出现行为差异。','noGoal 关闭请求，两条轨迹的动作均未变，不能证明目标作用。'],
  copies=link_files([f for f in Z.rglob('*') if f.is_file()],Z),importer=sha(Path(__file__)))
 text(Z/'index.json',manifest);print(sections,[(k,v['firstDifferentAction']) for k,v in diagnostics.items()])
if __name__=='__main__':main()
