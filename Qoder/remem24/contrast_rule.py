"""R14: identify the one changed cause compatible with choices, then transfer it.
No access to author axes, query identifiers, phases, counterpart queries or outcomes.
Two independent binary conditions, observed as two unordered phrases, are assumed.
The unstructured language model is only a clause encoder. This is not a claim
that a model inferred project membership, user authority or the hypothesis class.
"""
from dataclasses import dataclass
from itertools import combinations,product
from collections import Counter
from functools import lru_cache
from math import sqrt
import numpy as np


@dataclass(frozen=True)
class Episode:
    uid: str
    owner: str
    field: str
    role: str
    words: tuple[str,str]
    choice: str


@dataclass(frozen=True)
class Revision:
    uid: str
    owner: str
    field: str
    role: str
    target: str


def active(log,owner,field):
    index={};dead=set();saved=[]
    for e in log:
        if not e.uid or e.uid in index:raise ValueError('duplicate episode')
        if isinstance(e,Revision):
            earlier=index.get(e.target)
            if not earlier or (earlier.owner,earlier.field)!=(e.owner,e.field):raise ValueError('invalid revision')
        elif not isinstance(e,Episode) or len(set(e.words))!=2:raise ValueError('malformed context')
        index[e.uid]=e
    for e in reversed(log):
        if e.uid in dead or e.role!='user' or (e.owner,e.field)!=(owner,field):continue
        if isinstance(e,Revision):dead.add(e.target)
        else:saved.append((tuple(sorted(e.words)),e.choice))
    return list(reversed(saved))


def unique_history(history):
    by_context={}
    for pair,v in history:
        key=tuple(sorted(pair))
        if key in by_context and by_context[key]!=v:return None
        by_context[key]=v
    return by_context


def infer(history):
    """Require an outcome-changing, one-clause contrast and the full four-clause vocabulary.
    Where the syntax of the history cannot identify two poles, do not guess its axis.
    """
    pairs=unique_history(history)
    if not pairs or len(pairs)<3:return None
    vocabulary=set().union(*(set(s) for s in pairs))
    if len(vocabulary)!=4 or len(set(pairs.values()))!=2:return None
    rules=set()
    for (x,v),(y,w) in combinations(pairs.items(),2):
        common=set(x)&set(y)
        if len(common)!=1 or v==w:continue
        lo,=set(x)-common;hi,=set(y)-common
        binding={lo:v,hi:w}
        if all(len(set(z)&set(binding))==1 and binding[next(iter(set(z)&set(binding)))]==label for z,label in pairs.items()):
            rules.add(tuple(sorted(binding.items())))
    if len(rules)!=1:return None
    rule,=rules
    return rule,tuple(sorted(vocabulary-set(dict(rule))))


@lru_cache(None)
def grams(text):
    text=''.join(c for c in text if c.isalnum())
    return Counter(text[i:i+n] for n in (1,2) for i in range(len(text)-n+1))


@lru_cache(None)
def lexical(a,b):
    x,y=grams(a),grams(b)
    denominator=sqrt(sum(v*v for v in x.values())*sum(v*v for v in y.values()))
    return sum(n*y[k] for k,n in x.items())/denominator if denominator else 0.


def assign(query,first,second,sim):
    """Align by factor, then identify the value within a factor, with no factor names."""
    x,y=sorted(query)
    def affinity(phrase,poles):return (sim(phrase,poles[0])+sim(phrase,poles[1]))/2
    diff=(affinity(x,first)-affinity(x,second))-(affinity(y,first)-affinity(y,second))
    if abs(diff)<1e-10:return None
    return (x,y) if diff>0 else (y,x)


def relation(history,query,sim):
    identified=infer(history)
    if identified is None:return None
    rule,other=identified;keys=tuple(dict(rule))
    alignment=assign(query,keys,other,sim)
    if alignment is None:return None
    phrase=alignment[0]
    delta=sim(phrase,keys[1])-sim(phrase,keys[0])
    if abs(delta)<1e-10:return None
    return rule[int(delta>0)][1]


def nearest(history,query,sim):
    # Select ONE intact prior episode. Exact ties resolve to the most recent.
    a,b=sorted(query)
    def distance(entry):
        (x,y),_=entry
        return max(sim(a,x)+sim(b,y),sim(a,y)+sim(b,x))
    return max(reversed(history),key=distance)[1] if history else None


def additive(history,query,vectors):
    # Single least-squares estimate on the same representations. Free intercept.
    table=unique_history(history)
    if not table:return None
    choices=sorted(set(table.values()))
    if len(choices)!=2:return None
    center=lambda ab:(vectors[ab[0]]+vectors[ab[1]])/2
    X=np.stack([center(k) for k in table]);y=np.array([1. if v==choices[1] else -1. for v in table.values()]);u=X.mean(0);X=X-u
    dual=np.linalg.solve(X@X.T+np.eye(len(X))*.25,y-y.mean())
    margin=(center(query)-u)@X.T@dual+y.mean()
    return None if abs(margin)<1.e-10 else choices[int(margin>0)]


def unrestricted(history,query,sim):
    """For an unrestricted function, the fourth corner is not determined by three.
    Infer which clauses form a public axis from co-occurrence, not annotated names.
    Return the answer only for an observed cell. Never infer a missing cell by fiat.
    """
    table=unique_history(history)
    if not table or len(table)<3:return None
    vocabulary=set().union(*(set(k)for k in table))
    if len(vocabulary)!=4:return None
    layouts=[]
    for x in combinations(sorted(vocabulary),2):
        y=tuple(sorted(vocabulary-set(x)))
        if x<y and all(len(set(x)&set(k))==1 for k in table):layouts.append((x,y))
    if len(layouts)!=1:return None
    x,y=layouts[0];assigned=assign(query,x,y,sim)
    if assigned is None:return None
    out=[]
    for s,poles in zip(assigned,(x,y),strict=True):
        gap=sim(s,poles[1])-sim(s,poles[0])
        if abs(gap)<1.e-10:return None
        out.append(poles[int(gap>0)])
    return table.get(tuple(sorted(out)))


def action(owner,field,original,log,query,sim,*,single_factor=True):
    """A single field edit is allowed only after a matching source and a unique rule."""
    usable=active(log,owner,field)
    choice=(relation if single_factor else unrestricted)(usable,query,sim)
    result=dict(original)
    if choice is not None:result[field]=choice
    return result
