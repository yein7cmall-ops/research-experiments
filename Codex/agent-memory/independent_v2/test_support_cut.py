"""Seeded differential and boundary tests. Run with python -m unittest test_support_cut."""
from dataclasses import replace
from graphlib import CycleError
from itertools import combinations
import random
import unittest

from support_cut import minimum_cut, apply_cut, SearchLimit


def forward(mentions, rules, removed):
    # Deliberately independent fixed-point implementation, without topological order.
    known={f for i,labels in mentions.items() if i not in removed for f in labels}
    while True:
        new={f for f,options in rules.items() if any(set(xs)<=known for xs in options)}
        if new<=known:
            return known
        known.update(new)


def oracle(mentions, rules, goals, protected):
    prior=forward(mentions,rules,())
    if protected is None:
        protected={f for fs in mentions.values() for f in fs}
    keep=prior&set(protected)-goals
    possible=[]
    for size in range(len(mentions)+1):
        for removed in combinations(sorted(mentions),size):
            known=forward(mentions,rules,removed)
            if known&goals:
                continue
            lost=tuple(sorted(keep-known))
            possible.append((len(lost),size,removed,lost))
    return min(possible)[-2:]


class SourceCutTest(unittest.TestCase):
    def test_support_semantics(self):
        mentions={0:("A","X"),1:("A",),2:("B",),3:("C",),4:("D",),5:("T",)}
        rules={"T":[("A","B"),("A","C"),("D",)]}
        plan=minimum_cut(mentions,rules,{"T"},revision="1")
        self.assertEqual(plan.removed,(0,1,4,5))
        self.assertEqual(plan.lost,("A","D","X"))
        # One more protected label in position 0 makes removing B and C preferable.
        plan=minimum_cut({**mentions,0:("A","X","Y")},rules,{"T"},revision="1")
        self.assertEqual(plan.removed,(2,3,4,5))

    def test_disjoint_or_absent(self):
        ms={2:("f",),4:("f",),11:("z",)}
        old=minimum_cut(ms,{},{"f"},revision="v")
        self.assertEqual(old.removed,(2,4))
        result=apply_cut(old,ms,{},revision="v")
        self.assertEqual(result,{11:frozenset({"z"})})
        self.assertEqual(minimum_cut(result,{},{"f"},revision="w").removed,())
        self.assertEqual(minimum_cut({},{"z":[("x","y")]},{"z"},revision="w").removed,())

    def test_custom_kept_and_ties(self):
        ms={0:["A"],1:["B"],2:["D"]}
        rules={"C":[("A","B")],"E":[("D","A")]}
        self.assertEqual(minimum_cut(ms,rules,{"C"},revision="s").removed,(0,))
        p=minimum_cut(ms,rules,{"C"},revision="s",protected={"E"})
        self.assertEqual((p.removed,p.lost),((1,),()))
        self.assertEqual(set(apply_cut(p,ms,rules,revision="s",protected={"E"})),{0,2})
        with self.assertRaises(ValueError):
            apply_cut(p,ms,rules,revision="s",protected={"A"})

    def test_stale_revision_and_mutations(self):
        ms={0:{"A"},1:{"B"}}
        rules={"C":[("A","B")]}
        plan=minimum_cut(ms,rules,{"C"},revision="v")
        for data,graph,version in [(ms,rules,"v2"),({**ms,2:["X"]},rules,"v"),(ms,{},"v")]:
            with self.assertRaises(ValueError):
                apply_cut(plan,data,graph,revision=version)
        for damage in (dict(removed=()),dict(removed=(10,)),dict(lost=())):
            with self.assertRaises(ValueError):
                apply_cut(replace(plan,**damage),ms,rules,revision="v")
        out=apply_cut(plan,ms,rules,revision="v")
        ms[1].clear()
        self.assertEqual(out,{1:frozenset({"B"})})

    def test_rejection(self):
        with self.assertRaises(CycleError):
            minimum_cut({},{"A":[("B",)],"B":[("A",)]},{"A"},revision="1")
        for ms,rules,goals,rev in [
            ({0:"bad"},{},{"x"},"1"),({-1:["f"]},{},{"x"},"1"),
            ({True:["f"]},{},{"x"},"1"),({0:[""]},{},{"x"},"1"),
            ({0:["f"]},{},{"x"},""),({0:["f"]},{},set(),"1"),
            ({},{"x":[()]},{"x"},"1"),({},{"x":["bad"]},{"x"},"1")]:
            with self.assertRaises((TypeError,ValueError)):
                minimum_cut(ms,rules,goals,revision=rev)

    def test_budget_and_fallback(self):
        ms={0:("A",),1:("B",),2:("C",),3:("keep",)}
        rules={"T":[("A","B"),("A","C")]}
        with self.assertRaises(SearchLimit):
            minimum_cut(ms,rules,{"T"},revision="r",max_work=1)
        safe=minimum_cut(ms,rules,{"T"},revision="r",max_work=1,conservative_fallback=True)
        self.assertFalse(safe.exact)
        self.assertEqual(safe.removed,(0,1,2))
        self.assertEqual(set(apply_cut(safe,ms,rules,revision="r")),{3})

    def test_randomized_exhaustive(self):
        rng=random.Random(109)
        for trial in range(1000):
            facts=list("abcdefgh")[:rng.randint(1,8)]
            ms={i:set(rng.sample(facts,rng.randint(0,min(3,len(facts)))))
                for i in range(rng.randint(0,7))}
            rules={child:[tuple(rng.sample(facts[:idx],rng.randint(1,min(3,idx))))
                         for _ in range(rng.randint(0,3))]
                   for idx,child in enumerate(facts) if idx}
            goals=set(rng.sample(facts,rng.randint(1,min(3,len(facts)))))
            keep=None if trial%2 else set(rng.sample(facts,rng.randint(0,len(facts))))
            pred=minimum_cut(ms,rules,goals,revision="r",protected=keep)
            self.assertTrue(pred.exact)
            self.assertEqual((pred.removed,pred.lost),oracle(ms,rules,goals,keep),trial)
            new=apply_cut(pred,ms,rules,revision="r",protected=keep)
            self.assertFalse(goals&forward(new,rules,()))


if __name__=="__main__":
    unittest.main()
