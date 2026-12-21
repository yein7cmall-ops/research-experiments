"""Adaptive validation for set-valued memories, one frozen final comparison."""
from .scale_link import *
from .registry import Journal,monitor,brief,publish
from .retrieve_dev import score_one,FIELDS
from collections import Counter,defaultdict
from .linker import words
import tempfile,shutil,subprocess,importlib.metadata
def load_truth(track,split):
    assert track in SETTINGS and split in ('val','test')
    return {z['query_id']:(set(z['fact_ids']),set(z['current_ids']),z['fact_key'],z['gold_value']) for z in rows(ST/f'key_{track}_{split}.jsonl')}
def metric(pred,y,values):
    assert len(set(pred))==len(pred)==5
    v=score_one(pred,y[0],y[1],5);good=y[1];hits=good & set(pred)
    distinct={values[t] for t in good};seen={values[t] for t in hits}
    v['value_recall']=len(seen)/len(distinct);v['id_recall']=len(hits)/len(good)
    v['complete_set']=int(len(seen)==len(distinct))
    v['pure_complete']=int(len(seen)==len(distinct) and not v['contamination@5'])
    return v
def avg(scores):
    assert scores
    return {k:sum(x[k] for x in scores)/len(scores) for k in scores[0]}|dict(n=len(scores))
def selection(z):
    gap=max(0,z['contamination@5']-.054)+max(0,.742-z['value_recall'])
    return (int(gap==0),-gap,z['current@1'],z['value_recall'],-z['contamination@5'])
def rank_trial(c,items,ref,conf,learned,group,values):
    r=[]
    for item in items:
        if item['part']!=group:continue
        ids=c.identifiers(order(c,item,conf,learned))
        r.append(metric(ids,ref[item['id']],values))
    return avg(r)
def propose(h):
    trials=[(dict(method='bm'),'复现原始词法基准'),(dict(method='time',depth=2),'检验两条时间重排'),(dict(method='basic'),'移植单值版本'),(dict(method='dated',keep='same_year',ambiguity=0.),'允许同年多条有效证据'),(dict(method='dated',ambiguity=1.0),'考虑同名歧义')]
    if len(h)<len(trials):return trials[len(h)]
    seen={digest(i['spec']) for i in h}
    b=max(h,key=lambda r:selection(r['metrics']))
    proposals=[(dict(method='frequency',w=.55,ambiguity=.6),'比较实体简称与重复支持能否消除歧义')]
    for name in ('lr','trees','forest','ensemble','consensus'):
        proposals.append((dict(method=name,keep='single'),'用允许拟合的分区学习当前源置信度'))
    for name in ('lr','trees','forest','ensemble','consensus'):
        row=next((i['metrics'] for i in h if i['spec']==dict(method=name,keep='single')),None)
        if not row:continue
        if row['value_recall']<.94:
            proposals.extend((dict(method=name,keep='distinct',threshold=t),'召回未覆盖的并存值，对次要候选设置有效性门槛') for t in [.90,.75,.60,.45,.30,.15])
    for p,r in proposals:
        if digest(p) not in seen:return p,r
    # Select method and cap before the holdout is opened. Two refinements anchored to the coarse winner.
    base=max([e for e in h if not e['spec'].get('refine')],key=lambda r:selection(r['metrics']))
    bb=base['spec']
    if bb.get('keep')=='distinct':
        m=base['metrics']
        for delta in [-.075,.075,-.035,.035]:
            cfg=dict(bb,threshold=round(bb['threshold']+delta,4),refine=True)
            if digest(cfg) not in seen:
                why='检验并存覆盖的门槛稳定性' if m['contamination@5']<.054 else '尝试在不牺牲覆盖的情况下抑制旧值'
                return cfg,why
    return None,'达到候选边界'
