"""Decision boundaries with expiring observations. Standard library, offline only.

Finite, deterministic, action-independent scenarios with exogenous observations.
Plan backward over *possibilities*. Execute forward with public observations and
only the private signals actually requested. Mass affects cost, never permission.
No model calls, labels, voting, persistent writes or tool execution.
"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from functools import lru_cache
from itertools import combinations
from typing import Callable


@dataclass(frozen=True)
class Scenario:
    public: tuple[str, ...]   # observed at the beginning of each step
    allowed: tuple[frozenset[str], ...]  # task contract, not model opinions
    mass: int = 1


@dataclass(frozen=True)
class Signal:
    name: str
    prices: tuple[int | None, ...]  # None means unavailable; not merely expensive
    outcomes: tuple[str, ...]        # indexed by scenario, not by step
    # All guards must be true in every remaining scenario before reading.
    guards: tuple[bool, ...] = ()


@dataclass(frozen=True)
class Node:
    cost: F
    step: int
    kind: str                 # observe (public), read, act, end
    name: str = ''
    edges: tuple[tuple[str, 'Node'], ...] = ()
    common: tuple[str, ...] = ()
    price: int = 0

    def follow(self, observation: str) -> 'Node':
        for value, child in self.edges:
            if observation == value:
                return child
        raise ValueError('unmodelled observation: stop and reopen the contract')


class Unidentified(ValueError):
    pass


def common_actions(scenarios, support, step):
    return frozenset.intersection(*(scenarios[i].allowed[step] for i in support))


def conflict_cores(scenarios, support, step):
    """Inclusion-minimal incompatible histories, possibly more than two.
    A minimal unsatisfied core needs at most one rejecting history per action.
    Exhaustive audit only, not used in the planner inner loop.
    """
    actions = set().union(*(scenarios[k].allowed[step] for k in support))
    cores = []
    for width in range(1, min(len(actions)+1, len(support))+1):
        for group in combinations(support, width):
            if any(set(core) <= set(group) for core in cores):
                continue
            if not common_actions(scenarios, group, step):
                cores.append(group)
    return tuple(cores)


def first_fork(scenarios, support):
    """Earliest incompatibility after identical public prefixes, before paid reads."""
    for step in range(len(scenarios[0].public)):
        buckets = defaultdict(list)
        for i in support:
            buckets[scenarios[i].public[:step+1]].append(i)
        for history, bucket in sorted(buckets.items()):
            if not common_actions(scenarios, bucket, step):
                return history, conflict_cores(scenarios, bucket, step)
    return None


def minimum_separators(cores, columns):
    """Minimal measured feature sets splitting ALL incompatible subsets.
    No result means the supplied features are insufficient, not missing labels.
    This is static identifiability, not proof that the features are accessible.
    """
    constraints = [{name for name, values in columns.items()
                    if len({values[i] for i in group}) > 1} for group in cores]
    frontier = {frozenset()}
    for row in constraints:
        expanded = {candidate | {name} for candidate in frontier for name in row}
        frontier = {s for s in expanded if not any(p < s for p in expanded)}
    return tuple(sorted((tuple(sorted(f)) for f in frontier), key=lambda f:(len(f), f)))


def solve(scenarios, signals, *, worst_case=False):
    """Exact least acquisition cost subject to a safe action on every path.
    Advance is free and wins ties. Learned observations persist for this episode
    only; time-sensitive values must be different signals with separate guards.
    A prohibited or absent signal cannot be queried, including as a fallback.
    """
    worlds, tests = tuple(scenarios), tuple(signals)
    if not worlds or not worlds[0].public:
        raise ValueError('empty worlds or horizon')
    horizon=len(worlds[0].public)
    if any(not isinstance(s.mass,int) or s.mass<=0 or len(s.public)!=horizon or
           len(s.allowed)!=horizon or not all(isinstance(a,frozenset) and a for a in s.allowed)
           for s in worlds):
        raise ValueError('inconsistent horizon, empty action set or nonpositive mass')
    if len({a.name for a in tests})!=len(tests):
        raise ValueError('duplicate information source')
    for a in tests:
        if (len(a.prices)!=horizon or len(a.outcomes)!=len(worlds) or
                (a.guards and len(a.guards)!=len(worlds)) or
                any(p is not None and (not isinstance(p,int) or p<0) for p in a.prices)):
            raise ValueError('bad signal')

    def partition(B, get):
        parts=defaultdict(list)
        for i in B:parts[get(i)].append(i)
        return tuple((val,tuple(ids)) for val,ids in sorted(parts.items()))

    @lru_cache(None)
    def weight(B):return sum(worlds[i].mass for i in B)

    def branch(step,B,kind,name,price,buckets):
        cost=F(0);edges=[]
        for value,ids in buckets:
            plan=decide(step,ids)
            if plan is None:return None
            cost=max(cost,plan.cost) if worst_case else cost+F(weight(ids),weight(B))*plan.cost
            edges.append((value,plan))
        return Node(price+cost,step,kind,name,tuple(edges),price=price)

    @lru_cache(None)
    def arrive(step,B):
        if step==horizon:return Node(F(0),step,'end')
        parts=partition(B,lambda i:worlds[i].public[step])
        return branch(step,B,'observe','',0,parts)

    @lru_cache(None)
    def decide(step,B):
        best=None
        available=tuple(sorted(common_actions(worlds,B,step)))
        if available:
            # Same continuation for all common actions by the exogenous assumption.
            child=arrive(step+1,B)
            if child is not None:
                best=Node(child.cost,step,'act',available[0],(('',child),),available)
                if not child.cost:return best
        for a in tests:
            price=a.prices[step]
            if price is None or (best is not None and price>=best.cost):continue
            if a.guards and not all(a.guards[i] for i in B):continue
            parts=partition(B,lambda i:a.outcomes[i])
            if len(parts)<2:continue  # observable has no discriminating information
            proposal=branch(step,B,'read',a.name,price,parts)
            if proposal is not None and (best is None or proposal.cost<best.cost):
                best=proposal
        return best

    plan=arrive(0,tuple(range(len(worlds))))
    if plan is None:
        raise Unidentified('no safe contingent plan with these observations and access windows')
    return plan


def execute(plan: Node, observe: Callable[[int],str], read: Callable[[str,int],str]):
    """Return a trace only. No world id or future evidence is passed to this executor."""
    actions=[];reads=[];cost=0;step=0
    while plan.kind!='end':
        if plan.step!=step:raise ValueError('out-of-order plan')
        if plan.kind=='observe':plan=plan.follow(observe(step))
        elif plan.kind=='read':
            name=plan.name;price=plan.price;value=read(name,step)
            plan=plan.follow(value);reads.append((step,name));cost+=price
        elif plan.kind=='act':
            actions.append(plan.name);step+=1;plan=plan.follow('')
        else:raise ValueError('unknown node')
    return tuple(actions),tuple(reads),cost
