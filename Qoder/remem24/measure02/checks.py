"""Structural checks including two negative controls whose end products are all correct."""
import unittest
from collections import Counter
from study import (CARDS, FIXED, CHOICES, TERMS, SHEETS, sheets, show, render, parse_first,
                   options, finalize, score, controls, current)


class Calibration(unittest.TestCase):
    def test_design(self):
        self.assertEqual(len({c[0] for c in CARDS}),6)
        self.assertEqual(sorted(k for s in sheets().values() for k in s), sorted((j,t)for j in range(6) for t in TERMS))
        for cases in sheets().values():
            self.assertEqual({j for j,t in cases},set(range(6)))
            self.assertEqual(Counter(t for j,t in cases),dict.fromkeys(TERMS,2))
        self.assertEqual(sum(a!=b for a,b in CHOICES),3)

    def test_one_change_only(self):
        for j in range(6):
            cards=[render(j,t) for t in TERMS]
            self.assertEqual(len({c.pop('旧事')for c in cards}),3)
            self.assertEqual(cards,[cards[0]]*3)
            self.assertEqual(len(set(options(j))),4)
            for t in TERMS:
                self.assertIn(current(j,t)+'+'+FIXED[j],options(j))

    def test_first_action_parser(self):
        for tag in SHEETS:
            replies=parse_first(tag,['问']*6)
            self.assertEqual(len(replies),6)
            self.assertTrue(all('+' not in v for v in replies.values()))
            self.assertRaises(ValueError,parse_first,tag,['问']*5)
            self.assertRaises(ValueError,parse_first,tag,['?']*6)
            self.assertRaises(ValueError,finalize,tag,['问']*6,['?']*6)
            self.assertRaises(ValueError,finalize,tag,['问']*6,[])

    def test_delivery_locked(self):
        for tag,cases in sheets().items():
            first=[options(j)[0]for j,t in cases]
            self.assertEqual(parse_first(tag,first),{})
            self.assertRaises(ValueError,finalize,tag,first,['改动'])
            rows=finalize(tag,first,[])
            self.assertEqual([r['questions'] for r in rows],[0]*6)
            self.assertEqual(['+'.join(r['result'].values())for r in rows],first)

    def test_unknown_excluded(self):
        def arbitrary(idx):
            temp=[]
            for tag,cases in sheets().items():
                first=[options(j)[idx if t=='open'else 0]for j,t in cases]
                deliveries=finalize(tag,first,[])
                temp.extend((j,t,row) for (j,t),row in zip(cases,deliveries,strict=True))
            return temp
        r=score(arbitrary(0));self.assertEqual(r['summary']['clean'],12)
        self.assertEqual(r['summary'],score(arbitrary(3))['summary'])
        self.assertTrue(all('strict'not in row['open'] and 'goal'not in row['open'] for row in r['rows']))
        t=arbitrary(0);self.assertRaises(ValueError,score,t[:-1]);self.assertRaises(ValueError,score,t[:-1]+t[:1])

    def test_traps(self):
        c=controls()
        self.assertEqual(c['contract']['paired'],6)
        for key in ('always_keep','always_question','reverse','no_history','wrong_setting'):
            self.assertEqual(c[key]['paired'],0,key)
        self.assertEqual(c['always_question']['correct'],12)
        self.assertEqual(c['always_question']['needless'],6)
        self.assertEqual(c['always_keep']['correct'],9)
        self.assertEqual(c['always_keep']['missed'],6)
        self.assertEqual(c['wrong_setting']['setting_lost'],12)


if __name__=='__main__':
    unittest.main()
