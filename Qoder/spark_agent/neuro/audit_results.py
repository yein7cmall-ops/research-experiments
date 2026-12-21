"""Read-only audit from recorded two-history means; no simulator or demo replay."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Snapshot anchor includes the design text, endpoint, thresholds and JS hashes.
PROTOCOL = '8fb8cf8aad3d6e3d2682802fcf2c10096ddecfa8461cbbaa39f741d371b17881'
FILES = ('circuit.js', 'lab.js', 'compare.cjs', '../growth/world.js',
         '../growth/exam.js', '../growth/brain.js', '../growth/branch.js')
COLUMNS = ['free', 'matched', 'stable', 'noise']
CONDITIONS = [['b', 'a^b'], ['!a', 'a^b'], ['b', 'a'], ['!a', 'a']]
CODES = range(8)


def check(ok, where):
    if not ok:
        raise ValueError(where)


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), 'duplicate JSON key')
    return obj


def number(text):
    value = float(text)
    check(math.isfinite(value), 'nonfinite JSON number')
    return value


def load(name):
    return json.loads((ROOT / name).read_bytes(), object_pairs_hook=unique,
                      parse_float=number, parse_constant=number)


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def same(actual, expected, where):
    # Exact binary64 comparison, not rounded display values or a relative tolerance.
    if isinstance(expected, dict):
        check(type(actual) is dict and actual.keys() == expected.keys(), where)
        for key, value in expected.items():
            same(actual[key], value, f'{where}.{key}')
    elif isinstance(expected, list):
        check(type(actual) is list and len(actual) == len(expected), where)
        for i, value in enumerate(expected):
            same(actual[i], value, f'{where}[{i}]')
    else:
        valid = type(actual) in (int, float) if type(expected) is float else type(actual) is type(expected)
        check(valid and actual == expected, f'{where}: {actual!r} != {expected!r}')


def mean(values):
    # Python 3.12 sum() compensates; use JS reduce's left-to-right additions.
    total = 0.0
    for n, value in enumerate(values, 1):
        total += value
    return total / n


def aggregate(rows):
    return [{k: mean(row[i][k] for row in rows) for k in COLUMNS} for i in CODES]


def seed_means(row, seed):
    tag = str(seed)
    check(set(row) == {'seed', 'old', 'byCode', 'conditions'}, tag)
    same(row['seed'], seed, tag)
    conditions = row['conditions']
    check(type(conditions) is list and len(conditions) == 4, tag)
    groups = []
    for j, c in enumerate(conditions):
        loc = f'{seed}.conditions[{j}]'
        check(set(c) == {'old', 'ablations'}, loc)
        check(type(c['old']) in (int, float) and 0 <= c['old'] <= 1, loc + '.old')
        arms = c['ablations']
        check(type(arms) is list and len(arms) == 8, loc)
        group = []
        for i, values in enumerate(arms):
            check(type(values) is list and len(values) == 4, f'{loc}.{i}')
            # Noise is already expected Brier minus 0.25, i.e. mean (p-0.5)^2.
            for k, v in zip(COLUMNS, values):
                check(type(v) in (int, float) and 0 <= v <= (0.25 if k == 'noise' else 1),
                      f'{loc}.{i}.{k}')
            group.append(dict(zip(COLUMNS, values)))
        groups.append(group)
    codes = aggregate(groups)
    old = mean(c['old'] for c in conditions)
    same(row['byCode'], codes, tag + '.byCode')
    same(row['old'], old, tag + '.old')
    return codes, old


def draws(n):
    # Each JS comparison restarts xorshift32 at 8241, hence identical indices.
    # Multiplication by 48 fits in 53 bits; shifting implements floor exactly.
    z = 8241
    for _ in range(10000):
        indices = []
        for _ in range(n):
            z ^= (z << 13) & 0xffffffff
            z ^= z >> 17
            z ^= (z << 5) & 0xffffffff
            indices.append((z * n) >> 32)
        yield indices


def paired(delta, samples):
    dist = sorted(mean(delta[j] for j in sample) for sample in samples)
    return dict(gain=mean(delta), lower=dist[49], upper=dist[9950],
                wins=sum(x > 0 for x in delta), losses=sum(x < 0 for x in delta))


def audit():
    p = load('protocol.json')
    out = load('summary.json')
    data = load('by_seed.json')
    same(digest('protocol.json'), PROTOCOL, 'protocol snapshot')
    same(out['protocol'], PROTOCOL, 'summary.protocol')
    same(p['pins'], {name: digest(name) for name in FILES}, 'pins')
    same(p['seeds'], [8101, 8148], 'range')
    same(p['conditions'], CONDITIONS, 'conditions')
    same(data['columns'], COLUMNS, 'columns')
    rows = data['seeds']
    check(set(data) == {'columns', 'seeds'} and type(rows) is list and len(rows) == 48, 'seeds')
    results = [seed_means(row, seed) for seed, row in enumerate(rows, 8101)]
    avg = aggregate([codes for codes, _ in results])
    old = mean(value for _, value in results)
    same(out['average'], avg, 'average')
    same(out['old'], old, 'old')
    print('code', *COLUMNS)
    for i in CODES:
        print(i, *avg[i].values())
    print('old free', old)
    samples = list(draws(len(rows)))
    comparisons = {}
    for i in (0, 6, 5, 3, 'old'):
        delta = [(legacy if i == 'old' else codes[i]['free']) - codes[7]['free']
                 for codes, legacy in results]
        comparisons[str(i)] = paired(delta, samples)
        print(i, comparisons[str(i)])
    same(out['comparisons'], comparisons, 'comparisons')
    beats = all(c['lower'] > 0.01 for c in comparisons.values())
    guard = {k: avg[7][k] - avg[0][k] for k in ('stable', 'noise')}
    safe = all(v <= 0.01 for v in guard.values())
    flags = dict(beatsAll=beats, safe=safe, passed=beats and safe)
    same({k: out[k] for k in flags}, flags, 'decision')
    print('FULL - LIF', guard, flags)
    print('Audit PASS: 7 pins, 48 x 4 x 8 x 4, max absolute discrepancy 0 (binary64)')


if __name__ == '__main__':
    try:
        audit()
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as error:
        raise SystemExit(f'Audit FAIL: {error}') from error
