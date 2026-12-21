"""Frozen deterministic inference. Input directory explicitly contains only statements/queries.
No task keys, oracle labels, test-accuracy files or example generators are needed.
"""
from .common import *
from .linker import Corpus,normalize,load_public,unpack
from .research import choose
import importlib.util
def accessible(track,folder):
    p=Path(folder)
    allowed=['queries_'+track+'_test.jsonl','statements_'+track+'_test.jsonl','extra_names.json']
    if any(f.name not in allowed for f in p.iterdir()):raise ValueError('non-public file in staging')
    return load_public(track,'test',folder=p)
def trivial_module():
    s=importlib.util.spec_from_file_location('trivial',ST/'trivial_baselines.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
    return m
def make(track,staged,dest,selection):
    start=time.perf_counter()
    s,q=accessible(track,staged)
    c=Corpus(s)
    t0=time.perf_counter();items=c.decorate(q);t1=time.perf_counter()
    saved={}
    def persist(label,sub):
        assert len(sub)==len(q) and len({r['query_id'] for r in sub})==len(q)
        assert all(len(x['ranking'])==len(set(x['ranking'])) for x in sub)
        if not label.startswith('public_'):assert all(len(r['ranking'])==5 for r in sub)
        path=dest/(label+'.jsonl')
        write_rows(path,sub);saved[label]=sha(path)
    def pred(label,rankings):persist(label,[dict(query_id=r['q'],ranking=c.identifiers(order)) for r,order in zip(items,rankings,strict=True)])
    arms=dict(main=selection['winner'],literal=dict(mode='exact'),simple=dict(mode='latest'),bm25=dict(mode='bm',guard=0),
              tuned_bm=selection['bm'],bm_top2=dict(mode='bm',guard=2))
    durations={};firsts=[]
    for label,cfg in arms.items():
        if cfg['mode']=='learned':raise RuntimeError('learned winners require a separately frozen fitted model, no test training')
        t=time.perf_counter_ns();preds=[choose(c,r,cfg) for r in items];durations[label]=(time.perf_counter_ns()-t)/1e6
        if label=='main':firsts=[p[0] for p in preds]
        pred(label,preds)
    pred('no_suppression',[[f]+[i for i in r['bm'] if i!=f][:4] for f,r in zip(firsts,items)])
    # The main rankings already exist. Only the clearly marked diagnostic has external names.
    c.aliases={k:set(v) for k,v in read(Path(staged)/'extra_names.json').items()}
    pred('assisted',[choose(c,r,dict(mode='inventory')) for r in items])
    del c.aliases
    module=trivial_module()
    for mode in ('verbatim','trigram'):
        feed=[dict(text=t,t=ts,id=i) for i,t,y,ts in s]
        qs=[dict(question=t,query_id=i) for i,t in q]
        persist('public_'+mode,[dict(query_id=r['query_id'],ranking=r['ranking'][:5]) for r in module.run(feed,qs,mode)])
    save(dest/'timing.json',dict(records=len(s),queries=len(q),unmatched_docs=c.stats.get('',0),
             unmatched_queries=sum(unpack(t,True)[0]=='' for i,t in q),build_ms=(t0-start)*1e3,decorate_ms=(t1-t0)*1e3,rank_ms=durations,
             stored=len(c.docs),cached_auxiliary_counts=dict(subject_slots=len(c.lookup),postings=sum(len(a) for a in c.inverted.values()))))
    return saved
if __name__=='__main__':
    track=sys.argv[1];staged=Path(sys.argv[2]);dest=Path(sys.argv[3])
    selection=json.loads(sys.argv[4])
    dest.mkdir(parents=True,exist_ok=True)
    print(json.dumps(make(track,staged,dest,selection)))

