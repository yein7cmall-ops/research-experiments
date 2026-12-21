"""Bounded, error-driven offline search over novel event streams. No per-user data required."""
from .common import *
from . import capacity as c
from .registry import Journal,monitor
from collections import Counter
import numpy as np
BASE=OUT/'frontier'
LRU=dict(c.DEFAULT,cap=0)
def inputs():
    return dict(code=sha(Path(__file__)),protocol=sha(ROOT/'FRONTIER.md'),parent=sha(c.D/'selected.json'),data=c.spec())
def first_candidate():
    return dict(read(c.D/'selected.json')['winner'],cap=0)
class Bounded(c.Cache):
    def priority(self,z):
        cfg=self.rule;age=self.clock-z.last+1
        times=min(z.hits,cfg['cap']) if cfg['cap'] else z.hits
        return ((times+1)**cfg['count']*(z.value.cost/200.)**cfg['cost']/
              (age*(1+z.value.source.revision)**cfg['revision']))*(cfg['admit'] if age==1 else 1.)
def score(events,policy):
    cache=Bounded('policy',policy,limit=8);hits=wrong=stale=inp=out=calls=blocked=0
    for edit,x in events:
        if edit is not None:cache.invalidate(None if edit==-1 else edit)
        if x is None:blocked+=1;continue
        r=cache.get(x.source)
        if r is None:
            cache.put(x);inp+=x.tokens;out+=x.generated;calls+=1
        else:
            hits+=1;wrong+=r.signature!=x.signature;stale+=r.source!=x.source
    assert calls+blocked+hits==len(events)
    return dict(input=inp,output=out,weighted=inp+4*out,hits=hits,blocked=blocked,stale=stale,wrong=wrong,calls=calls)
def samples(wave,audit=False):
    for part in (['transfer','regression'] if audit else ['development']):
        docs=c.corpus(part)
        for mode in c.MODES:
            for k in range(8 if audit else 4):
                sid=f'{part}/{mode}/{k:02d}';seed=int(identifier('frontier/1/'+str(wave)+'/'+sid),16)
                yield sid,c.trace(docs,mode,seed)
def aggregate(z):
    out={}
    for mode in ['all',*c.MODES]:
        counts=Counter()
        for key,r in z.items():
            if mode=='all' or key.split('/')[1]==mode:counts.update(r)
        out[mode]=dict(counts)
    return out
def acceptable(a,reference):
    return (not a['all']['stale'] and not a['all']['wrong'] and
          all(a[m]['weighted']<=reference[m]['weighted']*1.02 for m in c.MODES))
def relative(a,b):
    return {m:1-a[m]['weighted']/b[m]['weighted'] for m in ['all',*c.MODES]}
def next_option(h,prior,w):
    seen={digest(i['rule']) for i in h}
    init=[(prior,'上轮起点'),(LRU,'按版本失效与最近使用时间淘汰'),(first_candidate(),'固定容量实验的胜出配置')]
    for cfg,why in init:
        if digest(cfg) not in seen:return cfg,why
    if len(h)>=12:return None,'已完成开发预算'
    base=next(x['results'] for x in h if x['rule']==LRU)
    seeds=sorted([x for x in h if x['rule']!=LRU],key=lambda x:x['results']['all']['weighted'])
    for x in seeds:
        par=x['rule'];weak=min(c.MODES,key=lambda t:relative(x['results'],base)[t])
        count=[('count',a) for a in (.0,.15,.45,.8)]
        cost=[('cost',a) for a in (.5,1.,1.5,2.5,3.,0.)]
        adapt=[('cap',a) for a in (1,2,4)]+[('admit',a) for a in (.5,.25,.8)]+[('revision',.5)]
        todo={'switch':adapt+count+cost,'flat':cost+count+adapt,'changes':count+adapt+cost,'stable':count+cost+adapt}[weak]
        # Rotate the first probe of each new wave, preserving the independent audit sequence.
        off=(w-1)*2%len(todo)
        for k,v in todo[off:]+todo[:off]:
            cfg=par|{k:v}
            if digest(cfg) not in seen:return cfg,'开发中相对最弱的访问模式为 '+weak+'，检验 '+k+'='+str(v)
    return None,'当前邻域已用完'
