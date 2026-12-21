from itertools import product
import unittest
from r15_run import sources,checks,past,LocalZero,apply_edit,choose_all,ARMS
from referential import reconstruct
from r15_check import organize,summary


class R15(unittest.TestCase):
    def test_all_episodes_exact_language(self):
        # The invariant checks use artificial symbol equality, not the held-out semantic scores.
        engine=LocalZero(lambda a,b:float(a==b));reference=('a','b','c','d')
        grid=(('a','b'),('c','d'))
        for axis,p,c,x,y in product(range(2),repeat=5):
            log=past(grid,axis,p,c);q=(grid[0][x],grid[1][y]);answer=('keep','adjust')[((x,y)[axis]+p)%2]
            rule=reconstruct(log,'p','move')
            for mode in ['relative','global','old']:
                self.assertEqual(answer,engine.decode(rule,q,reference,mode));self.assertEqual(answer,engine.decode(rule,q[::-1],reference[::-1],mode))
            self.assertEqual(answer,engine.prototype(rule,q,reference))
            alerts,open_value=checks(log,q,reference,engine,answer);self.assertEqual(alerts,[])
            self.assertEqual(open_value,'defer' if x!=y and x!=c else answer)
            self.assertEqual(apply_edit(log,'p','wrong',{'a':'safe'},q,reference,engine,one_factor=True),{'a':'safe'})

    def test_repeated_clause_and_tie(self):
        log=past((('a','b'),('c','d')),0,0,0);rule=reconstruct(log,'p','move')
        engine=LocalZero(lambda a,b:float(a==b))
        with self.assertRaises(ValueError):engine.decode(rule,('a','c'),('a','b','c','c'))
        self.assertIsNone(engine.decode(rule,('a','c'),tuple('wxyz')))
        self.assertIsNone(engine.prototype(rule,('a','c'),tuple('wxyz')))

    def test_no_target_leakage(self):
        cases,texts=sources();self.assertEqual(len(texts),480)
        for tag,name,axes,bank in cases:
            for f,p,c in product(range(2),repeat=3):
                log=past(axes,f,p,c);seen=set(bank)|{z for e in log for z in e.words}
                self.assertFalse(seen&set(axes[0][2:]+axes[1][2:]));self.assertEqual(len(seen),8)

    def test_independent_scoring(self):
        rows=[]
        for i,f,p,c,x,y in product(range(2),repeat=6):
            v=('keep','adjust')[(x if not f else y)^p]
            rows.append(dict(id=[i,f,p,c,x,y],arms=dict.fromkeys(ARMS,v),control_errors=[],unrestricted='defer'))
        for bad in [rows[:-1],rows[:-1]+rows[:1],rows+rows[:1]]:
            with self.assertRaises(ValueError):organize(bad,2)
        s=summary(rows,n=2);self.assertEqual(s['stats']['relative']['tables_correct'],16);self.assertFalse(s['pass_controlled'])
        rows[0]['arms']['relative']=None;rows[0]['control_errors']=['withdrawn'];s=summary(rows,n=2)
        self.assertEqual(s['stats']['relative']['tables_correct'],15);self.assertFalse(s['gate']['no_scope_or_revision_error'])

if __name__=='__main__':unittest.main()
