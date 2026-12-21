"""R14 preflight tests use no neural predictions and no formal evaluation data."""
from dataclasses import replace
from itertools import product,permutations
import unittest
from contrast_rule import Episode, Revision, active, infer, relation, unrestricted, action
from contrast_run import materials,stimulus,history,controls
from contrast_eval import TABLE,CELLS,check_grid,sign_p,METHODS


class Preflight(unittest.TestCase):
    def test_four_cells_and_ambiguity(self):
        cases,_=materials();exact=lambda x,y:float(x==y)
        for tag,r in cases:
            for axis,p,c in product(range(2),repeat=3):
                log=history(r,axis,p,c);h=active(log,'active',r['field']);self.assertEqual(len(h),9)
                self.assertIsNone(infer(h[:-1]));self.assertEqual(len(set(h)),3)
                self.assertEqual(h[-1][1],r['values'][int(TABLE[axis,p][(1,2)[c]])])
                for i,k in enumerate(CELLS):
                    q=stimulus(r,'history',int(k[0]),int(k[1]));target=r['values'][int(TABLE[axis,p][i])]
                    self.assertEqual(relation(h,q,exact),target)
                    self.assertEqual(relation(h[::-1],q[::-1],exact),target)
                    self.assertEqual(unrestricted(h,q,exact),None if i==(2,1)[c] else target)
                    self.assertEqual(controls(r,log,q,exact),[])
                    self.assertEqual(action('active',r['field'],{'keep':9},log,q,exact),{'keep':9,r['field']:target})

    def test_conflicts_and_revocation(self):
        a=Episode('s','p','key','user',('x','y'),'u');b=replace(a,uid='t',choice='v');c=Revision('r','p','key','user','t')
        self.assertIsNone(infer(active([a,b],'p','key')))
        self.assertEqual(active([a,b,c],'p','key'),[(('x','y'),'u')]);self.assertEqual(active([a,b,replace(c,role='assistant')],'p','key'),active([a,b],'p','key'))
        with self.assertRaises(ValueError):active([a,b,replace(c,owner='bad')],'p','key')
        with self.assertRaises(ValueError):active([a,c,b],'p','key')
        with self.assertRaises(ValueError):active([a,a],'p','key')

    def test_no_action_leak_from_label_order(self):
        h=[(('t','u'),'right'),(('v','w'),'left'),(('u','v'),'left')];s=lambda x,y:float(x==y)
        for order in permutations(h):self.assertEqual(relation(order,('t','w'),s),'right')
        self.assertIsNone(relation(h,('t','w'),lambda a,b:0.))
        self.assertIsNone(relation(h+[(('t','w'),'left')],('t','w'),s))

    def test_grid(self):
        items=[dict(material=0,factor=a,polarity=p,feedback=c,domain=d,cell=k,outputs=dict.fromkeys(METHODS)) for a,p,c,d,k in product(range(2),range(2),range(2),('near','far'),CELLS)]
        check_grid(items,1)
        for bad in (items[:-1],items+[items[-1]],items[:-1]+[items[0]]):
            with self.assertRaises(ValueError):check_grid(bad,1)
        self.assertEqual(sign_p([1,1,1,0]),.25);self.assertEqual(sign_p([0,0]),1)

    def test_counterbalanced_wrong_shortcut(self):
        for a,p,c in product(range(2),repeat=3):
            answer=TABLE[a,p];last=answer[(1,2)[c]];reverse=str(1-int(last))
            self.assertEqual(reverse,answer[(2,1)[c]])
            self.assertEqual(answer.count(reverse),2)
            self.assertNotEqual(reverse*4,answer)

if __name__=='__main__':unittest.main()