def decide(history):
    base=next(r['results'] for r in history if r['rule']==LRU)
    eligible=[r for r in history if acceptable(r['results'],base)]
    return min(eligible,key=lambda r:r['results']['all']['weighted']) if eligible else next(r for r in history if r['rule']==LRU)
def held_stats(records,wave):
    new={k:z['candidate'] for k,z in records.items()};old={k:z['prior'] for k,z in records.items()}
    a=aggregate(new);b=aggregate(old);rng=np.random.default_rng(3721+wave)
    matrices=[]
    for part in ['transfer','regression']:
        for mode in c.MODES:
            keys=sorted(k for k in records if k.startswith(part+'/'+mode+'/'))
            assert len(keys)==8
            rates=np.array([1-new[k]['weighted']/old[k]['weighted'] for k in keys])
            matrices.append(rates[rng.integers(0,8,size=(5000,8))].mean(1))
    lo,hi=np.quantile(np.mean(matrices,axis=0),[.025,.975])
    mean=float(np.mean([1-new[k]['weighted']/old[k]['weighted'] for k in sorted(new)]))
    return dict(candidate=a,prior=b,mean=mean,delta=relative(a,b),ci=[float(lo),float(hi)],retain=bool(lo>0 and acceptable(a,b)),
        audit_seeds=len(records),calls=a['all']['calls'],unsafe=a['all']['stale'],wrong=a['all']['wrong'])
def study(w,prior,deadline,journal):
    d=BASE/f'wave-{w:02d}';h=d/'development.jsonl';seal=d/'selected.json';end=d/'complete.json'
    if end.is_file():return verify_wave(w,prior,False)
    history=rows(h) if h.exists() else []
    if not seal.is_file():
        trials=list(samples(w))
        while not check_stop(deadline):
            rule,reason=next_option(history,prior,w)
            if rule is None:break
            results=aggregate({k:score(x,rule) for k,x in trials})
            rec=dict(i=len(history)+1,rule=rule,reason=reason,results=results)
            history.append(rec);write_rows(h,history);journal.add('trial',wave=w,choice=rule,decision=results['all'])
            monitor(BASE,dict(phase='development',wave=w,trial=len(history),pid=os.getpid()))
        if check_stop(deadline):return
        cfg=decide(history)['rule']
        save(seal,dict(choice=cfg,prior=prior,history=sha(h),wave=w,when=now(),setup=sha(BASE/'inputs.json')))
        journal.add('freeze',wave=w,hash=sha(seal))
    chosen=read(seal);assert chosen['prior']==prior and chosen['history']==sha(h)
    if check_stop(deadline):return
    path=d/'evaluation.json'
    if not path.exists():
        paired={}
        for k,x in samples(w,True):
            if check_stop(deadline):return
            paired[k]=dict(candidate=score(x,chosen['choice']),prior=score(x,prior))
        save(path,paired)
    z=held_stats(read(path),w)
    summary=dict(wave=w,tests=len(history),when=now(),choice=chosen['choice'],first=prior,stats=z,
                 selected=sha(seal),paired=sha(path),next=chosen['choice'] if z['retain'] else prior)
    save(end,summary);journal.add('result',wave=w,hash=sha(end),passed=z['retain'])
    print('frontier',w,z['mean'],z['ci'],'retain',z['retain'],flush=True)
    return summary
def verify_wave(w,prior,replay):
    d=BASE/f'wave-{w:02d}';h=d/'development.jsonl';seal=d/'selected.json';s=read(seal);r=read(d/'complete.json')
    assert s['setup']==sha(BASE/'inputs.json') and s['history']==sha(h) and s['prior']==prior and s['wave']==w
    assert r['selected']==sha(seal) and r['paired']==sha(d/'evaluation.json') and r['choice']==s['choice']
    hist=rows(h)
    for j,v in enumerate(hist):
        assert next_option(hist[:j],prior,w)==(v['rule'],v['reason'])
    assert decide(hist)['rule']==s['choice'] and next_option(hist,prior,w)[0] is None
    data=read(d/'evaluation.json')
    if replay:
        assert data=={k:dict(candidate=score(x,s['choice']),prior=score(x,prior)) for k,x in samples(w,True)}
    stats=held_stats(data,w)
    assert stats==r['stats'] and r['next']==(s['choice'] if stats['retain'] else prior)
    assert r['first']==prior and r['wave']==w and r['tests']==len(hist)
    return r
