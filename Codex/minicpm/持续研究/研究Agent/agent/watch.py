"""Local watch loop. Wake up for a READY batch or a pending study, without idle retraining."""
from .common import *
from .registry import Journal,monitor
from .inbox import cycle
from .report import alive,optional,display_time
import math
HOME=OUT/'watch'
def state():
    s=optional(HOME/'state.json',{})
    if s.get('phase') in ('active','waiting','review_input','starting'):
        if not alive(s.get('pid')):s=dict(s,phase='interrupted')
    return s
def signature(inbox):
    # Only stat() while idle. A new or replaced READY file always triggers a scan.
    stamp=[]
    if inbox.exists():
        if inbox.is_symlink() or inbox.is_junction():raise ValueError('unexpected inbox link')
        for folder in sorted(inbox.iterdir()):
            if folder.name.startswith('.') or folder.is_symlink() or folder.is_junction():
                if folder.is_symlink() or folder.is_junction():stamp.append((identifier(folder.name),'link'))
                continue
            if not folder.is_dir() or not (folder/'READY').is_file():continue
            for part in ['READY','development.jsonl','audit.jsonl']:
                try:
                    st=(folder/part).lstat();item=(st.st_mtime_ns,st.st_size,st.st_ino)
                except OSError:item=None
                stamp.append((identifier(folder.name),part,item))
    return digest(stamp)
def finished(home):
    z=read(home/'result.json');q=read(home/'frozen.json');a,b=(z['metrics'][v] for v in ('first','config'))
    baseline=optional(home/'stream.json',{}).get('prior',{}).get('from_study')
    notes=z.get('transfer_reasons',[]) if 'transfer' in z else ['旧版只登记研究候选，不沿用为下轮起点']
    return dict(study=home.name,source=baseline or '最初种子',rounds=q['n'],a=a,b=b,forward=z.get('transfer',False),
         reason=notes,end=q['reason'],seconds=round(sum(r['seconds'] for r in rows(home/'history.jsonl')),3),
         score=z.get('sensitivity'),receipt=sha(home/'complete.json'))
def snapshot(folder):
    if (OUT/'frontier').exists():
        from .frontier import render
        render(folder)
    jobs=sorted([f.parent for f in (OUT/'renewal').glob('*/complete.json')],key=lambda d:(read(d/'complete.json')['when'],d.name))
    studies=list(map(finished,jobs));rejected=[r['batch'] for r in optional(OUT/'intake.json',{}).get('checks',[]) if r['status']=='rejected']
    pending=[f.parent for f in (OUT/'renewal').glob('*/study.json') if not (f.parent/'complete.json').exists()]
    watch=state()
    phase={'starting':'正在启动','active':'正在试验','waiting':'等待新材料','review_input':'发现不合规批次，继续等待其他材料','stopped':'已暂停',
           'budget':'到达本次设定的时限','error':'实验遇到错误，保留断点','interrupted':'进程已退出，可恢复'}.get(watch.get('phase'),'未启动常驻进程')
    out=['# 持续研究 Agent · 本地记录','',now()[:19].replace('T',' ')+' 日本时间生成。此页为快照，运行时会更新。','',
        '上次检查时，'+phase+'。已完成 '+str(len(studies))+' 批，待继续 '+str(len(pending))+' 批。','']
    if watch.get('until') and watch.get('phase') in ('active','waiting','starting','review_input'):
        out+=['计划运行至 '+dt.datetime.fromtimestamp(watch['until'],JST).strftime('%Y-%m-%d %H:%M:%S')+' 日本时间。正在进行的拟合会到安全边界才暂停。','']
    out+=['仅训练本地分类器和比较策略。没有新数据时只检查就绪标记。不会接管真实日历，也不会自动向外发送消息。','',
          '| 批次 | 开发轮次 | 审核题数 | 写对 | 写错 | 完全漏写 | 作为下一批起点 |','|---|---:|---:|---:|---:|---:|---|']
    for s in studies:
        a,b=s['a'],s['b']
        cell=lambda k:str(a[k])+' → '+str(b[k])
        out+=['| '+' | '.join([s['study'][:8],str(s['rounds']),str(a['n']),cell('good_write'),cell('wrong_write'),cell('missed'),'是' if s['forward'] else '否'])+' |']
    out+=['','箭头左端是该批的起点，右端是同一批筛出的候选。通过只意味着下一批可以沿用这组参数。各批材料不同，不能把纵向的分数变化看作学习曲线。','']
    for s in studies[::-1]:
        detail=['## 批次 '+s['study'],'',f"起点为 {s['source']}。开发共 {s['rounds']} 轮，候选拟合和内部比较累计 {s['seconds']:.1f} 秒。停止原因是{s['end']}。",
              '',f"整题正确从 {s['a']['exact']} 变为 {s['b']['exact']}，候选写入 {s['b']['write']} 次，应写入 {s['b']['need']} 次。"]
        if s['reason']:detail+=['','未沿用的原因包括'+'、'.join(s['reason'])+'。']
        if s.get('score'):detail+=['','将误写代价分别设为 1、3、10 分，候选相对起点的效用差依次为 '+'、'.join(str(s['score'][str(v)]) for v in (1,3,10))+' 分。']
        detail+=['','本批摘要校验值为 '+s['receipt']+'。','']
        path=folder/'增量记录'/(s['study']+'.md')
        body='\n'.join(detail)
        if not path.exists():atomic(path,body)
        out+=detail
    if (OUT/'frontier/complete.json').is_file():
        result=read(OUT/'frontier/complete.json')
        out+=['## 缓存研究','',f"自动比较了 {result['waves']} 轮。{result['reason']}。详见[逐轮记录](./自主缓存研究.md)。",'']
    if rejected:out+=['有 '+str(len(rejected))+' 个批次未通过检查。原因可在 workspace/intake.json 查看。报告不包含题面。','']
    for h in pending:
        hist=rows(h/'history.jsonl') if (h/'history.jsonl').exists() else []
        out+=['待继续的批次 '+h.name+' 已保存 '+str(len(hist))+' 轮。','']
    atomic(folder/'持续汇报.md','\n'.join(out))
    save(folder/'持续汇报.json',dict(checked=now(),studies=studies,excluded=rejected,pending=[h.name for h in pending],
         watcher={k:v for k,v in watch.items() if k!='pid'}))
