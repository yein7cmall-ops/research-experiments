"""Greedy rule discovery under a hard zero-additional-miss gate and held-back dev veto."""
from write_guard import signals,apply_guard,GuardedMemory
from memory2b import assess,normalize,Memory
from extract import ROOT,get,sha,stable
from itertools import combinations
from collections import Counter,deque
import random,math,sys,statistics,json
from pathlib import Path
CONTROL=[['proxy'],['no_access'],['unresolved'],['second_disagrees']]
def score(rows,method):
    a=Counter()
    for x in rows:
        y=x['gold'];p=x[method];a['n']+=1;a['ok']+=p==y
        a['good']+=p==y=='WRITE';a['bad']+=p=='WRITE' and y!='WRITE'
        a['miss']+=y=='WRITE' and p!='WRITE';a['need']+=y=='WRITE'
        a['ask']+=p=='ASK';a['over']+=p=='ASK' and y!='ASK';a['rightAsk']+=y==p=='ASK';a['needAsk']+=y=='ASK'
        a['tokens']+=x['tokens'];a['calls']+=x['calls']
    return dict(a)
def paired(rows,before='base',after='guard'):
    groups={}
    for x in rows:
        a=groups.setdefault(x['group'],[0,0,0,0]);a[0]+=1
        a[1]+=int(x[before]=='WRITE' and x['gold']!='WRITE')-int(x[after]=='WRITE' and x['gold']!='WRITE')
        a[2]+=int(x[after]==x['gold'])-int(x[before]==x['gold'])
        a[3]+=int(x[before]==x['gold']=='WRITE')-int(x[after]==x['gold']=='WRITE')
    sets=list(groups.values());n=len(sets);rng=random.Random(181215)
    ts=[[],[],[]]
    for i in range(10000):
        batch=rng.choices(sets,k=n);cnt=sum(z[0] for z in batch)
        for j,buf in enumerate(ts):buf.append(sum(z[j+1] for z in batch)*100/cnt)
    def bounds(xs):
        z=sorted(xs);return [round(z[249],2),round(z[9749],2)]
    return dict(groups=n,improved_groups=sum(a[1]>0 for a in sets),lost_good_groups=sum(a[3]>0 for a in sets),bad_reduction=bounds(ts[0]),gain=bounds(ts[1]),lost_good=bounds(ts[2]))
def qualify(rows):
    before=score(rows,'base');after=score(rows,'guard')
    return after['bad']<before['bad'] and after['good']>=before['good'] and after['miss']<=before['miss'] and after['ok']>=before['ok'] and after['tokens']<=before['tokens']
def prepare():
    old=ROOT.parent/'round17'
    a=get(old/'audited.json');p=get(old/'release_predictions.json')['records'];out=[]
    for k in ['development','transfer','interactive','release']:
        for i,d in enumerate(a[k]):
            q=normalize(d['q']);reads=p[i]['reads'] if k=='release' else d['reads']
            assert all(isinstance(x,dict) for x in reads)
            out.append(dict(split=k,id=d['id'],group=k+'-'+str(d['group']),gold=d['gold'],q=q,reads=reads,required=d['after']))
    return out
def replay(row):
    calls=deque(row['reads'])
    def read(q):
        a=calls.popleft();assert a['q']==q;return a['response']
    v=assess(row['q'],read)
    assert v['action']==row['required'] and not calls,(row['id'],v)
    ft=signals(row['q'],v)
    return dict(id=row['id'],group=row['group'],gold=row['gold'],q=row['q'],base=v['action'],calls=len(row['reads']),
                tokens=v['tokens'],split=row['split'],v=v,bits=ft)
def learn(rows):
    # Training uses the old development, transfer and release cases. The historical 120 are a separate veto set.
    positive=[i for i,x in enumerate(rows) if x['base']=='WRITE']
    fit={i for i in positive if rows[i]['split']!='interactive'}
    check=set(positive)-fit
    rules={};steps=[];selected=[];blocked=set()
    for i in positive:
        bits=sorted(rows[i]['bits'])
        for r in (1,2):
            for k in combinations(bits,r):rules.setdefault(k,set()).add(i)
    for t in range(12):
        cand=[];failed=Counter()
        for term,index in sorted(rules.items()):
            reached=(index-blocked)&fit
            if len({rows[i]['group'] for i in reached})<2:failed['too_narrow']+=1;continue
            if any(rows[i]['gold']=='WRITE' for i in reached):failed['lost_training_write']+=1;continue
            ask=sum(rows[i]['gold']=='ASK' for i in reached)
            if ask*2<len(reached):failed['mainly_should_cancel']+=1;continue
            if any(rows[i]['gold']=='WRITE' for i in check&index):failed['lost_validation_write']+=1;continue
            groups=len({rows[i]['group'] for i in reached})
            # Prefer repeated evidence over a long tail of variants from one group.
            welfare=4*groups+min(len(reached),2*groups)+ask*.25-2*(len(term)-1)
            cand.append((welfare,groups,-len(term),term,len(reached),ask))
        if not cand:steps.append(dict(round=t+1,stop=True,rejected=failed));break
        _,groups,_,term,n,ask=max(cand)
        selected.append(list(term));blocked.update(rules[term])
        steps.append(dict(round=t+1,chose=list(term),groups=groups,mistakes_addressed=n,corrected=ask,
                          eligible=len(cand),rejected=failed,still_bad=sum(rows[i]['gold']!='WRITE' for i in fit-blocked)))
    return dict(rules=selected,history=steps,examined=len(rules),control=CONTROL,train_size=len(rows)-120,dev_veto=120)
def grade(rows,policy):
    for x in rows:
        for k,p in [('guard',policy['rules']),('static',CONTROL)]:
            v=apply_guard(x['q'],x['v'],p)
            x[k]=v['action']
            if k=='guard':x['rule']=v.get('guard')
    return {k:{arm:score([x for x in rows if x['split']==k],arm) for arm in ('base','static','guard')} for k in sorted({x['split'] for x in rows})}
def main(root=ROOT):
    file=root/'write_training.json.gz'
    from extract import emit,load
    if not file.exists():emit(file,prepare())
    rows=[replay(z) for z in load(file)]
    policy=learn(rows);report=grade(rows,policy)
    stable(root/'write_policy.json',policy);stable(root/'write_dev.json',report)
    desc={k:sha(root/k) for k in ('write_policy.json','write_training.json.gz','write_guard.py','learn_write.py','memory2b/store.py','protocol.json')}
    stable(root/'write_freeze.json',desc)
    print(json.dumps(policy,ensure_ascii=False))
    for k,v in report.items():print(k,[(arm,x['ok'],x['good'],x['bad'],x['miss']) for arm,x in v.items()])
if __name__=='__main__':main()