def hashes():
    return {f.relative_to(ROOT).as_posix():sha(f) for f in [ROOT/'SCALE.md',ROOT/'agent/scale_link.py',Path(__file__),
        ROOT/'agent/linker.py',ROOT/'agent/common.py',ROOT/'agent/retrieve_dev.py',ST/'evaluate.py',ST.parent/'scale_files.json']}
def validate_files():
    files=read(ST.parent/'scale_files.json')
    assert len(files)==12
    for r in files:assert sha(ST.parent/r['path'])==r['hash']
    return digest(files)
def develop():
    if (VROOT/'lock.json').exists():return read(VROOT/'lock.json')
    tag=SETTINGS[0];verify=validate_files();j=Journal(VROOT/'journal')
    c,items,t=build(tag,'val');truth=load_truth(tag,'val')
    values={c.ss[v.i][0]:v.value for v in c.docs};n=Counter(r['part'] for r in items)
    x,y,w=training(items,c,truth)
    assert set(np.unique(y))=={0,1}
    a=VROOT/'fit_values.npz'
    np.savez_compressed(a,x=x,y=y,w=w);save(VROOT/'fit_data.json.gz.paths.json',dict(file=sha(a),n=len(x)))
    models={m:fit(x,y,w,m) for m in ('lr','trees','forest')}
    predictions={m:probabilities(z,items) for m,z in models.items()}
    h=[];ch=VROOT/'history.jsonl'
    if ch.exists():h=rows(ch)
    while True:
        if (OUT/'STOP').exists():raise InterruptedError()
        cfg,why=propose(h)
        if not cfg:break
        st=time.monotonic()
        score=rank_trial(c,items,truth,cfg,predictions,'select',values)
        best=not h or selection(score)>max(selection(r['metrics']) for r in h)
        rec=dict(spec=cfg,reason=why,metrics=score,best=best,seconds=time.monotonic()-st)
        h.append(rec);write_rows(ch,h)
        j.add('comparison',**rec)
        print(len(h),cfg['method'],cfg.get('threshold',''),round(score['current@1'],4),round(score['value_recall'],4),round(score['contamination@5'],4),best,flush=True)
    leader=max(h,key=lambda r:selection(r['metrics']))
    top=max(h,key=lambda r:(r['metrics']['current@1'],r['metrics']['value_recall']))
    compact=max((r for r in h if r['spec'].get('keep')=='single'),key=lambda r:selection(r['metrics']))
    arms={'main':leader['spec'],'best_top':top['spec'],'single':compact['spec'],'baseline':dict(method='basic'),
       'all_versions':dict(leader['spec'],keep='all'),'same_year':dict(method='dated',keep='same_year',ambiguity=0.),
       'time':dict(method='time',depth=2),'bm':dict(method='bm')}
    # Decision is saved before inspecting the internal validation check, let alone the test.
    lock=dict(code=hashes(),when=now(),sha=verify,arms=arms,dev=leader['metrics'],n=len(h),partitions=dict(n),history=sha(ch),
       fit_sha=sha(a),source=t,lib=importlib.metadata.version('scikit-learn'))
    save(VROOT/'lock.json',lock);j.add('frozen',sha=sha(VROOT/'lock.json'))
    test={k:rank_trial(c,items,truth,s,predictions,'lockbox',values) for k,s in arms.items()};save(VROOT/'internal.json',test)
    return lock
def submit():
    p=read(VROOT/'lock.json');assert p['sha']==validate_files() and p['code']==hashes() and sha(VROOT/'fit_values.npz')==p['fit_sha']
    if (VROOT/'receipts.json').exists():return
    dest=VROOT/'submission'
    with tempfile.TemporaryDirectory(dir=VROOT) as fn:
        tmp=Path(fn)
        for k in SETTINGS:
            for t in ['queries','statements']:
                name=f'{t}_{k}_test.jsonl';shutil.copyfile(ST/name,tmp/name)
        subprocess.run([sys.executable,'-B','-u','-m','agent.scale_link',str(tmp),str(dest)],cwd=ROOT,check=True,env={**os.environ,'PYTHONUTF8':'1'})
    sealed={k:{a:sha(dest/k/(a+'.jsonl')) for a in p['arms']} for k in SETTINGS}
    save(VROOT/'receipts.json',dict(sealed=sha(VROOT/'lock.json'),hashes=sealed,when=now()))
    Journal(VROOT/'journal').add('predictions_frozen',sha=sha(VROOT/'receipts.json'))
