"""Fit only on development folds. One frozen policy, one fixed editor control, equal proposals."""
from extract import ROOT,load,stable,sha,get
from recall import NAMES,BASE,STRONG,rank
import math,random,statistics,sys
from pathlib import Path
ROUNDS=8;WIDTH=12
def quality(rows,w,details=False):
    out=[];ranks=[]
    for d in rows:
        assert d['fold'] in ('propose','select')
        pred=rank(d['x'],w)
        gold=d['gold'];ids=d.get('unique',list(range(len(pred))))
        g=sorted(min(pred.index(i)+1 for i in gold if ids[i]==label) for label in {ids[i] for i in gold})
        worst=max(g,default=1_000_000) if len(g)==d['total'] else 1_000_000
        ranks.append(pred)
        out.append((int(worst<=5),sum(1/math.log2(1+i) for i in g)/max(1,d['total']),int(worst<=3),int(worst<=10)))
    q=tuple(round(sum(col),7) for col in zip(*out))
    return (q,ranks) if details else q
def residual(rows,ranks):
    # Learn which features place the last missed support above strong non-supports.
    delta=[0.]*len(NAMES);errors=0
    for d,order in zip(rows,ranks,strict=True):
        X=d['x'];gold=set(d['gold'])
        miss=[i for i in order[5:] if i in gold]
        imp=[i for i in order[:5] if i not in gold]
        if not imp or not miss:continue
        errors+=1
        for k in range(len(delta)):
            diff=statistics.mean(X[i][k] for i in miss)-statistics.mean(X[i][k] for i in imp)
            delta[k]+=diff
    return [v/max(1,errors) for v in delta],errors
def norm(x):
    a=sum(abs(v) for v in x) or 1.
    return [round(v/a,7) for v in x]
def proposals(active,direction,history,t,adaptive=True):
    rng=random.Random(900173+t)
    out=[]
    if t==0:out.append((norm(STRONG),'fixed blend'))
    while len(out)<WIDTH:
        i=len(out)
        # The static proposer's seed and mutation actions never depend on training outcomes.
        if not adaptive or t==0:
            v=[rng.triangular(-.06,.25,.015) for k in NAMES]
            v[0]+=rng.uniform(.25,1.0);v[1]+=rng.uniform(.15,1.2)
            if i%3==1:v=[0. if k>2 and rng.random()<.73 else z for k,z in enumerate(v)]
            out.append((norm(v),'random bank'))
            continue
        strength=[.08,.18,.35,.65][i%4];v=active.copy()
        if i<4:
            for k in range(len(v)):
                v[k]+=strength*direction[k]*(1.+max(0.,history[k]))
            reason='residual'
        elif i<9:
            priorities=[max(.005,abs(g)+.06+min(.25,abs(h))) for g,h in zip(direction,history)]
            k=rng.choices(range(len(v)),weights=priorities,k=1)[0]
            v[k]+=strength*(1 if direction[k]>=0 else -1)
            reason='coordinate '+NAMES[k]
        else:
            for k in range(len(v)):
                v[k]+=strength*(rng.uniform(-.10,.10)+direction[k]*.5+history[k]*.25)
            reason='exploration'
        out.append((norm(v),reason))
    return out
def optimize(train,select,adaptive=True):
    current=BASE.copy();history=[0.]*len(NAMES);trials=[];nominees=[BASE.copy()]
    for t in range(ROUNDS):
        before,order=quality(train,current,True)
        delta,errors=residual(train,order)
        bank=proposals(current,delta,history,t,adaptive)
        scored=[(quality(train,w),w,r) for w,r in bank]
        best,w,method=max(scored,key=lambda item:item[0])
        accept=best>before
        if accept:
            history=[.5*h+(a-b) for h,a,b in zip(history,w,current)]
            current=w
        else:history=[v*.5 for v in history]
        # Each editor nominates the best of its 12 fresh attempts every round.
        nominees.append(w)
        trials.append(dict(round=t+1,before=before,miss=errors,best=best,operation=method,accepted=accept,
          after=quality(train,current),candidate=w,attempts=[dict(q=q,w=ww,op=op) for q,ww,op in scored]))
    # Only now look at the 40 selection examples. Never send them back to proposal generation.
    values=[(quality(select,w),quality(train,w),-i) for i,w in enumerate(nominees)]
    selected=-max(values)[2]
    return dict(policy=nominees[selected],round=selected,trace=trials,selection=values,selected_score=values[selected])
def fit(root=ROOT):
    tr,va=[load(root/(p+'.json.gz')) for p in ('propose','select')]
    assert len(tr)==80 and len(va)==40 and not {d['id'] for d in tr}&{d['id'] for d in va}
    a=optimize(tr,va);b=optimize(tr,va,False)
    # Precommitted candidate is the adaptive one, regardless of the fixed-control result.
    ranking=dict(features=NAMES,selected=a['policy'],static=b['policy'],base=BASE,fixed=STRONG)
    stable(root/'ranking.json',ranking)
    stable(root/'training_log.json',dict(loops=ROUNDS,budget=ROUNDS*WIDTH,adaptive=a,static=b))
    return ranking
if __name__=='__main__':
    root=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT
    ranking=fit(root)
    log=get(root/'training_log.json')
    hashes={k:sha(root/k) for k in ['ranking.json','training_log.json','protocol.json','learn.py','recall.py','extract.py','report_recall.py']}
    stable(root/'ranking_lock.json',hashes)
    for k in ('adaptive','static'):print(k,log[k]['round'],log[k]['selected_score'])
    print('Frozen. No test scores computed.')
