"""Exact, scoped source cuts for positive acyclic facts with alternative supports.

Inputs are symbolic IDs supplied by the writer. This module never infers facts
from raw text. A caller must atomically publish the resulting snapshot and check
the underlying store revision if source content can change without ID changes.
"""
from dataclasses import dataclass
from graphlib import TopologicalSorter
from hashlib import sha256
from itertools import product
import json


class SearchLimit(RuntimeError):
    """The bounded exact search has exhausted its work allowance."""


@dataclass(frozen=True)
class Cut:
    base: str
    revision: str
    targets: tuple
    removed: tuple
    lost: tuple
    exact: bool
    choices: int
    work: int


def _facts(values):
    if isinstance(values,(str,bytes)):
        raise TypeError("Use an iterable of nonempty fact IDs")
    result=frozenset(values)
    if any(not isinstance(k,str) or not k for k in result):
        raise ValueError("Facts require nonempty string IDs")
    return result


def _prepare(mentions,rules,targets,protected,revision):
    if not isinstance(revision,str) or not revision:
        raise ValueError("Supply the source revision")
    if any(type(i) is not int or i<0 for i in mentions):
        raise ValueError("Source IDs must be nonnegative integer positions")
    live={i:_facts(fs) for i,fs in mentions.items()}
    goals=_facts(targets)
    if not goals:
        raise ValueError("A target is required")
    given={}
    for child,options in rules.items():
        _facts((child,))
        paths={tuple(sorted(_facts(p))) for p in options}
        if () in paths:
            raise ValueError("A rule must have at least one parent")
        given[child]=tuple(sorted(paths))
    adj={f:sorted({p for branch in rr for p in branch}) for f,rr in given.items()}
    topo=tuple(TopologicalSorter(adj).static_order())
    direct={}
    for position,labels in live.items():
        for f in labels:
            direct.setdefault(f,set()).add(position)
    protected=(frozenset(direct) if protected is None else _facts(protected))-goals
    # Only initially supported facts can incur a loss.
    def visible(removed):
        exists={f for f,locations in direct.items() if not locations.issubset(removed)}
        for child in topo:
            if any(all(p in exists for p in requirement) for requirement in given.get(child,())):
                exists.add(child)
        return exists
    protected=protected&visible(frozenset())
    key=[revision,sorted(goals),sorted(protected),sorted(given.items()),
         [(i,sorted(fs)) for i,fs in sorted(live.items())]]
    signature=sha256(json.dumps(key,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    return goals,given,direct,protected,topo,visible,signature


def minimum_cut(mentions,rules,targets,*,revision,protected=None,max_work=50000,
                conservative_fallback=False):
    """Calculate the loss-minimizing source deletions for a single snapshot.

    mentions maps integer source IDs to direct fact IDs. rules[f] is an iterable
    of alternative parent sets. All parents within one set must be supported.
    Omitted protected defaults to initially recorded facts other than targets.
    Search is exponential in the worst case. Input data remains unchanged.
    """
    goals,rules,direct,protected,topo,visible,signature=_prepare(mentions,rules,targets,protected,revision)
    if type(max_work) is not int or max_work<1:
        raise ValueError("max_work must be a positive integer")
    needed=set(goals)
    for f in reversed(topo):
        if f in needed:
            for branch in rules.get(f,()):
                needed.update(branch)
    work=0

    def minimal(candidates):
        nonlocal work
        kept=[]
        for candidate in candidates:
            work+=1
            if work>max_work:
                raise SearchLimit("Too many possible source cuts")
            if not any(other<=candidate for other in kept):
                kept=[other for other in kept if not candidate<other]
                kept.append(candidate)
        return kept

    def combine(left,right):
        return minimal(x|y for x,y in product(left,right))

    try:
        choices={f:[frozenset(direct.get(f,()))] for f in needed}
        for f in topo:
            if f not in needed:
                continue
            for branch in rules.get(f,()):
                options=minimal(c for parent in branch for c in choices[parent])
                choices[f]=combine(choices[f],options)
        accepted=[frozenset()]
        for f in sorted(goals):
            accepted=combine(accepted,choices[f])
        exact=True
    except SearchLimit:
        if not conservative_fallback:
            raise
        accepted=[frozenset(i for f in needed for i in direct.get(f,()))]
        exact=False

    def objective(c):
        return (len(protected-visible(c)),len(c),tuple(sorted(c)))
    remove=min(accepted,key=objective)
    after=visible(remove)
    if goals&after:
        raise AssertionError("Cut retains target support")
    return Cut(signature,revision,tuple(sorted(goals)),tuple(sorted(remove)),
               tuple(sorted(protected-after)),exact,len(accepted),work)


def apply_cut(plan,mentions,rules,*,revision,protected=None):
    """Validate the source revision, graph and predicted losses, then return a new map."""
    snapshot={i:_facts(labels) for i,labels in mentions.items()}
    goals,_,_,keep,_,visible,signature=_prepare(snapshot,rules,plan.targets,protected,revision)
    if signature!=plan.base or revision!=plan.revision:
        raise ValueError("Stale plan or modified support graph")
    removed=frozenset(plan.removed)
    if not removed<=snapshot.keys():
        raise ValueError("Unknown source ID")
    after=visible(removed)
    if goals&after or set(plan.lost)!=keep-after:
        raise ValueError("Proposed change fails support or preservation checks")
    return {i:labels for i,labels in snapshot.items() if i not in removed}
