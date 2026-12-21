import unittest
from justification import Graph,Justification,fact

class JustificationTests(unittest.TestCase):
    def test_alternative_proofs_survive_independent_retraction(self):
        g=Graph();g.add_fact(fact('s1','u','style','dark'));g.add_fact(fact('s2','u','style','dark'));g.add_fact(fact('p','u','style','dark'))
        g.add(Justification('j1','p',supports=('s1',)));g.add(Justification('j2','p',supports=('s2',)))
        self.assertEqual(g.query('u','style').value,'dark')
        g.retract('s1');self.assertTrue(g.query('u','style').active)
        g.retract('s2');self.assertFalse(g.query('u','style').active)
        g.rollback('s1','rb1');self.assertTrue(g.query('u','style').active)

    def test_two_blockers_are_independent(self):
        g=Graph()
        g.add_fact(fact('base','u','source','ready'))
        for ident in ('b1','b2'):g.add_fact(fact(ident,'u','layout',None,'block'))
        g.add_fact(fact('effective','u','layout','x'))
        g.add(Justification('use','effective',supports=('base',),blockers=('b1','b2')))
        self.assertFalse(g.query('u','layout').active)
        g.retract('b1');g.retract('b2');self.assertTrue(g.query('u','layout').active)
        g.rollback('b1','rb-b1');self.assertFalse(g.query('u','layout').active)
        g.rollback('b2','rb-b2');self.assertFalse(g.query('u','layout').active)

    def test_requires_transitive_and_retraction_reopens(self):
        g=Graph();g.add_fact(fact('power','u','power','on'));g.add_fact(fact('screen','u','screen','on'));g.add_fact(fact('final','u','mode','safe'))
        g.add(Justification('screen-needs-power','screen',requires=('power',)))
        g.add(Justification('final-needs-screen','final',requires=('screen',)))
        self.assertEqual(g.query('u','mode').value,'safe')
        g.retract('power');self.assertFalse(g.query('u','mode').active)
        g.rollback('power','restore-power');self.assertEqual(g.query('u','mode').value,'safe')

    def test_conflicting_active_values_do_not_collapse_to_last_write(self):
        g=Graph();g.add_fact(fact('a','u','format','short'));g.add_fact(fact('b','u','format','long'))
        d=g.query('u','format');self.assertFalse(d.active);self.assertIsNone(d.value);self.assertEqual(d.alternatives,('short','long'))
        g.retract('b');self.assertEqual(g.query('u','format').value,'short')

    def test_minimal_proof_contains_support_chain(self):
        g=Graph();g.add_fact(fact('a','u','theme','dark'));g.add_fact(fact('b','u','theme','dark'));g.add_fact(fact('c','u','theme','dark'))
        g.add(Justification('j-b','b',supports=('a',)));g.add(Justification('j-c','c',supports=('b',)))
        d=g.query('u','theme');self.assertTrue({'c','j-c','b','j-b','a'}<=set(d.proof))

if __name__=='__main__':unittest.main()