def render(folder):
    records=[read(p) for p in sorted(BASE.glob('wave-*/complete.json'))]
    if not records:return
    finished=read(BASE/'complete.json') if (BASE/'complete.json').exists() else {}
    out=['# 自主研究记录 · 有限容量缓存','',
     '系统只读取封存的模型长度与回答指纹。每轮先尝试不同的保留策略，找到相对弱项，再生成不同随机种子的事件序列验收。相同题目会出现在不同时序中。','',
     '| 轮次 | 开发候选 | 验收序列 | 输入 Token | 输出 Token | 过期复用 | 平均节省 | 95% 区间 | 带到下一轮 |',
     '|---:|---:|---:|---:|---:|---:|---:|---|---|']
    for r in records:
        s=r['stats'];a=s['candidate']['all'];l,u=s['ci']
        out+=[f"| {r['wave']} | {r['tests']} | {s['audit_seeds']} | {a['input']:,} | {a['output']:,} | {s['unsafe']} | {s['mean']:.3%} | {l:.3%} 到 {u:.3%} | "+('是' if s['retain'] else '否')+' |']
    out+=['','加权消耗按输入加四倍输出计算。每条验收序列先算相对本轮起点的节省比例，再做平均。区间按分区和访问模式分层抽取随机种子。起点会随验收结果改变。各轮百分比不能相加。','',
      '首次使用按版本失效的 LRU 作为起点。每份缓存最多 8 个回答，每条序列 1,500 次查询，表中为离线回放计数。旧授权命中为零也无法证明原模型回答正确。','',
      '当前状态为'+finished.get('reason','上一次已完成轮次，后续可从断点恢复')+'。','']
    atomic(folder/'自主缓存研究.md','\n'.join(out))
def run(folder,deadline):
    with single_lock(BASE/'session.lock'):
        if (BASE/'inputs.json').exists():assert read(BASE/'inputs.json')==inputs()
        else:save(BASE/'inputs.json',inputs())
        if (BASE/'complete.json').exists():render(folder);return read(BASE/'complete.json')
        j=Journal(BASE/'journal');prior=LRU;flat=0;completed=[]
        for w in range(1,9):
            rec=study(w,prior,deadline,j)
            if rec is None:
                monitor(BASE,dict(phase='paused',wave=w));return None
            flat=0 if rec['stats']['retain'] else flat+1
            prior=rec['next'];completed.append(sha(BASE/f'wave-{w:02d}/complete.json'))
            render(folder)
            if flat==3:break
        z=dict(waves=w,records=completed,final=prior,reason='连续三轮没有通过验收，已停止该方向' if flat==3 else '八轮候选预算已用完',when=now())
        save(BASE/'complete.json',z);monitor(BASE,dict(phase='complete',waves=w));render(folder);return z
def verify(replay=True):
    assert read(BASE/'inputs.json')==inputs()
    done=read(BASE/'complete.json');prior=LRU;count=0;stall=0
    assert len(done['records'])==done['waves']
    Journal(BASE/'journal',repair=False)
    for w,h in enumerate(done['records'],1):
        assert sha(BASE/f'wave-{w:02d}/complete.json')==h and stall<3
        v=verify_wave(w,prior,replay);prior=v['next'];count+=v['tests'];stall=0 if v['stats']['retain'] else stall+1
    assert prior==done['final'] and (stall==3 or done['waves']==8)
    return dict(waves=done['waves'],trials=count,stalled=stall)
if __name__=='__main__':low_priority();print(run(Path(sys.argv[1]),time.time()+3600))
