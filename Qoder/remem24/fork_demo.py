"""Mechanism checks, not benchmark predictions. CPU-only, no network, no user records.
Run: py -3.12 -B fork_demo.py. Optional --save PATH refuses different old content.
"""
from __future__ import annotations
import argparse, json, hashlib
from fractions import Fraction as F
from itertools import combinations
from math import comb
from pathlib import Path
from forks import Scenario, Signal, solve, first_fork, minimum_separators, execute, Unidentified
from justification import Graph, Justification, fact
from stategraph import apply


def demand(ok, message):
    if not ok:raise AssertionError(message)


def effective(blocks, releases):
    # Probe an existing transition function, not a model's answer or a test key.
    def event(name,op,**extra):return dict(id=name,scope='work',key='next',op=op,**extra)
    log=[event('policy','set',value='permitted')]
    log.extend(event('b'+str(i),'block') for i in sorted(blocks))
    # An external all-clear of cause i is a no-op when i was never present.
    log.extend(event('l'+str(i),'lift',ref='b'+str(i)) for i in releases if i in blocks)
    return apply(log,'work','next')['active']


def distinguish(n=5):
    if not 1<=n<=8:raise ValueError('small exact model only')
    subsets=[S for k in range(n+1) for S in combinations(range(n),k)]
    histories=[frozenset(s) for s in subsets]
    signatures=[[] for _ in histories];profile=[];witness=None
    for depth in range(n+1):
        for released in (s for s in subsets if len(s)==depth):
            for b,row in zip(histories,signatures,strict=True):
                v=effective(b,released)
                demand(v==b.issubset(released),'declarative and replay semantics disagree')
                row.append(v)
        groups={}
        for b,row in zip(histories,signatures,strict=True):groups.setdefault(tuple(row),[]).append(b)
        k=len(groups);expected=sum(comb(n,j) for j in range(depth+1))+(depth<n)
        demand(k==expected,'operational partition != closed form')
        collisions=sum(comb(len(group),2) for group in groups.values())
        profile.append(dict(horizon=depth,states=k,indistinguishable_pairs=collisions))
    full=histories[-1];almost=frozenset(range(n-1))
    for s in subsets:
        if effective(full,s)!=effective(almost,s):
            witness=dict(before=[sorted(almost),sorted(full)],release=list(s),after=[effective(almost,s),effective(full,s)])
            break
    reset=len({(effective(b,()),effective(b,tuple(range(n)))) for b in histories})
    one_at_a_time=[i for i in range(n) if effective(full,())!=effective(full,(i,))]
    demand(reset==2 and witness is not None and len(witness['release'])==n-1,'witness failure')
    return dict(n=n,independent=profile,global_reset_only=reset,sensitive_to_individual_release_at_full=one_at_a_time,
                full_release_changes_action=effective(full,())!=effective(full,tuple(range(n))),shortest_witness=witness)


def feasible(delegated,profile):
    # This is a finite *illustration* of a written task contract, not a record of
    # the user's future intentions. No permitted action performs a real operation.
    g=Graph();g.add_fact(fact('permission','case','source',kind='observation'))
    for reason in ['window_closed','permission_revoked','no_capacity','human_gate']:
        g.add_fact(fact(reason,'case','checks',kind='blocker'))
        if reason!=profile:g.retract(reason)
    if not delegated:g.retract('permission')
    g.add_fact(fact('eligible','case','next','check_before_use','derived'))
    g.add(Justification('eligibility_rule','eligible',source='permission',
                         blockers=('window_closed','permission_revoked','no_capacity')))
    g.add_fact(fact('allowed','case','followup','ready_for_review','derived'))
    g.add(Justification('review_rule','allowed',requires=('eligible',),blockers=('human_gate',)))
    if not g.query('case','next').active:return 'continue_local'
    return 'review_free_session' if g.query('case','followup').active else 'defer_to_human'