def compare(v1,v2,seed=9203):
    a=np.array(v1)-np.array(v2);rng=np.random.default_rng(seed)
    means=np.concatenate([a[rng.integers(0,len(a),size=(250,len(a)))].mean(axis=1) for _ in range(40)])
    return dict(delta=float(a.mean()),ci=np.quantile(means,[.025,.975]).tolist(),wins=int((a>0).sum()),losses=int((a<0).sum()))
def grade():
    lock=read(VROOT/'lock.json');seal=read(VROOT/'receipts.json');assert seal['sealed']==sha(VROOT/'lock.json')
    assert lock['code']==hashes() and lock['sha']==validate_files()
    prior={r['fact_key'] for r in rows(ST/'key_anchor_free_test.jsonl')}
    score={}
    for k in SETTINGS:
        y=load_truth(k,'test');s,qs=load_public(k,'test');values={i:unpack(t)[2] for i,t,*_ in s}
        assert len(y)==len(qs)==2904 and len(s)==15809
        parsed_ok=sum(normalize(gold) in {values[i] for i in current} for _,current,_,gold in y.values())
        split={g:[] for g in ['all','additional','earlier','parallel']}
        for q,(_,current,fact,gold) in y.items():
            split['all'].append(q);split['earlier' if fact in prior else 'additional'].append(q)
            if len({values[i] for i in current})>1:split['parallel'].append(q)
        assert len(split['additional'])==2436 and len(split['earlier'])==468
        out=dict(groups={g:{} for g in split},parsed_compatible=parsed_ok,mean_distinct=statistics.mean(len({values[i] for i in z[1]}) for z in y.values()))
        raw={}
        for method,h in seal['hashes'][k].items():
            f=VROOT/'submission'/k/(method+'.jsonl');assert sha(f)==h
            qrows=rows(f);rank={r['query_id']:r['ranking'] for r in qrows}
            assert len(qrows)==len(rank)==len(y) and rank.keys()==y.keys()
            assert all(all(u in values for u in r) for r in rank.values())
            z={q:metric(r,y[q],values) for q,r in rank.items()};raw[method]=z
            for label,ids in split.items():out['groups'][label][method]=avg([z[q] for q in ids])
            test=subprocess.run([sys.executable,'-B',str(ST/'evaluate.py'),'--key',str(ST/f'key_{k}_test.jsonl'),'--submission',str(f)],stdout=subprocess.PIPE,check=True,env={**os.environ,'PYTHONUTF8':'1'})
            cli=json.loads(test.stdout);assert cli['n_queries']==len(y)
            assert all(math.isclose(cli[m],out['groups']['all'][method][m]) for m in FIELDS)
        out['delta']={tag:{method:{m:compare([raw['main'][q][m] for q in split[tag]],[raw[method][q][m] for q in split[tag]]) for m in ('current@1','value_recall','contamination@5')} for method in ('baseline','single','time')} for tag in ('all','additional')}
        score[k]=out
        print('official',k,parsed_ok,out['groups']['all']['main'],flush=True)
    return score
def run():
    low_priority()
    with single_lock(VROOT/'job.lock'):
        if (VROOT/'results.json').exists():
            assert read(VROOT/'results.json')==grade();print('reproduced');return
        develop();submit()
        assert not (OUT/'STOP').exists()
        a=grade();save(VROOT/'results.json',a);Journal(VROOT/'journal').add('scored',sha=sha(VROOT/'results.json'))
if __name__=='__main__':run()

