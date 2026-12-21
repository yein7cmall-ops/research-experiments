"""Synthetic, in-memory tests; no trajectory files are used."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import pair_eval


def make_key(*families):
    return {f'{i}{side}': {'pair': f'p{i}', 'gold': gold, 'family': family}
            for i, family in enumerate(families)
            for side, gold in [('a', 'X'), ('b', 'Y')]}


def lines(*answers):
    return '\n'.join(json.dumps({'id': ident, 'pred': pred, 'extra': [1, 2]})
                     for ident, pred in answers)


def evaluate(key, candidate='', baseline=''):
    return pair_eval.evaluate(StringIO(json.dumps(key)), StringIO(candidate), StringIO(baseline))


class PairEvalTests(unittest.TestCase):
    def test_overall_and_families(self):
        key = make_key('A', 'A', 'B', 'B')
        candidate = lines(('1b', 'X'), ('0a', 'X'), ('1a', 'Y'), ('2b', 'X'),
                          ('3a', '?'), ('0b', 'Y'), ('2a', 'X'))
        baseline = lines(('0a', 'X'), ('0b', 'X'), ('1a', 'X'), ('1b', 'Y'),
                         ('2a', 'Y'), ('2b', 'X'), ('3a', 'X'), ('3b', 'Y'))
        result = evaluate(key, candidate, baseline)
        overall = result['overall']
        self.assertEqual(overall['candidate'], {
            'items': 8, 'correct': 3, 'accuracy': 3/8, 'invalid': 2, 'missing': 1,
            'pairs': 4, 'both_correct': 1, 'both_correct_rate': 0.25,
            'both_wrong': 2, 'one_correct': 1, 'valid_different_pairs': 2,
        })
        self.assertEqual(overall['baseline']['accuracy'], 5/8)
        self.assertEqual(overall['baseline']['valid_different_pairs'], 3)
        for metric in ('accuracy', 'both_correct_rate'):
            self.assertEqual(overall['comparison'][metric]['delta'], -0.25)
        a, b = result['by_family']['A'], result['by_family']['B']
        self.assertEqual(a['candidate']['both_correct_rate'], 0.5)
        self.assertEqual(a['baseline']['accuracy'], 0.75)
        self.assertEqual(b['candidate']['invalid'], 2)
        self.assertEqual(b['candidate']['valid_different_pairs'], 0)
        self.assertEqual(b['comparison']['both_correct_rate']['delta'], -0.5)
        self.assertEqual(result, evaluate(dict(reversed(key.items())),
                                          '\n'.join(reversed(candidate.splitlines())), baseline))

    def test_invalid_and_missing_never_reduce_denominators(self):
        for bad in [None, 'x', ' X', '', 1, [], {}]:
            with self.subTest(pred=bad):
                result = evaluate(make_key('A'), lines(('0a', 'X'), ('0b', bad)))['overall']
                c, b = result['candidate'], result['baseline']
                self.assertEqual((c['invalid'], c['accuracy'], c['one_correct']), (1, 0.5, 1))
                self.assertEqual(c['valid_different_pairs'], 0)
                self.assertEqual((b['invalid'], b['missing'], b['both_wrong']), (2, 2, 1))
                self.assertEqual(b['accuracy'], 0)
        c = evaluate(make_key('A'), '{"id":"0a"}')['overall']['candidate']
        self.assertEqual((c['invalid'], c['missing']), (2, 1))

    def test_bootstrap_keeps_pairs_and_runs_together(self):
        # Each pair gains one correct item, but on opposite sides of the pair.
        c = lines(('0a', 'X'), ('0b', 'Y'), ('1a', 'X'), ('1b', 'X'))
        b = lines(('0a', 'X'), ('0b', 'X'), ('1a', 'Y'), ('1b', 'X'))
        result = evaluate(make_key('A', 'A'), c, b)
        self.assertEqual(result['bootstrap'], {'seed': 42, 'iterations': 2000, 'unit': 'pair'})
        contrast = result['overall']['comparison']
        self.assertEqual(contrast['accuracy'], {'delta': 0.5, 'ci95': [0.5, 0.5]})
        self.assertEqual(contrast['both_correct_rate'], {'delta': 0.5, 'ci95': [0, 1]})
        same = evaluate(make_key('A', 'A'), c, c)['overall']['comparison']
        for metric in same.values():
            self.assertEqual(metric, {'delta': 0, 'ci95': [0, 0]})

    def test_bad_prediction_ids_on_either_side(self):
        for data, reason in [(lines(('0a', None), ('0a', 'X')), 'duplicate id'),
                             (lines(('unknown', 'Y')), 'unknown id'),
                             ('{"id":"0a","id":"0b"}', 'duplicate JSON key'),
                             ('{"pred":"X"}', 'string id')]:
            for c, b in [(data, ''), ('', data)]:
                with self.subTest(candidate=c, baseline=b), self.assertRaisesRegex(ValueError, reason):
                    evaluate(make_key('A'), c, b)

    def test_malformed_pairs_and_duplicate_key(self):
        key = make_key('A')
        bad_keys = [{}, {'0a': key['0a']}, {**key, 'third': key['0a']}]
        for changes in [{'family': 'B'}, {'gold': 'X'}, {'gold': 'Z'}, {'pair': 1}, {'family': None}]:
            bad_keys.append({**key, '0b': {**key['0b'], **changes}})
        for bad in bad_keys:
            with self.subTest(key=bad), self.assertRaises(ValueError):
                evaluate(bad)
        with self.assertRaisesRegex(ValueError, 'duplicate JSON key'):
            pair_eval.evaluate(StringIO('{"a":{},"a":{}}'), StringIO(), StringIO())

    def test_cli_json_and_failure_streams(self):
        files = {'key': json.dumps(make_key('测试')), 'cand': lines(('0a', 'X')), 'base': ''}
        args = ['key', 'cand', '--baseline', 'base']
        with patch('pair_eval.open', create=True, side_effect=lambda path, **kw: StringIO(files[path])):
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                pair_eval.main(args)
            self.assertEqual(err.getvalue(), '')
            self.assertEqual(json.loads(out.getvalue())['by_family']['测试']['candidate']['accuracy'], 0.5)
            files['base'] = 'not JSON'
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                pair_eval.main(args)
            self.assertNotEqual(caught.exception.code, 0)
            self.assertEqual(out.getvalue(), '')
            self.assertIn('baseline:1', err.getvalue())


if __name__ == '__main__':
    unittest.main()
