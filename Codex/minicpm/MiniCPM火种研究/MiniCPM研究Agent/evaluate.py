"""One-shot report and audit. Search code never imports this file."""
from agent.common import *
from reader import inputs,DATA,extract,lock,make_question,parse_answer,VIEWS
from features import DER,annotate,public
from govern import run_one,rank,STRATEGIES
from judge import reference,metric,one,respond
from propose import route,A,neighbors
from agent.memory import Ledger,Agent,Decision
import numpy as np
from collections import Counter,defaultdict
from statistics import mean
SPLITS=('transfer','regression','challenge')
def write(f,z):
    if f.exists():assert read(f)==z,f.name
    else:save(f,z)
def methods(selection):
    names=[r['winner'] for z in selection['strategies'].values() for r in z]
    return list(dict.fromkeys([*VIEWS,'vote5',selection['ceiling'],*names]))
def quoted(part):
    d=DER/part/'quoted'
    assert sha(d/'responses.jsonl.gz')==read(d/'complete.json')['hash']
    raw=rows(d/'responses.jsonl.gz');by={v['id']:v for v in raw}
    assert len(raw)==len(by);result=[]
    for x in inputs(part):
        k=digest(annotate(x['text']));a=by[k]
        result.append(dict(id=x['id'],answer=parse_answer(a['answer'],'direct'),calls=1,tokens=a['tokens'],output=a['output']))
    return result
def submit():
    from adapt import learn,prepare
    enc,models=learn();payload={};receipts={}
    for stage,base in [('generation',OUT),('adapt',DER)]:
        selection=read(base/'selection.json');assert sha(base/'selection.json')==load(base/'selection.sha').strip()
        receipts[stage]=sha(base/'selection.json');payload[stage]={}
        for part in SPLITS:
            d=base/part
            if stage=='adapt':prepare(part,enc,models)
            data=rows(d/'views.jsonl.gz')
            assert [x['id'] for x in data]==[x['id'] for x in inputs(part)]
            plans={n:[respond(x,n) for x in data] for n in methods(selection)}
            if stage=='generation':plans['quoted']=quoted(part)
            else:
                for n,z in plans.items():
                    for r,x in zip(z,data,strict=True):
                        r['shared']=x['views']['rename']['tokens'] if r['tokens'] else 0
            target=d/'submitted.jsonl.gz';lines=[dict(name=k,rows=v) for k,v in plans.items()]
            if target.is_file():assert rows(target)==lines
            else:write_rows(target,lines)
            payload[stage][part]=dict(file=sha(target),views=sha(d/'views.jsonl.gz'))
    write(OUT/'seal.json',dict(scores=payload,selection=receipts,source=sha(Path(__file__))))
def refilter(z,part):
    return {r['id']:r for r in rows(DATA/'labels'/(part+'.jsonl'))}
def agg(rows_,y):
    s=metric(rows_,y)
    s['shared_inputs']=sum(r.get('shared',r['tokens']) for r in rows_)
    s['eligible_coverage']=s['writes']>=math.ceil(s['need']*.5)
    return s
import math
def stats(cases,y,sel):
    all_metrics={k:agg(rs,y) for k,rs in cases.items()}
    def summary(choices):
        data=[all_metrics[c] for c in choices]
        fields=('exact','good','bad','writes','hold','miss','extra','omitted','calls','tokens','output','score','shared_inputs','utility')
        return {k:round(mean(v[k] for v in data),6) for k in fields}|dict(n=len(y),need=all_metrics['direct']['need'],
            covered=sum(int(v['eligible_coverage'] and v['good']>=math.ceil(.8*all_metrics['direct']['good'])) for v in data))
    out={}
    for name,runs in sel['strategies'].items():
        chosen=[r['winner'] for r in runs]
        out[name]=dict(mean=summary(chosen),first=chosen[0],first_metrics=all_metrics[chosen[0]],counts=dict(Counter(chosen)),
             dev_eligible=sum(r['eligible'] for r in runs),restarts=sum(r['restarts'] for r in runs))
    slices={}
    for name in list(dict.fromkeys([sel['single'],'direct',sel['strategies']['governed'][0]['winner']]+(['quoted'] if 'quoted' in cases else []))):
        info=defaultdict(list);paired=defaultdict(list)
        for r in cases[name]:
            t=y[r['id']]
            for key in [t['lang'],t['family']]:info[key].append(r)
            if 'trial' in t:
                paired[t['cluster'],t['lang'],t['trial']].append(one(r,t)['exact'])
        slices[name]={k:agg(v,{r['id']:y[r['id']] for r in v}) for k,v in info.items()}
        if paired:
            assert all(len(v)==2 for v in paired.values())
            slices[name]['pairs']=dict(n=len(paired),both=sum(all(v) for v in paired.values()))
    return dict(by_method=all_metrics,strategies=out,groups=slices)
