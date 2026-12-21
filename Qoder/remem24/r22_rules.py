"""Exact finite identifiability, separately from the language reader. No labels for unasked queries are passed to a planner.
The numbering of the cube has no semantic meaning. Permutation and flip symmetries are audited.
"""
import itertools,json,math
from functools import lru_cache
from collections import Counter,defaultdict
from pathlib import Path
from r21_feedback import design,reconstruct,signatures,key,put,J,H,arrange
D=Path('runs/R22');cube=list(itertools.product((0,1),repeat=3));xs=tuple(range(8));all_rules=tuple(itertools.product((0,1),repeat=8))

def degree(f):return sum(any(f[v]!=f[v^(4>>j)] for v in xs) for j in range(3))

groups={j:tuple(f for f in all_rules if degree(f)==j)for j in range(4)}
restricted=tuple(f for f in all_rules if degree(f)<=2)

def signature(f,cells):return tuple(f[v]for v in cells)

def split(h,cell):return tuple(tuple(r for r in h if r[cell]==y)for y in [0,1])

@lru_cache(None)
def optimum(h):
    # lexicographic optimum (worst-case probes, total path length) for equally weighted rules. Compute expected-cost alternative separately.
    if len(h)==1:return 0,0,None
    choices=[]
    for v in xs:
        l,r=split(h,v)
        if not l or not r:continue
        a=optimum(l);b=optimum(r);choices.append((1+max(a[0],b[0]),len(h)+a[1]+b[1],v))
    return min(choices)

@lru_cache(None)
def least_total(h):
    if len(h)==1:return 0,0,None
    options=[]
    for v in xs:
        l,r=split(h,v)
        if not l or not r:continue
        a=least_total(l);b=least_total(r);options.append((len(h)+a[0]+b[0],1+max(a[1],b[1]),v))
    return min(options)

def choose(h):
    if len(h)<2:return None
    return optimum(tuple(h))[2]

def trace(f,initial=restricted,first=(),greedy=False):
    remaining=initial;history=[];trust=[]
    while len(remaining)>1:
        if len(history)<len(first):q=first[len(history)]
        else:
            if greedy:q=min(xs,key=lambda j:abs(len(remaining)-2*sum(v[j]for v in remaining)))
            else:q=choose(remaining)
        assert q is not None and q not in history
        history.append(q);label=f[q]
        remaining=tuple(v for v in remaining if v[q]==label)
        if not remaining:return history,(),trust
        uncertain=[i for i in xs if len({v[i]for v in remaining})>1]
        known=[i for i in xs if i not in history and i not in uncertain];trust.append((len(known),sum(remaining[0][i]!=f[i]for i in known)))
    return history,remaining,trust

def closed(h,first=(),greedy=False):
    buckets=Counter();cert=0;steps=0;coverage=[];counts=Counter()
    for f in h:
        queries,candidates,proof=trace(f,h,first,greedy);assert candidates==(f,) and not any(v for _,v in proof)
        buckets[len(queries)]+=1;steps+=len(queries);cert+=8-len(queries);counts[(degree(f),len(queries))]+=1
        coverage.append([proof[min(i,len(queries))-1][0]for i in range(1,9)])
    return dict(n=len(h),histogram=dict(buckets),worst=max(buckets),mean=steps/len(h),states_inferred=cert,by_degree={f'{k[0]}/{k[1]}':v for k,v in counts.items()},
        unasked_supported_per_rule_if_stop_after_budget=[sum(col)/len(h)for col in zip(*coverage)])

