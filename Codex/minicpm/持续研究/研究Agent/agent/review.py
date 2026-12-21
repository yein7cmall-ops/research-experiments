"""Extra diagnostics frozen separately from the primary routing protocol."""
from .common import *
from .scope_score import ARMS,FILES,feat,input_rows,golds,measure
from .memory import Agent,Ledger,Decision
import re
from collections import Counter
from sklearn.linear_model import LogisticRegression
PROTOCOL='3d513c4ebbd035c208a42ae089af9e90684c65683358467f7fe50c55f1dca61f'
def protection(text):
    protect=set()
    for m in re.finditer(r'\[([GHJK])\]\s*(?:的|[.·:/-])?\s*\[([XYZ])\]',text):
        pre=text[max(0,m.start()-22):m.start()];post=text[m.end():m.end()+25]
        if (re.search(r'(?:不要改|不改|保留|不动|只读|leave|keep|do not edit)\s*$',pre,re.I)
          or re.match(r'\s*(?:保持不动|不动|不改|保持原样|只读|沿用|unchanged|read.only|stays? unchanged)',post,re.I)):
            protect.add(m[1]+'.'+m[2])
    return protect
def vote(r,which):
    seq=[r['pred'][k] for k in which]
    counts=Counter(json.dumps(x['decision']) for x in seq)
    winner,n=counts.most_common(1)[0]
    ans=json.loads(winner) if n>=(3 if which==ARMS else len(which)) else ['HOLD',[]]
    return dict(answer=ans,reviewed=len(seq)-1,input=sum(d['tokens'] for d in seq),
                output=sum(d['output'] for d in seq),capped=sum(int(d['capped']) for d in seq))
def risk_fit():
    x=input_rows('calibration');y=golds('calibration')
    writes=[r for r in x if r['pred']['direct']['decision'][0]=='WRITE']
    fit=LogisticRegression(C=1.,solver='liblinear',random_state=321)
    fit.fit([feat(r,'direct') for r in writes],[int(r['pred']['direct']['decision']==y[r['id']]) for r in writes])
    return fit
def policies(x,model):
    direct={v['id']:vote(v,ARMS[:1]) for v in x}
    protected={r['id']:dict(direct[r['id']]) for r in x}
    for r in x:
        p=protected[r['id']]
        if set(p['answer'][1]) & protection(r['text']):p['answer']=['HOLD',[]]
    committee={v['id']:vote(v,ARMS) for v in x};tri={v['id']:vote(v,ARMS[:3]) for v in x}
    everyone={}
    for r in x:
        a=committee[r['id']].copy()
        if any(r['pred'][k]['decision']!=a['answer'] for k in ARMS):a['answer']=['HOLD',[]]
        everyone[r['id']]=a
    score=model.predict_proba([feat(r,'direct') for r in x])[:,1]
    priority={r['id']:round(float(s),10) for r,s in zip(x,score,strict=True)}
    base=sorted([i for i,z in direct.items() if z['answer'][0]=='WRITE'],key=lambda i:(-priority[i],i))
    c=sorted(i for i,z in committee.items() if z['answer'][0]=='WRITE')
    n=min(len(base),len(c))
    return dict(direct=direct,explicit=protected,committee=committee,three_all=tri,four_all=everyone),dict(direct=base[:n],committee=c[:n])
def timing():
    stats=Counter()
    for change in ['edit','revoke','identical','indirect','unrelated','context']:
        for phase in ('during_read','after_read'):
            for j in range(32):
                put=lambda name,text,deps=[]:dict(op='put',id=name,text=text,deps=deps)
                db=Ledger();db.apply([put('user','v1'),put('fact','v1',['user']),put('view','v1',['fact'])])
                delayed=db.start_build('future',['view'])
                def modify():
                    if change=='context':agent.reset_context(('local',str(j)))
                    else:db.apply(dict(edit=[put('view','v2')],revoke=[dict(op='revoke',id='view')],
                         identical=[put('view','v1')],indirect=[put('user','v2')],unrelated=[put('note','n')])[change])
                def reader(text,route):
                    if phase=='during_read':modify()
                    return Decision('WRITE',('G.X',)),dict(calls=1)
                agent=Agent(db,['view'],reader)
                t=agent.begin(str(j));p=agent.read(t)
                if phase=='after_read':modify()
                ok=agent.finish(p)
                assert ok==(change=='unrelated')
                assert len(agent.intents)==int(ok)
                assert not agent.finish(p)
                derived=db.publish(delayed,'older summary')
                assert derived==(change in ('unrelated','context'))
                stats.update(tests=1,valid_preserved=ok,invalid_blocked=not ok,stale_artifact_blocked=not derived)
                agent.close()
    return dict(stats)
def run():
    assert sha(ROOT/'REVIEW.md')==PROTOCOL
    model=risk_fit()
    result=dict(plan=PROTOCOL,primary=sha(FILES/'selected.json'),timing=timing(),by_split={})
    store={}
    for split in ('transfer','regression'):
        spec,top=policies(input_rows(split),model);store[split]=(spec,top)
    for split,(spec,top) in store.items():
        y=golds(split)
        arm={k:measure(v,y) for k,v in spec.items()}
        assert arm['committee']==read(FILES/'results.json')[split]['committee']
        matched={k:dict(n=len(selected),bad=sum(spec[k][i]['answer']!=y[i] for i in selected)) for k,selected in top.items()}
        result['by_split'][split]=dict(metrics=arm,equal_writes=matched,predictions=digest([spec,top]))
        print(split,matched,'four-of-four',arm['four_all']['writes'],arm['four_all']['bad_write'])
    path=FILES/'review.json'
    if path.exists():assert read(path)==result
    else:save(path,result)
    return result
if __name__=='__main__':run()
