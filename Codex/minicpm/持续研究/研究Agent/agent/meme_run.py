"""Adaptive experiment loop on MEME. The model never gets answer keys. Holdout is one-shot."""
from .common import *
set_local(2)
from .meme_data import public,MD,VIS
from .meme_search import queries,prompt_cases,TASKS,start_configs
from .meme_metric import evaluate,interval
from .inference import run_jobs,Pause,ResourcesBusy,available_log
from .paced import Paced
from .registry import Journal,publish,brief,monitor
import math,statistics,collections
HERE=MD/'study'
TRANSLATE={'ER':'原文回忆','Agg':'多条汇总','Tr':'历史追踪','Del':'删除','Cas':'级联更新','Abs':'信息不足'}
def record_sources():
    return {f.relative_to(ROOT).as_posix():sha(f) for f in [Path(__file__),ROOT/'MEME.md',ROOT/'agent/meme_data.py',ROOT/'agent/meme_search.py',
          ROOT/'agent/meme_metric.py',ROOT/'agent/paced.py',ROOT/'agent/inference.py',MD/'dataset.json']}
def compact(v):
    return {k:v[k] for k in ('rates','count','macro','cost','n_after','n_total','n_episodes')}
def score_key(x):
    t=x['score'];total=t['cost']['input']+4*t['cost']['output']
    # One token cost per input and four per generated token is a search preference, not an API bill.
    return (t['macro']-.012*total/t['n_total']/1000,t['macro'],-total)
def report_row(z):
    a=z['score']
    return '| '+' | '.join([str(z['number']),z['cfg']['mode'],f"{100*a['macro']:.2f}%"]+[f"{a['count'][k]['pass_both']}/{a['count'][k]['n']}" for k in TASKS]+[str(a['cost']['input']),str(a['cost']['output'])])+' |'
def make_table(h):
    header='| 轮次 | 方法 | 六项均值 | 原文 | 汇总 | 追踪 | 删除 | 级联 | 信息不足 | 输入 | 输出 |\n|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|'
    return header+'\n'+'\n'.join(report_row(z) for z in h)
def advice(h):
    initial=start_configs()
    if len(h)<len(initial):return initial[len(h)],'先完成固定基准和第一条时序方案'
    if len(h)>=10:return None,'候选预算已用完'
    seen={digest(r['cfg']) for r in h}
    best=max(h,key=score_key)
    if len(h)>=8 and max(score_key(r) for r in h[-4:])<=max(score_key(r) for r in h[:-4]):
        return None,'最近四项均未超过既有方案'
    v=best['score'];weak=sorted(TASKS,key=lambda k:(v['rates'][k],k))
    t=initial[-1]
    plans=[]
    for key in weak:
        msg=f"{TRANSLATE[key]}仍有 {v['count'][key]['n']-v['count'][key]['pass_both']} 题未过"
        if key=='Cas':
            plans.append((dict(t,bridge=1.5,k=10,dense=.55,rule=1.4,annotate=True),msg+'，增加条件与后续变化的关联证据'))
        if key=='Abs':
            plans.append((dict(t,rule=1.6,bridge=1.15,k=8,annotate=True,order='reverse'),msg+'，标注潜在条件，优先呈现新变化'))
        if key=='Del':
            plans.append((dict(t,time=.26,rule=2.2,bridge=.35,annotate=True),msg+'，增加最近撤回记录的检索权重'))
        if key in ('ER','Agg'):
            plans.append((dict(t,dense=.82,k=10,time=.06,bridge=.28,rule=.4,order='relevance'),msg+'，增加语义检索并按相关性排列'))
        if key=='Tr':
            plans.append((dict(t,dense=.52,k=12,time=.04,rule=.6,bridge=.25),msg+'，扩大按时间排列的历史窗口'))
    plans.insert(2,(dict(best['cfg'],k=4,budget=1500),'减少输入预算，检查低成本方案'))
    plans.append((dict(t,variable=True,k=6,budget=2100,bridge=1.0,annotate=True),'短问题压缩上下文，多条历史保留更多证据'))
    for cfg,why in plans:
        if digest(cfg) not in seen:return cfg,why
    return None,'现有证据没有触发新的未运行方案'