def misspec():
    # Every choice of 3 distinct feedback scenes with the R21 incidence property.
    words=[tuple('abc'[j]+str(v)for j,v in enumerate(z)) for z in cube]
    designs=[q for q in itertools.combinations(xs,3)if len(set(signatures([words[i]for i in q]).values()))==6 and all(0<sum(sig)<3 for sig in signatures([words[i]for i in q]).values())]
    assert len(designs)==8;counts={};counterexample=None
    for n,group in groups.items():
        c=Counter()
        for trial in designs:
            for f in group:
                events=[('task',True,True,words[v],'XY'[f[v]])for v in trial];got=reconstruct(events);c['n']+=1
                if got is None:c['defer']+=1;continue
                c['commit']+=1
                def pred(v):
                    z,=set(words[v])&set(got);return 'XY'.index(got[z])
                assert all(pred(i)==f[i]for i in trial)
                loss=[i for i in xs if i not in trial and pred(i)!=f[i]]
                c['errors']+=len(loss);c['held']+=5;c['wrong_rule']+=int(bool(loss));c['right_rule']+=int(not loss)
                if n==2 and counterexample is None and loss:
                    counterexample=dict(observed=[(cube[i],f[i])for i in trial],false_commit=got,witness=cube[loss[0]],pred=pred(loss[0]),true=f[loss[0]],truth=f)
        counts[str(n)]=dict(c)
    return counts,counterexample,designs

def unresolved(h,plans):
    result=Counter()
    for trial in plans:
        v=Counter(signature(rule,trial)for rule in h)
        for size in v.values():result[size]+=size
    return dict(result)

def main():
    assert [len(groups[z])for z in range(4)]==[2,6,30,218]
    counts,ex,plans=misspec();assert counts['1']['right_rule']==48 and counts['2']['right_rule']==0
    nonadaptive=[]
    for i in xs+(8,):
        trials=list(itertools.combinations(xs,i));ids=sum(len({signature(v,q)for v in restricted})==len(restricted)for q in trials);nonadaptive.append((i,ids,len(trials)))
    single=closed(groups[1]);pair=closed(restricted);baseline=closed(restricted,greedy=True);pref=[closed(restricted,q)for q in plans]
    assert (pair['worst'],round(pair['mean']*len(restricted)))==optimum(restricted)[:2]
    assert all(r['worst']==pref[0]['worst']and r['mean']==pref[0]['mean'] for r in pref)
    assert nonadaptive[-2][1]==8
    # Under unrestricted rules no observed trace licenses an unseen action.
    for k in range(8):
        assert len({signature(f,xs[:k])for f in all_rules})==2**k
        for v in xs[k:]:assert len({signature(f,xs[:k]+(v,))for f in all_rules})==2**(k+1)
    open_errors=Counter()
    for f in groups[3]:
        used,h,proof=trace(f);open_errors['cases']+=1;open_errors['detected']+=int(not h);open_errors['false_commit']+=int(bool(h))
        if h:open_errors['cases_not_asked']+=8-len(used);open_errors['wrong_not_asked']+=sum(h[0][v]!=f[v]for v in xs if v not in used)
    out=dict(study='Exhaustive three-variable problem, not a claim about interactions in natural users. Counts over Boolean functions are sensitivity tests, not estimates of prevalence.',source=H(Path(__file__).read_bytes()),
        families=[len(groups[z])for z in range(4)],all_probe_designs=56,nonconstant_designs=len(plans),prior=counts,example=ex,ambiguity_after_R21=unresolved(restricted,plans),single=single,at_most_two=pair,greedy=baseline,prefix_then_expand=pref[0],
        optimum_min_worst_cost=optimum(restricted),optimum_min_total_cost=least_total(restricted),fixed_identification=nonadaptive,
        open_against_three_factor=open_errors,any_rule='With all 256 functions allowed, every unseen cell has both completions after any proper subset. Abstention or obtaining evidence is necessary for exact guarantees.')
    put(D/'exact.json',J(out));print('R21 out of model',counts,'example',ex);print('<=2 variables',pair,'greedy',baseline,'prefix',pref[0],'fixed',nonadaptive[-3:],'min total',least_total(restricted),'open errors',open_errors)
if __name__=='__main__':main()
