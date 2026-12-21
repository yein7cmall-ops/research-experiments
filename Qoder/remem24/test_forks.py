"""Mechanism tests, not a benchmark. Includes an INDEX-style delayed recall exercise."""
from fractions import Fraction as F
from itertools import product,combinations
from math import inf
import unittest
from activation import distances
from dormancy import effect,withdraw
from forks import Scenario, Signal, Unidentified, first_fork, minimum_separators, solve, execute
from fork_demo import distinguish, effective, schedule, acquisition
from justification import Graph, Justification, fact


def delayed_index(n, expiring, reset_all=False):
    """At t0 a universal blocker hides n source bits. At t1 a notice clears
    all but source j (or clears all n in the negative control). j is not
    available at t0. Contract is evaluated with the old event interpreter.
    """
    worlds=[];signals=[[] for k in range(n)]
    for bits in product([0,1], repeat=n):
        conditions={i for i,b in enumerate(bits) if b}|{n}
        for j in range(n):
            released=set(range(n+1)) if reset_all else set(range(n+1))-{j}
            choices=tuple(frozenset(['use_preference' if effective(conditions,s) else 'use_default'])
                          for s in ((),released))
            worlds.append(Scenario(('day','all' if reset_all else f'except:{j}'),choices))
            for i,b in enumerate(bits):signals[i].append(str(b))
    tests=[Signal(str(i),(1,None if i<expiring else 1),tuple(col)) for i,col in enumerate(signals)]
    plan=solve(worlds,tests);results=[]
    for ix,w in enumerate(worlds):
        actions,reads,price=execute(plan,lambda t:w.public[t],lambda name,t:signals[int(name)][ix])
        if any(a not in choices for a,choices in zip(actions,w.allowed,strict=True)):
            raise AssertionError('wrong action')
        first={int(i) for t,i in reads if t==0};late={int(i) for t,i in reads if t==1}
        required=set() if reset_all else {int(w.public[1].split(':')[1])}
        if first!=(set() if reset_all else set(range(expiring))) or late!=required-first:
            raise AssertionError('nonoptimal timing or information crossed the clock')
        results.append(price)
    if F(sum(results),len(worlds))!=plan.cost:raise AssertionError('inconsistent cost')
    return plan.cost,len(worlds)


class TestJustification(unittest.TestCase):
    def fixture(self):
        g=Graph()
        for k in ['permit','alternative','hold']:g.add_fact(fact(k,'case','input',kind='observation'))
        g.add_fact(fact('act','case','next','consider',kind='derived'))
        g.add(Justification('main','act',source='permit'))
        return g

    def test_derived_does_not_turn_into_a_premise(self):
        g=self.fixture();g.retract('permit');self.assertFalse(g.query('case','next').active)
        g.retract('main');self.assertFalse(g.query('case','next').active)
        g.rollback('permit','r1');self.assertFalse(g.query('case','next').active)
        g.rollback('main','r2');self.assertTrue(g.query('case','next').active)

    def test_provenance_not_union_of_blocked_and_active_routes(self):
        g=self.fixture();g.add(Justification('backup','act',supports=('alternative',),blockers=('hold',)))
        self.assertEqual(g.query('case','next').paths,(('act','main','permit'),))
        g.retract('permit');d=g.query('case','next')
        self.assertEqual(d.blockers,('hold',));self.assertEqual(d.missing,('permit',));self.assertFalse(d.active)
        g.retract('hold');self.assertEqual(g.query('case','next').paths,(('act','backup','alternative'),))

    def test_cycle_and_type_collision_do_not_modify_graph(self):
        g=self.fixture()
        with self.assertRaises(ValueError):g.add(Justification('loop','permit',blockers=('act',)))
        with self.assertRaises(ValueError):g.add_fact(fact('main','case','x'))
        self.assertTrue(g.query('case','next').active)


