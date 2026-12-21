"""独立重放默认 active 孪生轨迹。Node 只提供待比较的原始 twins 输出。"""

import json
import subprocess
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from reprlib import repr as short

ROOT = Path(__file__).resolve().parent
SEEDS = (42, 7101, 1, 0x7FFFFFFF)  # 默认值、设计首种子、合法区间两端
NODE = """
const branch = require('./branch.js');
const seed = Number(require('node:fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(branch.twins({seed})));
"""


def mix(word):
    # 每次乘法只保留低 32 位，使 Python 的右移始终为逻辑右移。
    for shift, factor in ((16, 0x7FEB352D), (15, 0x846CA68B)):
        word = ((word ^ (word >> shift)) * factor) & 0xFFFFFFFF
    return word ^ (word >> 16)


def signals(seed, t, j):
    key = mix(mix(seed) ^ mix(0x80000000 + 4 * t + j))
    return tuple(mix(key ^ tag) >> 31 for tag in range(4))


CHANCE = (Fraction(1, 2),) * 8


def infer(samples):
    """按等权样本计数；每个桶的少数类个数就是该桶最少错数。"""
    n = len(samples)
    best = (2 * n, 0)
    table = CHANCE
    if n >= 6:
        for mask in range(1, 8):
            bins = [[0, 0] for _ in range(8)]
            for code, y in samples:
                bins[code & mask][y] += 1
            margins = [one - zero for zero, one in bins]
            if min(margins) > -2 or max(margins) < 2:
                continue
            errors = sum(min(pair) for pair in bins)
            cost = 4 * errors + 3 * (2 ** mask.bit_count() + 1)
            if (cost, mask) < best:  # 同价优先未定，再优先小掩码
                best = cost, mask
                rates = [Fraction(2 * one + 1, 2 * (zero + one + 1))
                         for zero, one in bins]
                table = tuple(rates[x & mask] for x in range(8))
    return best[1], table


@dataclass
class Site:
    history: list[tuple[int, int]] = field(default_factory=list)
    start: int = 0
    mask: int = 0
    table: tuple[Fraction, ...] = CHANCE
    epoch: int = 0
    pending: int = -1
    last: int = -1
    voltage: int = 0
    change: int = 0

    def window(self):
        return self.history[max(self.start, len(self.history) - 64):]

    def level(self, t):
        wait = t - self.last - 1
        return (3 * self.voltage // 4 + 8 + min(40, 3 * wait) + self.change
                + 9 * (len(self.history) < 9) + 21 * (self.pending >= 0))

    def learn(self, code, y, p, stats):
        # 严格小于 1/4 才算反证；仅在该台再次被选中后检查过期。
        wrong = (p if y else 1 - p) < Fraction(1, 4)
        index = len(self.history)
        gap = index - self.pending
        if self.pending >= 0 and gap > 5:
            stats['expired'] += 1
            self.pending = -1
        revision = wrong and self.pending >= 0
        if revision:
            stats['revisions'] += 1
            stats['gap5'] += gap == 5
            self.start = self.pending  # 保留首个反证在内的整个后缀
            self.epoch += 1
            self.pending = -1
        elif wrong:
            self.pending = index

        self.history.append((code, y))
        before = self.mask
        self.mask, self.table = infer(self.window())
        self.change = max(self.change, 20 * revision, 14 * wrong, 10 * (before != self.mask))
        return wrong, revision

    def snapshot(self, time):
        return dict(rows=[2 * x + y for x, y in self.window()], mask=self.mask,
                    n=len(self.history), epoch=self.epoch, wait=time - self.last - 1,
                    v=self.voltage, change=self.change, firstBad=self.pending)


