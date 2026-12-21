"""Development environment. Fitting and model selection are separated by query.
No test inputs or labels are opened by this module.
"""
from .linker import *
from .common import atomic,write_rows,save,load,ROOT,now
from pathlib import Path
import numpy as np
from functools import lru_cache
import importlib.util
import json
TRACKS=['full_corpus_anchor_free','anchor_free','anchor_free_natural_fallback','anchor_free_natural','anchored']
FIELDS=('current@1','stale_rate','miss_rate','current@5','contamination@5')
def scorer():
    spec=importlib.util.spec_from_file_location('frozen_stale',ST/'evaluate.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod.score_one
score_one=scorer()
def keys_dev(track):
    assert track in TRACKS
    return {r['query_id']:(frozenset(r['fact_ids']),frozenset(r['current_ids'])) for r in rows(ST/f'key_{track}_val.jsonl')}
def measure(order,y):
    assert len(order)==5==len(set(order))
    return score_one(order,*y,5)
def summ(stats):
    n=len(stats)
    return {'n':n,**{k:sum(x[k] for x in stats)/n for k in FIELDS}}
def training_rows(corpus,records,gold):
    X=[];Y=[];W=[]
    for r in records:
        if r['fold']!='fit':continue
        for i,f,_,_ in r['candidates']:
            X.append(f);Y.append(int(corpus.ss[i][0] in gold[r['q']][1]));W.append(1/len(r['candidates']))
    return np.array(X),np.array(Y),np.array(W)
def fit_model(env,cfg):
    if cfg['mode']!='learned':return None
    X,Y,W=training_rows(env.c,env.items,env.gold)
    family=cfg['method'];seed=cfg.get('seed',79);strength=cfg.get('strength',1)
    if family=='linear':
        from sklearn.linear_model import LogisticRegression
        mdl=LogisticRegression(C=strength,max_iter=1200,random_state=seed)
    elif family=='forest':
        from sklearn.ensemble import ExtraTreesClassifier
        mdl=ExtraTreesClassifier(n_estimators=80,min_samples_leaf=int(strength),max_features=.7,n_jobs=1,random_state=seed)
    elif family=='trees':
        from sklearn.ensemble import HistGradientBoostingClassifier
        mdl=HistGradientBoostingClassifier(max_iter=50,max_leaf_nodes=int(strength),max_depth=4,min_samples_leaf=8,early_stopping=False,random_state=seed)
    else:raise ValueError('model family')
    return mdl.fit(X,Y,sample_weight=W if cfg.get('weighted') else None)
def learned_scores(mdl,items):
    if mdl is None:return [None]*len(items)
    counts=[len(r['candidates']) for r in items]
    X=np.array([v[1] for r in items for v in r['candidates']])
    scores=mdl.predict_proba(X)[:,1] if len(X) else []
    offsets=np.cumsum([0]+counts)
    return [list(map(float,scores[a:b])) for a,b in zip(offsets,offsets[1:])]
def rank(c,r,cfg,sc=None):
    return c.top(r,mode=cfg['mode'],model_scores=sc,guard=cfg.get('guard',1),weight=cfg.get('weight',1.0))
class Environment:
    def __init__(self,name):
        assert name in TRACKS
        self.name=name;self.gold=keys_dev(name);s,q=load_public(name,'val')
        self.c=Corpus(s);self.items=self.c.decorate(q)
        assert set(x['q'] for x in self.items)==set(self.gold)
    def execute(self,cfg,group='select'):
        assert group in ['fit','select','lockbox','val']
        items=[r for r in self.items if group=='val' or r['fold']==group]
        model=fit_model(self,cfg)
        scores=learned_scores(model,items)
        out=[];why=Counter();examples=[]
        if cfg['mode']=='dense':
            sub=OUT/'minilm'/'val'/(self.name+'__'+cfg['arm']+'.jsonl')
            lookup={r['query_id']:r['ranking'] for r in rows(sub)}
        for r,sc in zip(items,scores):
            order=lookup[r['q']][:5] if cfg['mode']=='dense' else self.c.identifiers(rank(self.c,r,cfg,sc))
            y=self.gold[r['q']]
            m=measure(order,y)
            if m['current@1']<1:
                any_match=any(self.c.ss[i][0] in y[1] for i,*_ in r['candidates'])
                tag='omitted' if not any_match else ('stale' if m['stale_rate'] else 'collision')
                why[tag]+=1
                if len(examples)<12:examples.append([r['q'],tag])
            out.append(m)
        return dict(summary=summ(out),failures=dict(why),examples=examples)
def initial():
    env=Environment(TRACKS[0])
    output={}
    for cfg in [{'mode':'bm','guard':0},{'mode':'bm','guard':2},{'mode':'bm','guard':4},{'mode':'exact'},{'mode':'latest'},{'mode':'unique'},{'mode':'blend'},{'mode':'learned','method':'linear'},{'mode':'learned','method':'forest','strength':2}]:
        r=env.execute(cfg);output[digest(cfg)[:10]]=dict(cfg=cfg,**r)
        print(cfg,[round(r['summary'][k],3) for k in FIELDS],r['failures'],flush=True)
    save(OUT/'initial.json',output)
if __name__=='__main__':initial()
