"""Acyclic justification graph. Explicit observations are not inferred actions.

A fact with rules stays derived when its LAST rule is disabled. Only a rule
whose source and requirements are live and whose blockers are absent provides
a proof. Query recursion is demand driven. Cycles fail at insertion, rather
than being interpreted as negative evidence. This is not a general ATMS.
"""
from __future__ import annotations
from dataclasses import dataclass
from functools import lru_cache
from graphlib import CycleError, TopologicalSorter
from itertools import product


@dataclass(frozen=True)
class Fact:
    id: str
    scope: str
    key: str
    value: str | None = None
    kind: str = 'preference'


@dataclass(frozen=True)
class Justification:
    id: str
    conclusion: str
    supports: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()
    source: str | None = None  # source FACT id, not a raw text address

    def positive(self):
        return tuple(dict.fromkeys((*self.supports, *self.requires,
                                    *((self.source,) if self.source else ()))))


@dataclass(frozen=True)
class Decision:
    active: bool
    value: str | None
    facts: tuple[str, ...]
    proof: tuple[str, ...]         # compatible flat view, not a conjunction
    blockers: tuple[str, ...]
    alternatives: tuple[str, ...]
    paths: tuple[tuple[str, ...], ...] = ()  # OR between paths, AND within one
    missing: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Support:
    paths: tuple[tuple[str, ...], ...] = ()
    blockers: frozenset[str] = frozenset()
    missing: frozenset[str] = frozenset()


def _merge(parts):
    parts=tuple(parts)
    return _Support(blockers=frozenset().union(*(p.blockers for p in parts)),
                    missing=frozenset().union(*(p.missing for p in parts)))


class Graph:
    def __init__(self):
        self.facts: dict[str, Fact] = {}
        self.justifications: dict[str, Justification] = {}
        self._rules: dict[str, list[str]] = {}
        self.disabled: set[str] = set()
        self._rollback: dict[str, str] = {}

    def _fresh(self, name):
        if (not isinstance(name,str) or not name.strip() or name in self.facts
                or name in self.justifications or name in self._rollback):
            raise ValueError('duplicate or empty identifier')

    def add_fact(self, fact: Fact) -> None:
        self._fresh(fact.id)
        if not all(isinstance(x,str) and x.strip() for x in (fact.scope,fact.key,fact.kind)):
            raise ValueError('empty fact description')
        if fact.value is not None and not isinstance(fact.value,str):
            raise ValueError('nontext fact value')
        self.facts[fact.id]=fact
        self._rules[fact.id]=[]

    def add(self, rule: Justification) -> None:
        self._fresh(rule.id)
        if rule.conclusion not in self.facts:raise ValueError('unknown conclusion')
        refs=(*rule.supports,*rule.blockers,*rule.requires)
        if len(set(refs))!=len(refs):raise ValueError('duplicate reference')
        if any(x not in self.facts and x not in self.justifications for x in refs):
            raise ValueError('unknown reference')
        if rule.source is not None and (rule.source not in self.facts or rule.source in rule.blockers):
            raise ValueError('invalid source fact')
        edges={k:list(v) for k,v in self._rules.items()}
        edges[rule.conclusion].append(rule.id)
        for r in (*self.justifications.values(),rule):edges[r.id]=(*r.positive(),*r.blockers)
        try:TopologicalSorter(edges).prepare()
        except CycleError as exc:raise ValueError('cyclic justification') from exc
        self.justifications[rule.id]=rule
        self._rules[rule.conclusion].append(rule.id)

    def retract(self, identifier: str) -> None:
        if identifier not in self.facts and identifier not in self.justifications:
            raise ValueError('unknown retract target')
        self.disabled.add(identifier)

    def rollback(self, identifier: str, rollback_id: str) -> None:
        if identifier not in self.disabled:raise ValueError('rollback needs disabled item')
        self._fresh(rollback_id)
        self._rollback[rollback_id]=identifier
        self.disabled.remove(identifier)

    def _reader(self):
        # Memoization is local to a single read: a later retraction may change any ancestor.
        @lru_cache(None)
        def visit(k):
            if k in self.disabled:return _Support(missing=frozenset([k]))
            if k in self.facts:
                incoming=self._rules[k]
                if not incoming:
                    if self.facts[k].kind=='derived':return _Support(missing=frozenset([k]))
                    return _Support(((k,),))
                parts=[visit(r) for r in incoming]
                active=[(k,)+path for part in parts for path in part.paths]
                if not active:return _merge(parts)
                # Preserve alternative proof identities, even with the same final value.
                return _Support(tuple(dict.fromkeys(active)))
            r=self.justifications[k]
            support=[visit(x) for x in r.positive()]
            blocked=frozenset(x for x in r.blockers if visit(x).paths)
            if blocked or any(not p.paths for p in support):
                missing=_merge(support)
                return _Support((),blocked | missing.blockers,missing.missing)
            paths=[]
            for branches in product(*(part.paths for part in support)):
                trail=(k,)+tuple(x for path in branches for x in path)
                paths.append(tuple(dict.fromkeys(trail)))
            return _Support(tuple(dict.fromkeys(paths)))
        return visit

    def query(self, scope: str, key: str) -> Decision:
        visit=self._reader()
        targets=sorted(f.id for f in self.facts.values() if (f.scope,f.key)==(scope,key)
                       and f.value is not None and f.kind in ('preference','derived','action'))
        live=tuple(k for k in targets if visit(k).paths)
        values=tuple(dict.fromkeys(self.facts[k].value for k in live))
        paths=tuple(p for k in live for p in visit(k).paths)
        unique=len(values)==1
        problems=_merge(visit(k) for k in targets if k not in live)
        return Decision(unique,values[0] if unique else None,live,
                        tuple(dict.fromkeys(x for path in paths for x in path)) if unique else (),
                        tuple(sorted(problems.blockers)),values,paths,tuple(sorted(problems.missing)))


def fact(id,scope,key,value=None,kind='preference'):
    return Fact(id,scope,key,value,kind)