def proposal_report(h,rationale):
    return brief('持续研究 · MEME 开发实验',f"正在用 20 个情境比较候选。下一步依据为“{rationale}”。",make_table(h)+'\n\n严格文本代理评分，未使用论文指定的外部裁判。')
def qhash(qq):return digest([[r['id'],r['query'],r['cut'],r['docs'],r['bm'],r['dense']] for r in qq])
def physical_cache(gen,requests,folder,deadline,task,journal,mode):
    out={}
    cache=folder/'pool';cache.mkdir(parents=True,exist_ok=True)
    settings=dict(model=gen.meta,version=record_sources())
    if (cache/'settings.json').is_file():assert read(cache/'settings.json')==settings
    else:save(cache/'settings.json',settings)
    for key,r in requests.items():
        file=cache/(key+'.json')
        if file.exists():
            z=read(file)
            assert z['id']==key and z['prompt_hash']==hashlib.sha256(gen.render(r['msgs']).encode()).hexdigest()
            out[key]=z
    initial=len(out)
    for limit in [48,176]:
        missing=sorted([(k,r['msgs']) for k,r in requests.items() if k not in out and r['limit']==limit])
        if not missing:continue
        stage=folder/'segments'/(task+'-'+str(limit))
        # Each scheduled segment's planned inputs are immutable, including when interrupted.
        if (stage/'requested.json').exists():
            keys=read(stage/'requested.json')
            missing=[(key,requests[key]['msgs']) for key in keys]
        else:save(stage/'requested.json',[k for k,v in missing])
        last=[0.]
        def update(state):
            now_s=time.monotonic()
            monitor(folder,dict(phase='inference',task=task,limit=limit,**state))
            if now_s-last[0]>=30:
                last[0]=now_s
                publish(OUT,brief('持续研究 · MEME 正在推理',f"{mode}的 {task} 批次，已完成 {state['completed']}/{state['total']} 个新输入。本批估计还需 {int(state['remaining_s']/60)+1} 分钟。", '每批次完成后保存，运行时检查温度与电源。数据按情境隔离，自动评分仅用于内部对比。'))
        batch=4 if gen.flavour=='7b' else 10
        rs=run_jobs(gen,missing,stage,limit,batch,deadline,dict(task=task,split=mode),update)
        for k,r in rs.items():
            assert k in requests
            out[k]=r
            file=cache/(k+'.json')
            if not file.is_file():save(file,r)
    assert set(out)==set(requests)
    return out,len(requests)-initial
def experiment(qq,cfg,gen,split,number,deadline,why,journal):
    key=digest(cfg)[:12];folder=HERE/split;trial=folder/'trials'/key
    files=trial/'trial.json'
    if files.is_file():
        r=read(files)
        if r['cfg']!=cfg or r['number']!=number:raise RuntimeError('unexpected experiment order')
        return r
    current=prompt_cases(qq,cfg)
    req={r['pid']:r for r in current}
    assert all(r['pid']==digest(r['msgs']) and max(r['sessions'])<r['cut'] for r in current)
    task=f'{number:02d}-{key}'
    if not (trial/'plan.json').exists():
        save(trial/'plan.json',dict(why=why,cfg=cfg,number=number,prompt_digest=digest(current),time=now(),n=len(req)))
        journal.add('proposal',task=task,why=why,cfg=cfg,split=split,plan=sha(trial/'plan.json'))
    plan=read(trial/'plan.json');assert plan['prompt_digest']==digest(current) and plan['cfg']==cfg
    actual,new=physical_cache(gen,req,folder,deadline,task,journal,split)
    # Answers must all have been committed and frozen before evaluation.
    trace=[dict(id=z['id'],episode=z['episode'],prompt_id=z['pid'],cut=z['cut'],slots=z['slots'],sessions=z['sessions'],
            **{k:v for k,v in actual[z['pid']].items() if k!='id'}) for z in current]
    write_rows(trial/'predictions.jsonl.gz',trace)
    meta=dict(number=number,key=key,cfg=cfg,split=split,why=why,n=len(trace),reused=len(trace)-new,
              prediction=sha(trial/'predictions.jsonl.gz'),when=now())
    if split=='dev':
        scored=evaluate(split,{r['id']:r for r in trace},detail=True)
        meta['score']=compact(scored);save(trial/'metrics.json',scored)
    save(files,meta);journal.add('trial_completed',**meta)
    return meta