def acquisition(access='reopen',*,worst=False,weight=1):
    # Equal-mass branches are a thought experiment, not a forecast of availability.
    regimes=['window_closed','permission_revoked','no_capacity','human_gate','ready']
    worlds=[];old=[];unrelated=[]
    for profile in regimes:
        for grant in [False, True]:
            for nuisance in ['recent','older']:
                window='closed' if profile=='window_closed' else 'possible'
                acts=('local_preparation','keep_working_locally',feasible(grant,profile))
                worlds.append(Scenario(('day',window,profile),tuple(frozenset([a]) for a in acts),
                                        weight if profile in ('ready','human_gate') else 1))
                old.append('delegated' if grant else 'advice_only');unrelated.append(nuisance)
    availability={'reopen':(1,1,1),'expiring':(1,None,None),'forbidden':(None,None,None),
                  'late_costly':(1,4,4)}[access]
    signals=[Signal('age', (1,1,1),tuple(unrelated)), Signal('original_scope',availability,tuple(old))]
    prefix,cores=first_fork(worlds,tuple(range(len(worlds))))
    separators=minimum_separators(cores,{z.name:z.outcomes for z in signals})
    try:root=solve(worlds,signals,worst_case=worst)
    except Unidentified:
        return {'access':access,'outcome':'unidentified: cannot meet all requirements; do not act on a guess'}
    paths={};costs=[];tests={s.name:s for s in signals}
    for i,s in enumerate(worlds):
        visible=[]
        def observe(t):
            demand(t==len(visible),'future read')
            visible.append(s.public[t]);return s.public[t]
        def read(name,t):
            demand(t==len(visible)-1 and tests[name].prices[t] is not None,'invalid access')
            return tests[name].outcomes[i]
        actions,reads,cost=execute(root,observe,read)
        demand(all(a in allowed for a,allowed in zip(actions,s.allowed,strict=True)),'unsupported action')
        demand(all(k!='age' for _,k in reads),'irrelevant observation')
        paths[s.public[-1]+':'+old[i]]=dict(action=actions[-1],reads=reads)
        costs.append(cost)
    average=F(sum(w.mass*c for w,c in zip(worlds,costs,strict=True)),sum(w.mass for w in worlds))
    demand(root.cost==(max(costs) if worst else average),'cost inconsistent')
    return dict(access=access,first_public_divergence=prefix,minimum_separators=separators,
                worst_case=worst,planned_cost=str(root.cost),actual_mean_cost=str(average),
                first_source_use={k:v['reads'] for k,v in paths.items() if k.endswith(':delegated')},paths=paths)


def schedule():
    # Three competing descriptions. Every pair admits a common appointment.
    # No single appointment works for all three. Knowledge can remain partial.
    options=[('morning','afternoon'),('afternoon','evening'),('morning','evening')]
    worlds=[Scenario(('prepare','agree'),(frozenset(['prepare_outline']),frozenset(z))) for z in options]
    _,cores=first_fork(worlds,range(3)); demand(cores==((0,1,2),),'missed ternary conflict')
    signal=Signal('can_afternoon',(1,1),('yes','yes','no'))
    plan=solve(worlds,[signal]);traces=[]
    for i,w in enumerate(worlds):
        a,r,c=execute(plan,lambda k:w.public[k],lambda name,k:signal.outcomes[i]);traces.append(a[-1])
        demand(a[-1] in w.allowed[-1] and r==((1,'can_afternoon'),),'not an admissible common action')
    return dict(minimal_conflicts=cores,choices=traces,full_identification_needed=False)


def main():
    p=argparse.ArgumentParser();p.add_argument('--save',type=Path);a=p.parse_args()
    report=dict(scope='Exact offline mechanism checks only. Hand-specified admissibility; no natural-language extraction or benchmark score.',
        code={f:hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in ('justification.py','forks.py','fork_demo.py','stategraph.py')},
        separation=distinguish(),observations=[acquisition(k) for k in ['reopen','expiring','late_costly','forbidden']],
        worst_case=acquisition('reopen',worst=True),higher_order=schedule())
    data=(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    if a.save:
        if a.save.exists():demand(a.save.read_bytes()==data,'different immutable run')
        else:
            with a.save.open('xb') as f:f.write(data)
    print('separation',report['separation'])
    for row in report['observations']:print(row['access'],row.get('planned_cost'),row.get('first_source_use',row.get('outcome')))
    print('overlap',report['higher_order'])
if __name__=='__main__':main()
