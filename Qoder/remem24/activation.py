"""Exact minimum contextual activation cost on directed cancellation trees.

Input: projected single-slot, single-set event log. Each record is a Boolean
variable saying that it has not been cancelled by an outside intervention.
A block attacks the single preference; lifts, withdrawals and rollbacks each
attack exactly one earlier record. No joint prerequisites, additional sets,
shared attacks or edits to a target's contents are modelled here.

Price=None forbids changing a record as context. The test on i itself is a
mathematical toggle (sensitivity), NOT an instruction to revoke i or execute
an action. Only nonnegative independent integer costs are supported.
"""
from __future__ import annotations
from dataclasses import dataclass
from math import inf
from typing import Mapping, Sequence


@dataclass(frozen=True)
class Profile:
    names: tuple[str,...]
    children: tuple[tuple[int,...],...]
    parent: tuple[int,...]
    live: tuple[bool,...]
    off: tuple[float|int,...]
    on: tuple[float|int,...]
    outside: tuple[float|int,...]
    depth: tuple[float|int,...]
    # How to force a subtree off: itself, or a child to force on. -1: impossible.
    off_choice: tuple[int,...]

    def witness(self, i: int):
        """Reconstruct one minimum-cost context. O(n) for one, not all witnesses."""
        if i<0 or i>=len(self.names):raise IndexError(i)
        if self.depth[i]==inf:return None
        todo=[];prev=-1;k=i
        while k!=-1:
            todo.extend((j,False) for j in self.children[k] if j!=prev)
            prev,k=k,self.parent[k]
        context=[]
        while todo:
            node,make_live=todo.pop()
            if make_live:
                todo.extend((j,False) for j in self.children[node])
            else:
                choice=self.off_choice[node]
                if choice<0:raise RuntimeError('unreachable back pointer')
                if choice==node:context.append(node)
                else:todo.append((choice,True))
        return tuple(sorted(context))


def distances(events: Sequence[dict], costs: Mapping[str,int|None] | None=None) -> Profile:
    """All activation distances in two linear passes, excluding witness output.

    For event i minimize cost(U) over legal U excluding i such that applying U
    and applying U plus a hypothetical cancellation of i yield different root
    activity. A missing price defaults to 1. Inaccessible contexts yield inf.
    """
    roots=[i for i,e in enumerate(events) if e.get('op')=='set']
    if len(roots)!=1:raise ValueError('expected one set')
    root=roots[0]
    costs={} if costs is None else costs
    n=len(events);at={};parent=[-1]*n;children=[[] for _ in events];prices=[]
    slot=(events[0].get('scope'),events[0].get('key'))
    if not all(isinstance(k,str) and k.strip() for k in slot):raise ValueError('slot')
    for i,e in enumerate(events):
        ident=e.get('id');op=e.get('op');ref=e.get('ref')
        if not isinstance(ident,str) or not ident.strip() or ident in at:raise ValueError('event identifier')
        if (e.get('scope'),e.get('key'))!=slot:raise ValueError('mixed slots')
        allowed={'id','op','scope','key'}|({'value'} if i==root else {'ref'})
        if set(e)-allowed:raise ValueError('unsupported dependency or field')
        if 'value' in e and not isinstance(e['value'],str):raise ValueError('invalid value')
        if i!=root:
            if op not in ('block','retract','rollback','lift'):raise ValueError('not a single-set cancellation tree')
            # A slot-wide pause can precede the first preference. An early
            # unqualified retract is inert, not a withdrawal of a future set.
            if op=='block' and 'ref' not in e:target=root
            elif op=='retract' and 'ref' not in e and i>root:target=root
            elif isinstance(ref,str) and ref in at:target=at[ref]
            else:raise ValueError('reference must target an earlier node')
            if op=='lift' and events[target]['op']!='block':raise ValueError('lift requires a block')
            if op in ('block','retract') and target!=root:raise ValueError('expected a setting')
            parent[i]=target;children[target].append(i)
        at[ident]=i
        cost=costs.get(ident,1)
        if cost is not None and (type(cost) is not int or cost<0):raise ValueError('invalid intervention cost')
        prices.append(inf if cost is None else cost)
    if set(costs)-set(at):raise ValueError('unknown priced event')
    live=[False]*n;on=[0]*n;off=[inf]*n;pick=[-1]*n
    # Inside: the only way for i to be active is for all children to be off.
    # To make i inactive, cancel it directly OR make any one child active.
    order=[root]+[k for k in range(n) if k!=root]
    for i in reversed(order):
        live[i]=not any(live[j] for j in children[i])
        on[i]=sum(off[j] for j in children[i]);off[i]=prices[i]
        if off[i]<inf:pick[i]=i
        for j in children[i]:
            if on[j]<off[i]:off[i],pick[i]=on[j],j
    # Outside: to transmit a flip to the root, silence every off-path sibling.
    # Prefix/suffix sums avoid both quadratic work at a hub and inf-inf.
    outside=[0]*n
    for i in order:
        kids=children[i]
        accum=outside[i]
        for j in kids:
            outside[j]=accum;accum+=off[j]
        suffix=0
        for j in reversed(kids):
            outside[j]+=suffix;suffix+=off[j]
    depth=tuple(a+b for a,b in zip(on,outside,strict=True))
    return Profile(tuple(at),tuple(map(tuple,children)),tuple(parent),tuple(live),tuple(off),
                   tuple(on),tuple(outside),depth,tuple(pick))
