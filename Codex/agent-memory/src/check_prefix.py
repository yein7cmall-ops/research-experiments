"""CPU-only regression checks for decoder reuse and the saved-event auditor."""
import unittest
import random
from prefix_reuse import common, keep_count
from score_prefix import interval


class PrefixChecks(unittest.TestCase):
    def test_boundaries(self):
        with self.assertRaises(ValueError):
            keep_count([1], [], "prefix")
        with self.assertRaises(ValueError):
            keep_count([0], [2], "other")
        self.assertEqual(keep_count([], [3], "prefix"), 0)
        self.assertEqual(keep_count([1,2,3], [1,2], "prefix"), 1)
        self.assertEqual(keep_count([1,2], [1,2,3], "prefix"), 2)
        self.assertEqual(keep_count([1,2], [1,2], "prefix"), 1)
        self.assertEqual(keep_count([1,4,3], [1,2,3], "prefix"), 1)
        self.assertEqual(keep_count([0,1,2,3], [1,2,3], "prefix"), 0)

    def test_common_prefix_property(self):
        rng=random.Random(7213)
        for _ in range(2000):
            prefix=[rng.randrange(12) for _ in range(rng.randrange(130))]
            old=prefix+[rng.randrange(12) for _ in range(rng.randrange(15))]
            new=prefix+[rng.randrange(12) for _ in range(1+rng.randrange(15))]
            expected=next((i for i in range(1,1+min(len(old),len(new))) if old[:i]!=new[:i]),
                          1+min(len(old),len(new)))-1
            fine=keep_count(old,new,"prefix")
            block=keep_count(old,new,"block_16")
            self.assertEqual(common(old,new),expected)
            self.assertEqual(fine,min(expected,len(new)-1))
            self.assertTrue(0 <= block <= fine < len(new))
            self.assertTrue(fine-block<16 and block%16==0)
            self.assertEqual(old[:fine],new[:fine])
            self.assertEqual(keep_count(old,new,"full"),0)

    def test_block_alignment(self):
        for n in [0,1,15,16,17,31,32,33,47,48,63,64,128,256]:
            a=[1]*n+[2,5]
            b=[1]*n+[3,5]
            self.assertEqual(keep_count(a,b,"block_16"),n//16*16)
            self.assertEqual(keep_count(a,b,"prefix"),n)

    def test_paired_interval_clusters(self):
        rows=[dict(qid="a",full=dict(tokens=100),prefix=dict(tokens=i)) for i in (0,100)]
        self.assertEqual(interval(rows,"full","prefix","tokens"),[.5,.5])
        rows.append(dict(qid="b",full=dict(tokens=100),prefix=dict(tokens=25)))
        self.assertEqual(interval(rows,"full","prefix","tokens"),[.5,.75])
        for r in rows:
            r["full"]["tokens"]=0
        self.assertIsNone(interval(rows,"full","prefix","tokens"))


if __name__=="__main__":
    unittest.main()
