"""Offline X/Y scoring. All rates use the full key; deltas are candidate minus baseline."""

import argparse
import json
from collections import defaultdict
from random import Random
from statistics import quantiles
from typing import NamedTuple


SEED = 42
ITERATIONS = 2000


class Pair(NamedTuple):
    family: str
    x_id: str  # ID whose gold is X
    y_id: str  # ID whose gold is Y


def _unique_object(fields):
    # A regular json.load would silently overwrite duplicate IDs in the key.
    obj = {}
    for name, value in fields:
        if name in obj:
            raise ValueError(f'duplicate JSON key: {name!r}')
        obj[name] = value
    return obj


def _pairs(key):
    if not isinstance(key, dict) or not key:
        raise ValueError('expected a nonempty key object')
    groups = defaultdict(list)
    for ident, entry in key.items():
        if not ident or not isinstance(entry, dict) or set(entry) != {'pair', 'gold', 'family'}:
            raise ValueError(f'invalid key entry for id {ident!r}')
        pair, gold, family = entry['pair'], entry['gold'], entry['family']
        if not all(isinstance(s, str) and s for s in (pair, family)) or gold not in ('X', 'Y'):
            raise ValueError(f'invalid pair, family or gold for id {ident!r}')
        groups[pair].append((gold, family, ident))

    pairs = []
    # Stable sampling order regardless of key and JSONL ordering.
    for name, members in sorted(groups.items()):
        if len(members) != 2:
            raise ValueError(f'pair {name!r} must contain exactly two IDs')
        (gx, family, x_id), (gy, other, y_id) = sorted(members)
        if family != other or gx == gy:
            raise ValueError(f'pair {name!r} must have one family and opposite golds')
        pairs.append(Pair(family, x_id, y_id))
    return pairs


def _predictions(lines, key, label):
    predictions = {}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        where = f'{label}:{number}'
        try:
            row = json.loads(line, object_pairs_hook=_unique_object)
        except ValueError as exc:
            raise ValueError(f'{where}: {exc}') from exc
        if not isinstance(row, dict) or not isinstance(row.get('id'), str):
            raise ValueError(f'{where}: expected an object with a string id')
        ident = row['id']
        if ident not in key:
            raise ValueError(f'{where}: unknown id {ident!r}')
        if ident in predictions:
            raise ValueError(f'{where}: duplicate id {ident!r}')
        pred = row.get('pred')
        predictions[ident] = pred if pred in ('X', 'Y') else None
    return predictions


def _score(pairs, predictions):
    hits = []
    invalid = missing = different = 0
    for _, x_id, y_id in pairs:
        x, y = predictions.get(x_id), predictions.get(y_id)
        missing += (x_id not in predictions) + (y_id not in predictions)
        invalid += (x is None) + (y is None)
        if x is not None and y is not None and x != y:
            different += 1
        hits.append((x == 'X') + (y == 'Y'))

    n = len(pairs)
    correct = sum(hits)
    both = hits.count(2)
    return {
        'items': 2 * n,
        'correct': correct,
        'accuracy': correct / (2 * n),
        'invalid': invalid,
        'missing': missing,
        'pairs': n,
        'both_correct': both,
        'both_correct_rate': both / n,
        'both_wrong': hits.count(0),
        'one_correct': hits.count(1),
        'valid_different_pairs': different,
    }, hits


def _contrast(observed, samples, denominator):
    # The first and last of 39 inclusive cut points are the 2.5% and 97.5% percentiles.
    cuts = quantiles(samples, n=40, method='inclusive')
    return {'delta': observed / denominator,
            'ci95': [cuts[0] / denominator, cuts[-1] / denominator]}


def _bootstrap(candidate_hits, baseline_hits):
    # Each draw keeps both questions, both runs and both metrics together.
    differences = [(c - b, (c == 2) - (b == 2))
                   for c, b in zip(candidate_hits, baseline_hits, strict=True)]
    n = len(differences)
    rng = Random(SEED)
    correct_samples, both_samples = [], []
    for _ in range(ITERATIONS):
        correct, both = zip(*rng.choices(differences, k=n))
        correct_samples.append(sum(correct))
        both_samples.append(sum(both))
    correct, both = zip(*differences)
    return {
        'accuracy': _contrast(sum(correct), correct_samples, 2 * n),
        'both_correct_rate': _contrast(sum(both), both_samples, n),
    }


def evaluate(key_file, candidate_file, baseline_file):
    """Read three text streams and return overall and per-family paired results."""
    key = json.load(key_file, object_pairs_hook=_unique_object)
    pairs = _pairs(key)
    candidate = _predictions(candidate_file, key, 'candidate')
    baseline = _predictions(baseline_file, key, 'baseline')

    def report(group):
        cand, cand_hits = _score(group, candidate)
        base, base_hits = _score(group, baseline)
        return {'candidate': cand, 'baseline': base,
                'comparison': _bootstrap(cand_hits, base_hits)}

    families = defaultdict(list)
    for pair in pairs:
        families[pair.family].append(pair)
    return {
        'bootstrap': {'seed': SEED, 'iterations': ITERATIONS, 'unit': 'pair'},
        'overall': report(pairs),
        'by_family': {name: report(group) for name, group in sorted(families.items())},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('key_file', metavar='KEY_FILE')
    parser.add_argument('candidate', metavar='CANDIDATE.jsonl')
    parser.add_argument('--baseline', required=True, metavar='BASELINE.jsonl')
    args = parser.parse_args(argv)
    try:
        with (
            open(args.key_file, encoding='utf-8-sig') as key,
            open(args.candidate, encoding='utf-8-sig') as candidate,
            open(args.baseline, encoding='utf-8-sig') as baseline,
        ):
            result = evaluate(key, candidate, baseline)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
