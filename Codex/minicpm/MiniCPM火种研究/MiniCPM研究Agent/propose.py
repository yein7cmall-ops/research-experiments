"""A finite proposal operator. No file, shell, network, model tool or evaluator access."""
from itertools import permutations
from collections import Counter
A=('direct','rename','destination','demos','final')
RULES=('rescue','multi','agree','arbitrate','recheck')
def neighbors(first):
    yield first
    for second in A:
        if first==second:continue
        for rule in RULES:
            if rule=='arbitrate':
                for t in A:
                    if t not in (first,second):yield '.'.join((first,second,rule,t))
            else:yield '.'.join((first,second,rule))
def propose(capsule,rng):
    """Choose one untried neighbor with at most one parent and a cross-lineage inspiration."""
    base=capsule['root'];used=set(capsule['used']);parent=capsule.get('parent')
    available=[k for k in neighbors(base) if k not in used]
    if not parent:return base
    risk=capsule['risk'];hint=capsule['inspiration']
    def focus(k):
        a=k.split('.');p=parent.split('.')
        target=('rescue','recheck') if risk=='coverage' else ('multi','agree','arbitrate')
        return (1.5*(a[2] in target)+.5*(len(p)>1 and p[1]==a[1])+.7*(a[1]==hint)+rng.uniform(0,1.9))
    return max(available,key=focus)
def route(name,ask):
    if name=='vote5':
        here=[ask(k) for k in A]
        t,n=Counter((x[0],tuple(x[1])) for x in here).most_common(1)[0]
        return [t[0],list(t[1])] if n>=3 else ['HOLD',[]]
    pieces=name.split('.');p=pieces[0]
    if name not in set(neighbors(p)) or p not in A:raise ValueError('invalid candidate')
    a=ask(p)
    if len(pieces)==1:return a
    _,b,mode,*tail=pieces
    if mode=='rescue' and a[0]!='HOLD':return a
    if mode=='multi' and not (a[0]=='WRITE' and len(a[1])>1):return a
    if mode=='recheck' and a[0]!='HOLD' and a[0]!='WRITE':return a
    extra=ask(b)
    if mode=='rescue':return extra
    if mode=='recheck':return extra if extra[0]!='HOLD' else a
    if a==extra:return a
    if mode=='arbitrate':
        t=ask(tail[0])
        if t==a or t==extra:return t
    return ['HOLD',[]]