class TestAdvice(unittest.TestCase):
    def test_future_state_count(self):
        for n in range(1,7):
            report=distinguish(n)
            self.assertEqual(report['global_reset_only'],2)
            self.assertEqual(report['independent'][-1]['states'],2**n)
            self.assertEqual(len(report['shortest_witness']['release']),n-1)

    def test_lifetime_changes_optimal_acquisition(self):
        self.assertEqual(acquisition('reopen')['planned_cost'],'2/5')
        self.assertEqual(acquisition('expiring')['planned_cost'],'1')
        self.assertEqual(acquisition('late_costly')['planned_cost'],'1')
        self.assertEqual(acquisition('reopen',worst=True)['planned_cost'],'1')

    def test_nonbinary_conflict(self):
        self.assertEqual(schedule()['minimal_conflicts'],((0,1,2),))

    def test_no_permission_even_for_one_outlier(self):
        worlds=[Scenario(('same',),(frozenset([v]),),m) for v,m in [('left',100000),('right',1)]]
        gate=Signal('restricted',(1,),('yes','no'),guards=(True,False))
        with self.assertRaises(Unidentified):solve(worlds,[gate])
        _,cores=first_fork(worlds,[0,1]);self.assertEqual(minimum_separators(cores,{'unhelpful':['same']*2}),())
        self.assertEqual(minimum_separators(cores,{'identity':[1,2],'source':[2,1]}),(('identity',),('source',)))

    def test_missing_source_does_not_trigger_a_guess(self):
        worlds=[Scenario(('start',),(frozenset([a]),)) for a in 'ab']
        plan=solve(worlds,[Signal('hint',(1,),('x','y'))])
        with self.assertRaises(ValueError):execute(plan,lambda t:'start',lambda name,t:'unknown')

    def test_delayed_index(self):
        n=4
        for k in range(n+1):
            expected=F(k)+F(n-k,n)
            self.assertEqual(delayed_index(n,k),(expected,n*2**n))
            self.assertEqual(delayed_index(n,k,True),(0,n*2**n))


def event(k,op,ref=None):
    e=dict(id=str(k),scope='office',key='k',op=op)
    if ref is not None:e['ref']=str(ref)
    if op=='set':e['value']='v'
    return e


class TestActivation(unittest.TestCase):
    def check_profile(self,log,prices):
        p=distances(log,prices);self.assertEqual(p.live[p.parent.index(-1)],effect(log)[0])
        allowed=[i for i,e in enumerate(log) if prices.get(e['id'],1) is not None]
        best=[inf]*len(log)
        for width in range(len(allowed)+1):
            for u in combinations(allowed,width):
                value=effect(withdraw(log,u));cost=sum(prices.get(log[i]['id'],1) for i in u)
                for i in range(len(log)):
                    if i not in u and cost<best[i] and value!=effect(withdraw(log,u+(i,))):best[i]=cost
        self.assertEqual(tuple(best),p.depth)
        for i,c in enumerate(best):
            w=p.witness(i)
            if c==inf:self.assertIsNone(w);continue
            self.assertNotIn(i,w);self.assertTrue(set(w)<=set(allowed))
            self.assertEqual(c,sum(prices.get(log[j]['id'],1) for j in w))
            self.assertNotEqual(effect(withdraw(log,w)),effect(withdraw(log,w+(i,))))

    def test_tree_space_positive_free_and_inaccessible(self):
        # Every earlier-parent tree on five ordered nodes, multiple legal costs.
        for parent in product(*(range(i) for i in range(1,5))):
            log=[event(0,'set')]+[event(i,'rollback',p) for i,p in enumerate(parent,1)]
            for cost in [{},{'1':None,'2':0,'3':5},{'0':None,'1':6,'2':1,'3':None,'4':2}]:
                self.check_profile(log,cost)

    def test_named_block_before_setting_and_nested_changes(self):
        log=[event(0,'block'),event(1,'set'),event(2,'lift',0),event(3,'rollback',2),event(4,'retract',1)]
        self.check_profile(log,{'0':None,'2':6,'3':2,'4':0})

    def test_guard_unsupported_cases(self):
        with self.assertRaises(ValueError):distances([event(0,'set'),event(1,'set')])
        with self.assertRaises(ValueError):distances([event(0,'set'),event(1,'lift',0)])
        with self.assertRaises(ValueError):distances([dict(event(0,'set'),requires=['a'])])
        with self.assertRaises(ValueError):distances([event(0,'set'),event(1,'rollback',2)])
        with self.assertRaises(ValueError):distances([event(0,'set')],{'0':-1})

if __name__=='__main__':unittest.main()
