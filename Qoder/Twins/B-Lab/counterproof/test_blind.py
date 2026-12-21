from blind import *
from protocol import send,response,decode
from ground import confirm,offline
from tempfile import TemporaryDirectory
from copy import deepcopy
from unittest import TestCase,main as run_tests
from unittest.mock import patch

class Test(TestCase):
    def test_frozen_input(self):
        lex={'columns':list('abcdefghijk'),'vocabulary':{k:{'1':'demo'}for k in 'abcdefg'},'episodes':[{'id':'r01','record':[1,1,1,1,1,1,1,1,1,1,1]}]}
        q=[1,1,19,1,1,1,1,2];plan=freeze(q,lex);c={'plan':plan,'digest':seal(plan)};self.assertEqual(check(c,lex),q)
        with self.assertRaises(ValueError):freeze(q+[1],lex)
        with self.assertRaises(ValueError):freeze([1,8]+q[2:],lex)
        with TemporaryDirectory() as d:
            p=Path(d)/'r.json';save(p,c)
            with self.assertRaises(FileExistsError):save(p,c)
        changed=deepcopy(c);changed['plan']['input'][3]=0
        with self.assertRaises(ValueError):check(changed,lex)
        lex['vocabulary']['b']['1']='other'
        with self.assertRaises(ValueError):check(c,lex)
    def test_change_any_frame(self):
        z=offline();r=z['proof'];e=z['events']
        for idx in range(len(r['frames'])):
            for j in (0,1):
                x=deepcopy(r);v=bytearray.fromhex(x['frames'][idx][j]);v[9]^=1;x['frames'][idx][j]=v.hex()
                with self.assertRaises(ValueError):confirm(e,x)
        for mutate in ('witness','status','ids','source'):
            t=deepcopy(r);f=deepcopy(e)
            if mutate=='witness':t['result']['tested'][1]['witness']=['P1','P3']
            if mutate=='status':t['result']['tested'][1]['status']='not_refuted'
            if mutate=='ids':t['rows'].reverse()
            if mutate=='source':f[0]['record'][10]=1
            with self.assertRaises(ValueError):confirm(f,t)
    def test_not_a_live_answer(self):
        z=offline();self.assertEqual(z['proof']['origin'],'simulation');self.assertTrue(all(v['kind']=='refuted' for v in z['statements']))
    def test_new_symbols(self):
        from test import audit
        r=json.loads((D/'counter_simulation.json').read_bytes());obs=audit(r['rx'])
        self.assertTrue(all(not v['witness'] for v in obs['drop3']['tested']))
        self.assertTrue(obs['era_only']['different_periods_not_a_conflict']);self.assertTrue(all(not v['witness'] for v in obs['era_only']['tested']))
        self.assertEqual(obs['prefix7']['tested'][1]['witness'],['P3','P4'])
        self.assertFalse(obs['prefix7']['tested'][1]['different_groups'])
if __name__=='__main__':run_tests()
