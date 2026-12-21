"""Small, hand-written synthetic logs. Run this file directly with python -B."""

import json
import unittest

from stategraph import apply, apply_overwrite, extraction_prompt


def event(eid, op, key='theme', scope='desk', **fields):
    return dict(id=eid, op=op, scope=scope, key=key, **fields)


def query(log, key='theme', scope='desk'):
    return apply(log, scope, key)


class ReplayTests(unittest.TestCase):
    def test_exact_slots_and_optional_value(self):
        log = [event('a', 'set', value='dark'), event('b', 'set', 'font'),
               event('c', 'block', scope='Desk'), event('d', 'block', 'themes')]
        self.assertEqual(query(iter(log)), {'active': True, 'value': 'dark',
                                           'source': 'a', 'reasons': []})
        self.assertEqual(query(log, 'font'), {'active': True, 'value': None,
                                              'source': 'b', 'reasons': []})
        self.assertEqual(query(log, scope='mobile'), {'active': False, 'value': None,
                                                      'source': None, 'reasons': ['unset']})

    def test_two_blocks_and_ablation(self):
        log = [event('s', 'set', value='dark'), event('b1', 'block'),
               event('b2', 'block'), event('l2', 'lift', ref='b2')]
        self.assertEqual(query(log[:-1])['reasons'], ['blocked:b1', 'blocked:b2'])
        self.assertEqual(query(log), {'active': False, 'value': None,
                                      'source': 's', 'reasons': ['blocked:b1']})
        self.assertTrue(apply_overwrite(log, 'desk', 'theme')['active'])
        log.append(event('l1', 'lift', ref='b1'))
        self.assertEqual(query(log)['value'], 'dark')

    def test_retraction_is_not_a_pause_or_fallback(self):
        log = [event('a', 'set', value='old'), event('s', 'set', value='new'),
               event('b', 'block'), event('r', 'retract'), event('l', 'lift', ref='b')]
        self.assertEqual(query(log), {'active': False, 'value': None,
                                      'source': 's', 'reasons': ['retracted:r']})
        self.assertEqual(query(log + [event('u', 'rollback', ref='r')])['value'], 'new')
        self.assertTrue(query(log + [event('fresh', 'set')])['active'])

    def test_rollback_replays_later_effects_and_can_itself_be_undone(self):
        log = [event('a', 'set', value='old'), event('s', 'set', value='new'),
               event('r', 'retract', ref='s'), event('b', 'block'),
               event('u', 'rollback', ref='s')]
        self.assertEqual(query(log)['source'], 'a')
        self.assertEqual(query(log)['reasons'], ['blocked:b'])
        log.append(event('l', 'lift', ref='b'))
        self.assertEqual(query(log)['value'], 'old')
        log.append(event('redo', 'rollback', ref='u'))
        self.assertEqual(query(log)['reasons'], ['retracted:r'])

    def test_version_block_and_rollback_of_lift(self):
        log = [event('a', 'set'), event('b', 'block', ref='a'),
               event('l', 'lift', ref='b'), event('u', 'rollback', ref='l')]
        self.assertEqual(query(log)['reasons'], ['blocked:b'])
        self.assertTrue(query(log + [event('new', 'set')])['active'])
        self.assertTrue(query(log + [event('ub', 'rollback', ref='b')])['active'])

    def test_dependencies_follow_exact_live_versions_transitively(self):
        log = [event('p', 'set', 'power', value='on'),
               event('d', 'set', 'display', requires=['p']),
               event('s', 'set', requires=['p', 'd'])]
        self.assertTrue(query(log)['active'])
        log.append(event('b', 'block', 'power'))
        self.assertEqual(query(log, 'display')['reasons'], ['requires:p'])
        self.assertEqual(query(log)['reasons'], ['requires:p', 'requires:d'])
        log.append(event('l', 'lift', 'power', ref='b'))
        self.assertTrue(query(log)['active'])
        for change in (event('q', 'set', 'power', value='on'),
                       event('r', 'retract', 'power', ref='p'),
                       event('u', 'rollback', 'power', ref='p')):
            with self.subTest(op=change['op']):
                self.assertFalse(query(log + [change])['active'])
                undo = event('undo', 'rollback', 'power', ref=change['id'])
                self.assertTrue(query(log + [change, undo])['active'])

    def test_invalid_logs_fail_before_replay_or_query_filtering(self):
        s = event('s', 'set')
        b = event('b', 'block')
        bad = [
            [s, s], [event('l', 'lift', ref='b'), b], [event('u', 'rollback', ref='u')],
            [s, event('r', 'retract', 'font', ref='s')],
            [b, event('l', 'lift', scope='other', ref='b')],
            [s, event('u', 'rollback', 'font', ref='s')],
            [s, event('l', 'lift', ref='s'), event('u', 'rollback', ref='l')],
            [event('d', 'set', 'font', requires=['s']), s],
            [s, event('d', 'set', scope='other', requires=['s'])],
            [b, event('d', 'set', 'font', requires=['b'])],
            [event('d', 'set', requires='s')], [event('d', 'set', value=3)],
            [event('l', 'lift')], [event('u', 'rollback', ref='missing')],
            [event('x', 'unknown')], [event('b', 'block', value='oops')],
        ]
        for log in bad:
            with self.subTest(log=log), self.assertRaises(ValueError):
                query(log)

    def test_prompts_and_manual_json_reply(self):
        for lang, text in [('zh', '桌面主题设为“暗色”。'), ('en', 'Use "dark".\n')]:
            prompt = extraction_prompt(text, lang)
            self.assertTrue(prompt.endswith(json.dumps(text, ensure_ascii=False)))
            self.assertIn('rollback', prompt)
        reply = '[{"id":"e1","op":"set","scope":"desk","key":"theme","value":"dark"}]'
        self.assertEqual(query(json.loads(reply))['value'], 'dark')


if __name__ == '__main__':
    unittest.main()
