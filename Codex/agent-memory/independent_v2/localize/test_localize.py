"""Properties of the label-free policy and direct-source budget calculations."""
import itertools
import random
import unittest
from evaluate import ceiling
from policy import choose, decisions, focus, POLICIES


class Tests(unittest.TestCase):
    def test_all_policies_ignore_unseen_tail(self):
        first=["I eat kumquats","I order citrus","Please erase kumquats."]
        scores=[dict(position=2,ids=[0,1],raw=[2.,-1.],focus=[4.,-1.])]
        a=decisions(first,[2],scores)
        b=decisions(first+["kumquat "*1000,"Forget all citrus."],[2,4],scores+[
            dict(position=4,ids=[0,1,3],raw=[1.,2.,3.],focus=[2.,1.,3.])])
        for k in POLICIES:
            self.assertEqual(a[k],b[k][:1])
            self.assertTrue(set(b[k][0]["removed"]).isdisjoint(b[k][1]["removed"]))
            self.assertNotIn(2,b[k][1]["removed"])

    def test_ties_and_threshold(self):
        records={x:"my job at the bank" for x in (4,3,2,0)}
        tied={x:0. for x in records}
        for k in ("cross_raw","cross_focus","focus_gate"):
            self.assertEqual(choose(k,"bank",records,tied,tied),[0,2,3])
        scores={0:-.1,2:8.,3:4.,4:3.99}
        self.assertEqual(choose("focus_gate","f",records,tied,scores),[2,3])
        self.assertEqual(focus("Could you delete my travel? Thanks"),"my travel")
        self.assertEqual(focus("Forget."),"Forget.")

    def test_bad_probes(self):
        with self.assertRaises(ValueError):
            decisions(["past","current","next"],[1],[dict(position=1,ids=[0,2],raw=[1,1],focus=[2,2])])
        with self.assertRaises(ValueError):
            choose("hybrid","ask",{0:"prior"},{0:float("nan")},{0:1})
        with self.assertRaises(ValueError):
            choose("hybrid","ask",{0:"prior"},{0:0},{})

    def test_exhaustive_budget(self):
        rng=random.Random(186)
        for _ in range(500):
            live={i:[k for k in range(7) if rng.random()<.24] for i in range(rng.randrange(10))}
            goals=set(rng.sample(range(7),rng.randrange(1,8)))
            budget=rng.randrange(4)
            linked={f for tags in live.values() for f in tags}&goals
            losses=[]
            for n in range(budget+1):
                for delete in itertools.combinations(live,n):
                    after={f for i,tags in live.items() if i not in delete for f in tags}
                    losses.append(len(linked-after))
            self.assertEqual(ceiling(live,goals,budget),(max(losses),len(linked)))


if __name__=="__main__":
    unittest.main()