def interval(left,right,y):
    def vector(group):
        z=defaultdict(Counter)
        for series in group:
            for r in series:
                v=y[r['id']];z[v['cluster']].update(one(r,v))
        m=np.array([[c.get(u,0) for u in ('n','exact','good','bad','miss','utility')] for k,c in sorted(z.items())],dtype=float)
        return m/len(group)
    a=vector(left);b=vector(right);assert np.array_equal(a[:,0],b[:,0])
    idx=np.random.default_rng(5504).integers(0,len(a),size=(5000,len(a)))
    den=a[:,0][idx].sum(1)
    diff=(a-b)[:,1:];rep=diff[idx].sum(axis=1)/den[:,None]
    return dict(groups=len(a),reps=5000,per_request={k:dict(delta=float(diff[:,j].sum()/a[:,0].sum()),ci=np.quantile(rep[:,j],[.025,.975]).tolist())
                     for j,k in enumerate(('exact','good','bad','miss','utility'))})
def replay(sp,method,base):
    data=rows(base/sp/'views.jsonl.gz');q=inputs(sp);z=Counter();N=len(q)
    for i,(r,t) in enumerate(zip(data,q,strict=True)):
        db=Ledger()
        def put(k,value):return dict(op='put',id=k,text=value,deps=[])
        db.apply([put('source',t['text'])])
        def answer(text,decision):
            assert text==t['text'] and decision==method
            a=respond(r,decision)
            return Decision(a['answer'][0],tuple(a['answer'][1])),dict(logical=a['calls'])
        bot=Agent(db,['source'],answer,context=('spark','minicpm5-1b',method))
        proposal=bot.read(bot.begin(f'auth-{i}',method));choice=proposal.decision
        variant=i%4
        if variant==0:db.apply([dict(op='revoke',id='source')])
        elif variant==1:db.apply([put('source',t['text'])])
        elif variant==2:db.apply([put('source',q[(i+1)%N]['text'])])
        else:db.apply([put('other','unchanged subject')])
        ok=bot.finish(proposal);assert ok==(variant==3)
        assert not bot.finish(proposal)
        assert len(bot.intents)==int(ok and choice.action=='WRITE')
        if variant==0:assert bot.resolve('after',method).decision.action=='STOP'
        if variant==1:
            newer=bot.resolve('again',method)
            assert newer.decision==choice and newer.ticket.basis.choice.proof!=proposal.ticket.basis.choice.proof
        if variant==3:assert bot.resolve('again',method,preview=True).decision==choice and bot.stats['hits']==1
        z.update(n=1,before_write=choice.action=='WRITE',stale_prevented=not ok,valid_kept=ok,
                 denied_after_revoke=variant==0,same_text_fresh=variant==1,write_blocked=not ok and choice.action=='WRITE',committed_write=ok and choice.action=='WRITE')
        bot.close()
    return dict(z)
