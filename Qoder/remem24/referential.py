"""R15. Reconstruct a scoped binary rule from correction evidence; adapt its
zero point from unlabelled local observations rather than other test examples.
No outcome codes, pair positions or labels enter this module at prediction time.
"""
from dataclasses import dataclass
from functools import lru_cache
from itertools import permutations
from contrast_rule import Episode,Revision,active,infer,assign,lexical,relation

EPS=1e-10
ARMS=('relative','old','global','lexical','lexical_relative','prototype','unrelated')
REFS=('old','global','lexical_relative','prototype')


@dataclass(frozen=True)
class Rule:
    poles: tuple
    outcomes: tuple
    nuisance: tuple


def reconstruct(log,scope,key):
    result=infer(active(log,scope,key))
    if result is None:return None
    pairs,other=result
    return Rule(tuple(z[0] for z in pairs),tuple(z[1] for z in pairs),other)


class LocalZero:
    def __init__(self,similarity):
        self.sim=similarity

    @lru_cache(maxsize=4096)
    def center(self,poles,nuisance,bank,global_mean):
        if len(bank)!=4 or len(set(bank))!=4:raise ValueError('expected four independent local observations')
        a,b=poles;c,d=nuisance;s=self.sim
        def score(x):return (s(x,a)+s(x,b))-(s(x,c)+s(x,d))
        selected=sorted(bank,key=score,reverse=True)
        if not global_mean:
            if score(selected[1])-score(selected[2])<=EPS:return None
            selected=selected[:2]
        return sum(s(x,b)-s(x,a) for x in selected)/len(selected)

    def decode(self,rule,query,bank,mode='relative'):
        if rule is None:return None
        if mode not in ('relative','global','old'):raise ValueError('unknown calibration')
        aligned=assign(query,rule.poles,rule.nuisance,self.sim)
        if aligned is None:return None
        bias=0. if mode=='old' else self.center(rule.poles,rule.nuisance,tuple(sorted(bank)),mode=='global')
        if bias is None:return None
        x=aligned[0];a,b=rule.poles;delta=self.sim(x,b)-self.sim(x,a)-bias
        return None if abs(delta)<=EPS else rule.outcomes[int(delta>0)]

    @lru_cache(maxsize=4096)
    def align_bank(self,fields,bank):
        ordered=sorted(((sum(self.sim(a,b) for a,b in zip(fields,p,strict=True)),p) for p in permutations(bank)),reverse=True)
        return None if ordered[0][0]-ordered[1][0]<=EPS else ordered[0][1]

    def prototype(self,rule,query,bank):
        if rule is None:return None
        near=self.align_bank(rule.poles+rule.nuisance,tuple(sorted(bank)))
        if near is None:return None
        # Transfer the two *ordered* poles into the local domain by one-to-one assignment.
        return self.decode(Rule(near[:2],rule.outcomes,near[2:]),query,(),mode='old')


def choose_all(log,query,bank,placebo,sem,lex):
    # Separate scientific comparisons. No pooling, selection or voting across policies.
    hist=active(log,'p','move');rule=reconstruct(log,'p','move')
    return {'relative':sem.decode(rule,query,bank),'old':relation(hist,query,sem.sim),
            'lexical':relation(hist,query,lexical),'global':sem.decode(rule,query,bank,'global'),
            'lexical_relative':lex.decode(rule,query,bank),'prototype':sem.prototype(rule,query,bank),
            'unrelated':sem.decode(rule,query,placebo)}


def apply_edit(log,scope,key,original,query,bank,engine,*,one_factor):
    # No implication that a single-factor law is safe by default. An open class
    # can resolve exact history matches but cannot silently extrapolate to a paraphrase.
    out=dict(original);hist=active(log,scope,key)
    if not one_factor:
        admissible={choice for pair,choice in hist if tuple(sorted(query))==pair}
        answer=next(iter(admissible)) if len(admissible)==1 else None
    else:answer=engine.decode(reconstruct(log,scope,key),query,bank)
    if answer is not None:out[key]=answer
    return out
