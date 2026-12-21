"""Post-hoc attribution. No test result modifies a released candidate."""
from agent.common import *
from evaluate import metric,respond,one,reference,interval
from govern import rank
from propose import A,neighbors
from adapt import infer_shape
from features import DER,inputs
from collections import Counter,defaultdict
from statistics import mean
def analyze():
    options=[m for k in A for m in neighbors(k)]
    out={}
    for tag,base in [('generation',OUT),('adapt',DER)]:
        sel=read(base/'selection.json');scores=sel['scores'];frozen=sel['ceiling']
        def measured(k):return rank(k,scores[k],scores['direct'])
        single=sel['single'];control=scores[single]
        feasible=[k for k in options if measured(k)[0] and scores[k]['good']>=control['good'] and scores[k]['miss']<=control['miss'] and scores[k]['bad']<=control['bad']]
        strict=max(feasible,key=measured) if feasible else None
        out[tag]=dict(frozen=frozen,preference=strict,passing=len(feasible),dev_eligible=sum(measured(k)[0] for k in options),parts={})
        for part,subsets in [('challenge',['challenge']),('historical',['transfer','regression'])]:
            obs=[];labels={};texts={}
            for sp in subsets:
                obs+=rows(base/sp/'views.jsonl.gz')
                labels.update({i:dict(r,cluster=sp+'/'+r['cluster']) for i,r in reference(sp).items()})
                texts.update({r['id']:r['text'] for r in inputs(sp)})
            preds={n:[respond(r,n) for r in obs] for n in options}
            by={n:metric(z,labels) for n,z in preds.items()}
            z=Counter();by_family=defaultdict(Counter)
            for i,r in enumerate(obs):
                k=r['id'];y=labels[k];goal=[y['action'],y['targets']]
                answers={json.dumps(preds[m][i]['answer']) for m in options}
                found=json.dumps(goal) in answers
                possible=infer_shape(texts[k],y['targets']) is not None
                first=preds[single][i]['answer'];second=preds[frozen][i]['answer']
                if y['action']=='WRITE':
                    z.update(need=1,any_correct=found,none_correct=not found,unrepresentable=not possible,
                             representable_but_absent=possible and not found,at_ceiling=second==goal,unused=found and second!=goal)
                    by_family[y['family']].update(need=1,any_correct=found,chosen_correct=second==goal)
                if first!=second:
                    z.update(changed=1,prevented_bad=first[0]=='WRITE' and first!=goal and second[0]!='WRITE',
                        lost_good=first[0]=='WRITE' and first==goal and second[0]!='WRITE',salvaged=first!=goal and second==goal)
            assert z['need']==z['none_correct']+z['any_correct']
            if tag=='adapt':assert z['unrepresentable']+z['representable_but_absent']==z['none_correct']
            out[tag]['parts'][part]=dict(summary=dict(z),per_family={k:dict(v) for k,v in by_family.items()},
                single=by[single],ceiling_choice=by[frozen],protected=by[strict] if strict else None)
            print(tag,part,strict,dict(z),flush=True)
    f=OUT/'opportunity.json'
    if f.exists():assert read(f)==out
    else:save(f,out)
    return out
if __name__=='__main__':analyze()