def hold_arms(history):
    nbest=max(history,key=score_key)
    arms=[h for h in history[:3]]
    if nbest['cfg'] not in [r['cfg'] for r in arms]:arms.append(nbest)
    else:arms.append(max((z for z in history if z['cfg']['mode']=='temporal'),key=score_key))
    return arms,nbest
def check_inputs(gen):
    state=HERE/'inputs.json';info=dict(model=gen.meta,source=record_sources(),task='meme-v1.1-32k',evaluation='local deterministic')
    if state.exists() and read(state)!=info:raise ValueError('cannot resume on a different benchmark, model or algorithm')
    save(state,info)
def run(gen,deadline):
    journal=Journal(HERE/'journal');check_inputs(gen)
    dev=HERE/'dev'/'history.jsonl';history=rows(dev) if dev.exists() else []
    selected=HERE/'selected.json'
    if not selected.exists():
        qq=list(queries('dev'))
        assert len(qq)==238
        while True:
            if check_stop(deadline):raise Pause('stopped before next candidate')
            cfg,why=advice(history)
            if cfg is None:break
            publish(OUT,proposal_report(history,why))
            meta=experiment(qq,cfg,gen,'dev',len(history)+1,deadline,why,journal)
            history.append(meta);write_rows(dev,history)
            print('measured',meta['number'],meta['cfg'],meta['score']['macro'],flush=True)
        arms,leader=hold_arms(history)
        chosen=dict(frozen=now(),inputs=sha(HERE/'inputs.json'),dev=sha(dev),winner=leader['key'],reason=why,
                    arms=[dict(key=r['key'],cfg=r['cfg']) for r in arms],dev_inputs=qhash(qq))
        save(selected,chosen);journal.add('freeze',digest=sha(selected))
    choice=read(selected)
    assert choice['inputs']==sha(HERE/'inputs.json') and sha(dev)==choice['dev']
    if not (MD/'dense'/'hold'/'done.json').exists():raise Pause('waiting for CPU features')
    test=list(queries('hold'));assert len(test)==930
    history_t=[]
    for i,trial in enumerate(choice['arms']):
        if check_stop(deadline):raise Pause('holdout budget')
        history_t.append(experiment(test,trial['cfg'],gen,'hold',i+1,deadline,'冻结的独立外测',journal))
    pred=HERE/'hold'/'sealed.json'
    if not pred.exists():
        save(pred,dict(frozen=sha(selected),runs=history_t,when=now()))
        journal.add('predictions_sealed',hash=sha(pred))
    assert read(pred)['runs']==history_t
    # No model, strategy choice or frozen prompts are modified after this point.
    go=grade_hold()
    if not (HERE/'complete.json').exists():
        save(HERE/'complete.json',dict(when=now(),metrics=sha(HERE/'results.json'),sealed=sha(pred)))
        journal.add('finished',scores=sha(HERE/'results.json'))
    monitor(HERE,dict(phase='complete',summary=go['winner'],updated=now()))
def grade_hold():
    selected=read(HERE/'selected.json');seal=read(HERE/'hold'/'sealed.json')
    assert seal['frozen']==sha(HERE/'selected.json')
    assert [row['key'] for row in seal['runs']]==[z['key'] for z in selected['arms']]
    per={};h=[]
    for item in seal['runs']:
        key=item['key'];path=HERE/'hold'/'trials'/key/'predictions.jsonl.gz'
        assert item['prediction']==sha(path)
        scored=evaluate('hold',{r['id']:r for r in rows(path)},detail=True)
        per[key]=scored;h.append(item|dict(score=compact(scored)))
    win=selected['winner'];d=dict(winner=win,holdout=h,deltas={k:interval(per[win],v) for k,v in per.items() if k!=win})
    save(HERE/'results.json',d)
    publish(OUT,brief('持续研究 · MEME 外测已完成','独立 80 个情境的本地严格文本代理结果。',make_table(h)))
    return d
def main(model,bnb,deadline):
    low_priority()
    if (HERE/'complete.json').exists():return
    with single_lock(OUT/'gpu.lock'):
        gen=Paced(model,'7b',bnb)
        run(gen,deadline)
if __name__=='__main__':
    try:main(sys.argv[1],sys.argv[2],float(sys.argv[3]))
    except (Pause,ResourcesBusy) as err:
        print('paused',err,flush=True);sys.exit(75)

