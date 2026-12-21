"""Independent regressions; no benchmark, training data or GPU required."""
import json,unittest
from track_run import parse_q,decode,choose
from link_events import project
from contract import MAP
from policy_run import render


def query(reverse=False):
    a,b=('浮雕','网格') if reverse else ('网格','浮雕')
    return f'请帮我定一下「灰湾」的面板纹理。一般方案是「网格」。\nX：{a}\nY：{b}\n只输出 X 或 Y。'


class TestReader(unittest.TestCase):
    def test_default_not_a_label(self):
        self.assertEqual(decode(query(),'[]')['pred'],'X')
        self.assertEqual(decode(query(True),'[]')['pred'],'Y')
        self.assertFalse(decode(query(),'[]')['has_set'])

    def test_state_value_has_to_be_explicit(self):
        rec=dict(scope='灰湾',key='面板纹理',id='orig',op='set')
        with self.assertRaises(ValueError):decode(query(),json.dumps([rec]))
        rec['value']='浮'
        with self.assertRaises(ValueError):decode(query(),json.dumps([rec]))
        rec['value']='浮雕'
        self.assertEqual(decode(query(),json.dumps([rec]))['pred'],'Y')

    def test_bad_fallback_and_nested_list(self):
        with self.assertRaises(ValueError):parse_q(query().replace('一般方案是「网格」','一般方案是「金边」'))
        with self.assertRaises(ValueError):decode(query(),'[{"requires":[]')
        with self.assertRaises(ValueError):parse_q(query()+'\nY：重复')

    def test_partition(self):
        self.assertEqual(set(MAP),set('SFNODTVIG'))
        self.assertEqual(sorted(MAP.values()),list('AAABBBCCC'))
        r={'id':'never-show-the-id','question':'要做什么呢？','memories':['甲','不在本条中']}
        txt=render(r,r['memories'][0],'decision')
        self.assertNotIn(r['id'],txt);self.assertNotIn(r['memories'][1],txt)
        self.assertEqual(txt.count(r['question']),1)


class TestProjection(unittest.TestCase):
    def test_entities_and_synonymous_field(self):
        texts=['灰湾那块做浮雕。','绿湾那块做浮雕。','绿湾的浮雕因为返修暂停。']
        ops=['set','set','block']
        r=project(query(),texts,ops)
        self.assertEqual(r['pred'],'Y');self.assertEqual(len(r['events']),1)
        self.assertEqual(project(query(True),texts,ops)['pred'],'X')
        with self.assertRaises(ValueError):project(query(),texts,ops,False)

    def test_two_causes_and_one_undo(self):
        texts=['灰湾原来指定浮雕。','灰湾的浮雕因雕刻机检修临时暂停。','灰湾的浮雕因场地改造临时暂停。','解除雕刻机检修造成的限制。']
        ops=['set','block','block','lift']
        r=project(query(),texts,ops)
        self.assertEqual(r['state']['reasons'],['blocked:e3']);self.assertEqual(r['pred'],'X');self.assertEqual(r['overwrite'],'Y')
        texts+=['解除场地改造的限制。','撤回上次解除雕刻机检修的决定。'];ops+=['lift','undo']
        self.assertEqual(project(query(),texts,ops)['state']['reasons'],['blocked:e2'])

    def test_ambiguous_source_not_most_recent(self):
        texts=['灰湾的面板纹理改浮雕。','灰湾面板纹理暂停。','灰湾面板纹理暂停。','解除灰湾面板纹理限制。']
        with self.assertRaisesRegex(ValueError,'ambiguous'):project(query(),texts,['set','block','block','lift'])

    def test_skip_and_cancel_set(self):
        texts=['灰湾个人选浮雕。','若灰湾选网格呢？','我撤回灰湾浮雕那个长期偏好。']
        self.assertEqual(project(query(),texts,['set','skip','undo'])['pred'],'X')

if __name__=='__main__':unittest.main()