def explore(folder,limit):
    if not (OUT/'scope/study_complete.json').is_file():return 'unavailable'
    from . import capacity,frontier
    if not (capacity.D/'complete.json').is_file():
        if not capacity.run(limit):return 'paused'
    if not (frontier.BASE/'complete.json').is_file():
        if not frontier.run(folder,limit):return 'paused'
    frontier.render(folder)
    return 'complete'
def watch(folder,hours,poll=30,resume=False,continuous=False):
    if not 1<=poll<=3600 or not 0<hours<=24*365:raise ValueError('invalid time budget or poll interval')
    low_priority();folder.mkdir(parents=True,exist_ok=True);inbox=ROOT/'inbox'
    if (OUT/'STOP').exists() and not resume:raise RuntimeError('stop marker present, use watch --resume')
    with single_lock(HOME/'session.lock'):
        if resume and (OUT/'STOP').exists():(OUT/'STOP').unlink()
        limit=float('inf') if continuous else time.time()+3600*hours
        base=dict(pid=os.getpid(),started=now(),until=None if continuous else limit,poll=poll)
        j=Journal(HOME/'journal');j.add('started',**base)
        def mark(phase,**extras):
            monitor(HOME,dict(**base,phase=phase,**extras))
        def publish(phase,**info):
            mark(phase,**info);snapshot(folder)
            from .report import report
            from .notebook import render as notebook
            if (OUT/'stale_results.json').is_file() and not (folder/'公开检索复验.md').is_file():
                from .stale_report import document
                atomic(folder/'公开检索复验.md',document())
            if (OUT/'multivalue/results.json').is_file() and not (folder/'多值记忆公开复验.md').is_file():
                from .multireport import render as multi
                atomic(folder/'多值记忆公开复验.md',multi())
            report(folder)
            notebook(folder)
            if folder.resolve().parent==ROOT and (OUT/'bemula/experiments/controls.json').is_file() and (OUT/'replication.json').is_file():
                from .synthesis import make
                make(folder)
        last=None;phase='starting';mark(phase);records=0;refresh=0
        try:
            if not check_stop(limit) and (OUT/'scope/study_complete.json').is_file() and not (OUT/'frontier/complete.json').is_file():
                mark('active');j.add('exploration',result=explore(folder,limit))
            while not check_stop(limit):
                sig=signature(inbox)
                if last!=sig:
                    mark('active')
                    result=cycle(OUT,limit,default=True,max_new=2)
                    records+=1
                    if result=='paused':
                        if check_stop(limit):break
                        publish('active',cycles=records);continue
                    last=sig;phase='review_input' if result=='rejected_input' else 'waiting'
                    j.add('scan',status=result,snapshot=sig)
                    publish(phase,cycles=records)
                    refresh=time.monotonic()+300
                    print(now(),result,'waiting for new data',flush=True)
                elif time.monotonic()>=refresh:
                    publish(phase,cycles=records);refresh=time.monotonic()+300
                # Short local sleeps keep stop responsive. They do not run an experiment.
                wake=min(time.time()+poll,limit)
                while not check_stop(wake):time.sleep(min(1,max(.01,wake-time.time())))
        except KeyboardInterrupt:
            phase='stopped'
        except Exception as err:
            mark('error',kind=type(err).__name__);j.add('error',kind=type(err).__name__)
            snapshot(folder);raise
        phase='stopped' if phase=='stopped' or (OUT/'STOP').is_file() else 'budget'
        j.add('stopped',reason=phase);publish(phase,cycles=records)
        return phase