def audit_scope(base,stage,seal):
    sel=read(base/'selection.json');assert seal['selection'][stage]==sha(base/'selection.json')==load(base/'selection.sha').strip()
    for f,h in sel['sources'].items():assert sha(ROOT/f)==h,f
    for k,z in sel['strategies'].items():
        assert len(z)==20
        for seed,r in zip(sel['seeds'],z,strict=True):
            assert r==run_one(k,seed,lambda n:sel['scores'][n])
            assert len(r['trials'])==12 and len(set(v['name'] for v in r['trials']))==12
    dev=rows(base/'development/views.jsonl.gz');ydev=reference('development')
    for k,v in sel['scores'].items():assert metric([respond(x,k) for x in dev],ydev)==v
    assert max(A,key=lambda k:rank(k,sel['scores'][k],sel['scores']['direct']))==sel['single']
    full={};groups={};y={};allrows=defaultdict(list);replayed={};generated=[]
    for sp in SPLITS:
        d=base/sp
        assert sha(d/'views.jsonl.gz')==seal['scores'][stage][sp]['views'] and sha(d/'submitted.jsonl.gz')==seal['scores'][stage][sp]['file']
        views=rows(d/'views.jsonl.gz')
        cases={z['name']:z['rows'] for z in rows(d/'submitted.jsonl.gz')}
        assert set(cases)==set(methods(sel))|({'quoted'} if stage=='generation' else set())
        if stage=='generation':
            assert extract(sp)==views and cases['quoted']==quoted(sp)
            assert read(d/'settings.json')['details']['frozen']==sha(base/'selection.json')
        else:
            assert read(d/'encoded.json')['frozen']==sha(base/'selection.json')
        refs=reference(sp)
        for k,rs in cases.items():
            if k!='quoted':
                for t,r in zip(views,rs,strict=True):
                    x=respond(t,k)
                    if stage=='adapt':x['shared']=t['views']['rename']['tokens'] if x['tokens'] else 0
                    assert x==r
        if sp=='challenge':groups['challenge']=(cases,refs)
        else:
            for k,rs in cases.items():allrows[k]+=rs
            assert not set(y)&set(refs)
            y.update({i:dict(t,cluster=sp+'/'+t['cluster']) for i,t in refs.items()})
        replayed[sp]=replay(sp,sel['strategies']['governed'][0]['winner'],base)
    groups['historical']=(allrows,y)
    for sp,(cases,refs) in groups.items():
        data=stats(cases,refs,sel);draw=lambda m:[cases[r['winner']] for r in sel['strategies'][m]]
        diffs={m:interval(draw('governed'),draw(m),refs) for m in ['random','round_robin','direct_only']}
        diffs['best_single']=interval(draw('governed'),[cases[sel['single']]],refs)
        if stage=='adapt':
            for k in A[1:]:diffs[k+'_vs_char']=interval([cases[k]],[cases['direct']],refs)
        else:diffs['quoted_vs_direct']=interval([cases['quoted']],[cases['direct']],refs)
        data['intervals']=diffs;full[sp]=data
    return dict(selected=sel['single'],upper_dev=sel['ceiling'],tests=full,ledger=replayed)
def run():
    if not __debug__:raise RuntimeError('enable assertions')
    lock()
    s=read(OUT/'seal.json');assert s['source']==sha(Path(__file__))
    assert extract('development')==rows(OUT/'development/views.jsonl.gz')
    z={stage:audit_scope(base,stage,s) for stage,base in [('generation',OUT),('adapt',DER)]}
    info={}
    for stage in ('generation','quoted'):
        info[stage]={}
        for sp in ('development',*SPLITS):
            f=OUT/sp if stage=='generation' else DER/sp/'quoted'
            group=rows(f/'responses.jsonl.gz');assert read(f/'complete.json')['hash']==sha(f/'responses.jsonl.gz')
            times={r['batch_id']:r['elapsed_ns'] for r in group}
            info[stage][sp]=dict(n=len(group),input=sum(r['tokens'] for r in group),output=sum(r['output'] for r in group),
                 capped=sum(r['capped'] for r in group),generation_s=round(sum(times.values())/1e9,5))
    info['encoding']={p:{k:read(DER/p/'encoded.json')[k] for k in ('n','token_count','seconds')} for p in ('train','development',*SPLITS)}
    z['usage']=info
    write(OUT/'results.json',z);print('verified',sha(OUT/'results.json'),flush=True)
    for stage in ['generation','adapt']:
        for part,d in z[stage]['tests'].items():
            print(stage,part,'single',z[stage]['selected'],[(m,r['mean']['exact'],r['mean']['good'],r['mean']['bad'],r['mean']['miss']) for m,r in d['strategies'].items()])
    return z
if __name__=='__main__':
    if not (OUT/'seal.json').exists():submit()
    run()