def replay(options, side, stats):
    # 两侧均从空状态重算，不载入 JS 的前缀、动作、观测或快照。
    sites = [Site() for _ in range(3)]
    cursor = 0
    fork, join, end = (options[k] for k in ('fork', 'join', 'end'))
    for t in range(end):
        levels = [s.level(t) for s in sites]
        order = [(cursor + offset) % 3 for offset in range(3)]
        j = max(order, key=levels.__getitem__)
        chosen = sites[j]
        a, b, c, noise = signals(options['seed'], t, j)
        code = 4 * a + 2 * b + c
        before, p = chosen.mask, chosen.table[code]
        if j == 0:
            y = a ^ b if t >= join else b if side == 1 and t >= fork else a
        else:
            y = b ^ c if j == 1 else noise

        for i, site in enumerate(sites):
            site.voltage = 0 if i == j else levels[i]
            site.change = max(0, site.change - 2)
        chosen.last = t
        wrong, revision = chosen.learn(code, y, p, stats)
        cursor = (j + 1) % 3
        focus = sites[0]
        row = dict(at=t, levels=levels, j=j, code=code, before=before, p=float(p), y=y,
                   wrong=wrong, revision=revision, epoch=chosen.epoch, after=chosen.mask,
                   counts=[len(s.history) for s in sites], focus=focus.mask,
                   n=len(focus.window()), era=focus.epoch, probe=list(map(float, focus.table)))
        state = None
        if t + 1 in (fork, join, end):
            state = dict(time=t + 1, sites=[s.snapshot(t + 1) for s in sites], next=cursor)
        yield row, state


def check(path, expected, actual):
    """逐字段精确比较，包括布尔类型、数组长度和多余字段。"""
    if type(expected) is type(actual):
        if isinstance(expected, dict):
            for key, value in expected.items():
                check(f'{path}.{key}', value, actual.get(key))
            if expected.keys() == actual.keys():
                return
            raise SystemExit(f'FAIL {path}: unexpected keys {actual.keys() - expected.keys()}')
        if isinstance(expected, list):
            check(path + '.length', len(expected), len(actual))
            for i, value in enumerate(expected):
                check(f'{path}[{i}]', value, actual[i])
            return
        if expected == actual:
            return
    raise SystemExit(f'FAIL {path}: expected={short(expected)} actual={short(actual)}')


def verify(options, stats):
    seed = options['seed']
    result = subprocess.run(['node', '-e', NODE], cwd=ROOT, input=str(seed),
                            encoding='utf-8', stdout=subprocess.PIPE, check=True, timeout=30)
    observed = json.loads(result.stdout)
    case = f'seed={seed}'
    check(case + ' options', options, observed.get('o'))
    check(case + ' edit', -1, observed.get('edit'))
    lives = observed.get('lives', [])
    check(case + ' lives.length', 2, len(lives))
    traces = [replay(options, side, stats) for side in range(2)]
    for side, life in enumerate(lives):
        check(f'{case} side={side} rows.length', options['end'], len(life.get('rows', [])))
    for t in range(options['end']):
        for side, trace in enumerate(traces):
            where = f'{case} side={side} t={t}'
            row, state = next(trace)
            life = lives[side]
            check(where, row, life['rows'][t])
            if t + 1 == options['fork']:
                check(where + ' prefix', state, observed.get('prefix'))
            elif t + 1 == options['join']:
                check(where + ' atJoin', state, life.get('atJoin'))
            elif t + 1 == options['end']:
                check(where + ' end', state, life.get('end'))


def main():
    design = json.loads((ROOT / 'design.json').read_text(encoding='utf-8'))
    for name in ('brain.js', 'world.js', 'branch.js'):
        check('pin ' + name, design['pins'][name], sha256((ROOT / name).read_bytes()).hexdigest())
    defaults = design['defaults']
    check('design.defaults', dict(seed=42, fork=72, join=192, end=384, alternative='b',
                                  future='a^b', mode='active'), defaults)
    stats = Counter()
    for seed in SEEDS:
        verify({**defaults, 'seed': seed}, stats)
    rows = len(SEEDS) * 2 * defaults['end']
    print(f"PASS seeds={SEEDS} rows={rows} probe_values={8 * rows} "
          f"revisions={stats['revisions']} gap5={stats['gap5']} expired={stats['expired']}")


if __name__ == '__main__':
    main()
