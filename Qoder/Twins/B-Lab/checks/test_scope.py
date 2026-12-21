import sys,unittest,json,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from discover import probes,plan
from link import snapshot,validate,ROOT,frame,unpack
from audit import verify


def fixture():
    return [dict(id='i'+str(i),record=[1,2,20+i,c,x,6,1,i+1,g,1,d]) for i,(c,x,g,d) in enumerate([(3,9,1,3),(3,9,2,3),(3,8,3,1),(4,9,4,1)])]

class Tests(unittest.TestCase):
    def test_open(self):
        a=fixture();b=copy.deepcopy(a)
        for x in b:x['record'][10]=4-x['record'][10]
        p=list(probes(a,4));self.assertEqual(p,list(probes(b,4)));self.assertEqual(p,list(probes(a[::-1],4)))
        self.assertIn([1,2,0,3,9,6,1,4],[x['fields'] for x in p if x['ready']]);self.assertFalse(any(e['ready'] for e in probes(a,2)))
        for r in b:r['record'][8]=1
        self.assertFalse(any(e['ready'] for e in probes(b,4)))
    def test_era(self):
        a=fixture()[:2];a[1]['record'][6]=2;self.assertEqual(list(probes(a,4)),[])
        a[1]['supersedes']=a[0]['id']
        with self.assertRaises(ValueError):validate(a)
    def test_nonowner(self):
        for source in [2,3,4]:
            a=fixture();a[0]['record'][9]=source
            with self.assertRaises(ValueError):list(probes(a,4))
    def test_no_injection(self):
        rx=bytes(27)
        with self.assertRaises(ValueError):unpack(frame(0,1,bytes(11)),rx)
        with self.assertRaises(ValueError):frame(4,1,bytes(11))
        t=json.loads((ROOT/'checks/simulated.json').read_bytes())['trace'][0]
        d=t['decision'];d['evidence']=d['evidence'][:1]
        with self.assertRaises(ValueError):verify(t['events'],t['query'],d)
    def test_no_self_learning(self):
        a=fixture();b=copy.deepcopy(a);plan(a,1);plan(a,4);self.assertEqual(a,b)
        self.assertEqual(len(snapshot(a,1)),1)
    def test_anonymous_discovery(self):
        a=fixture();q=next(x['fields'] for x in probes(a,4) if x['fields'][3:6]==[3,9,6]);self.assertEqual(q[2],0)
        t=json.loads((ROOT/'checks/simulated.json').read_bytes())['trace'];case=next(x for x in t if x['name']=='open_discovery');self.assertEqual(q,case['query']);self.assertEqual([x['record'] for x in a],case['events']);self.assertEqual(case['decision']['status'],'hypothesis')

if __name__=='__main__':unittest.main()
