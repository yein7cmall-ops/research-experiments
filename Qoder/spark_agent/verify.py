"""Run: py -3.12 -X utf8 -B verify.py  (stdlib only, no device access).
Checks a bit-exact reference, the saved CSV and, if installed, Icarus Verilog.
--write-csv creates a NEW traces.csv. --vectors creates NEW vectors.txt for the TB.
Masks are decimal in CSV: bit 0=A, ..., bit 5=F. Q columns use 16 raw units per 1.
"""
import argparse
import csv
import io
import os
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
CASES = ('chain', 'cut', 'feedback', 'inhibit', 'paired_off', 'paired_on')
A, B, C, D, E, F = range(6)
PULSES = (0, 10, 20)
HEADER = ('case', 't', 'stim', 'spikes', 'population', 'wave_q',
          'vA_q', 'vB_q', 'vC_q', 'vD_q', 'vE_q', 'vF_q', 'w_bc_q')


class Lif:
    """Sparse, event-driven reference. W is keyed by (source, destination)."""
    def __init__(self, vectors):
        self.vectors = vectors
        self.clock(rst=1)

    def step(self, stim, learn):
        charge = [3 * v // 4 + (16 if stim & (1 << i) else 0)
                  for i, v in enumerate(self.v)]
        for (src, dst), weight in self.w.items():
            if self.s & (1 << src):
                charge[dst] += weight
        fired = sum(1 << i for i, q in enumerate(charge) if q >= 16)
        self.v = [q if 0 < q < 16 else 0 for q in charge]
        self.wave = 3 * self.wave // 4 + 16 * fired.bit_count()
        if learn and self.s & (1 << B) and fired & (1 << C):
            old = self.w.get((B, C), 0)
            if 0 < old < 16:
                self.w[B, C] = min(16, old + 4)
        self.s = fired

    def clock(self, *, rst=0, clear=0, we=0, src=0, dst=0, w=0, en=0, stim=0, learn=0):
        assert -128 <= w < 128 and 0 <= stim < 64 and 0 <= src < 8 and 0 <= dst < 8
        if rst or clear:
            self.v, self.s, self.wave = [0] * 6, 0, 0
            if rst:
                self.w = {}
        elif we:
            if src < 6 and dst < 6:
                self.w[src, dst] = w
        elif en:
            self.step(stim, learn)
        n = self.s.bit_count()
        bc = self.w.get((B, C), 0)
        assert 0 <= self.wave <= 384 and all(0 <= v < 16 for v in self.v)
        packed = sum(v << (4*i) for i, v in enumerate(self.v))
        # Testbench input then post-edge expected output; each field is hex.
        values = (rst, clear, we, src, dst, w & 255, en, stim, learn,
                  self.s, n, self.wave, packed, bc & 255)
        self.vectors.append(' '.join(f'{x:x}' for x in values))
        return (stim, self.s, n, self.wave, *self.v, bc)

    def connect(self, src, dst, w):
        self.clock(we=1, src=src, dst=dst, w=w)


def setup(case, vectors):
    assert case in CASES
    net = Lif(vectors)
    for src, dst in ((A, B), (A, F), (C, D), (D, E)):
        net.connect(src, dst, 16)
    if case != 'cut':
        net.connect(B, C, 8 if case.startswith('paired') else 16)
    if case == 'feedback':
        net.connect(E, B, 16)
    if case == 'inhibit':
        net.connect(F, C, -8)
    return net


def trial(net, pulses=PULSES, pair=False, learn=False):
    rows = []
    for t in range(32):
        stim = int(t in pulses) | (4 if pair and t in (2, 12) else 0)
        row = net.clock(en=1, stim=stim, learn=int(learn))
        rows.append(dict(zip(HEADER[2:], row, strict=True)))
    return rows


def times(rows, cell):
    return [t for t, r in enumerate(rows) if r['spikes'] & (1 << cell)]


def checks(vectors):
    data = {c: trial(setup(c, vectors), pair=c.startswith('paired'), learn=c == 'paired_on')
            for c in CASES}
    ref = data['chain']
    for c, rows in data.items():
        assert [r['stim'] for r in rows] == [int(t in PULSES) +
            4 * int(c.startswith('paired') and t in (2, 12)) for t in range(32)]
        wave = 0
        for r in rows:
            assert r['population'] == r['spikes'].bit_count()
            wave = (wave * 3 >> 2) + (r['population'] << 4)
            assert r['wave_q'] == wave
        print(f"{c:11} E={times(rows, E)}  peak_q={max(r['wave_q'] for r in rows)}")
    assert times(ref, E) == [4, 14, 24]
    assert times(data['feedback'], E) == [4, 8, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30]
    assert times(data['cut'], C) == times(data['inhibit'], C) == []
    assert [r['vC_q'] for r in data['inhibit'][2:9]] == [8, 6, 4, 3, 2, 1, 0]
    assert all(x['wave_q'] == y['wave_q'] for x, y in zip(data['cut'], data['inhibit']))
    assert all(r['vC_q'] == 0 for r in data['cut'])
    off, on = data['paired_off'], data['paired_on']
    assert [r['stim'] for r in on] == [r['stim'] for r in off]
    assert [r['w_bc_q'] for r in on] == [8]*2 + [12]*10 + [16]*20
    assert all(r['w_bc_q'] == 8 for r in off)
    assert times(off, E) == [4, 14] and times(on, E) == [4, 14, 24]

    # Same physical register bank in the model: cut, clear only state, then repair.
    net = setup('chain', vectors)
    original = trial(net, (0,))
    net.clock(clear=1)
    net.connect(B, C, 0)
    cut = trial(net, (0,))
    net.clock(clear=1)
    net.connect(B, C, 16)
    assert trial(net, (0,)) == original
    assert [r['spikes'] for r in original] == [1, 34, 4, 8, 16] + [0]*27
    assert [r['spikes'] for r in cut] == [1, 34] + [0]*30
    assert [r['wave_q'] for r in original[:6]] == [16, 44, 49, 52, 55, 41]
    assert [r['wave_q'] for r in cut[:6]] == [16, 44, 33, 24, 18, 13]
    assert original[15]['wave_q'] == 1 and not any(r['wave_q'] for r in original[16:])
    assert cut[11]['wave_q'] == 1 and not any(r['wave_q'] for r in cut[12:])
    loop = trial(setup('feedback', vectors), (0,))
    assert times(loop, E) == list(range(4, 32, 4))
    assert all(r['population'] for r in loop)
    print('Single pulse PASS: A0 B,F1 C2 D3 E4; cut stops after t=1; restored 32/32; loop E=', times(loop, E))

    # Priority, negative clamp, simultaneous fan-in, accumulation and bounded learning.
    net = Lif(vectors)
    net.connect(A, C, -128)
    net.connect(B, C, 127)
    prev = net.clock(en=1, stim=3)
    assert net.clock(stim=3) == prev
    assert net.clock(we=1, src=6, dst=C, w=16, en=1, stim=3) == prev
    net.clock(en=1, stim=4)
    assert net.s == 0 and net.v[C] == 15
    net.clock(clear=1, we=1, src=B, dst=C, w=1, en=1)
    assert net.w[B, C] == 127 and net.wave == 0
    net.connect(B, C, 10)
    for mask in (2, 2, 0):
        net.clock(en=1, stim=mask, learn=1)
    assert net.s == 4 and net.w[B, C] == 14
    for w in (14, 0, -1, 24):
        net.clock(clear=1)
        net.connect(B, C, w)
        net.clock(en=1, stim=2)
        net.clock(en=1, stim=4, learn=1)
        assert net.w[B, C] == (16 if w == 14 else w)
    net.clock(rst=1, clear=1, we=1, en=1, w=127)
    net.clock(en=1, stim=63)
    assert net.clock(en=1)[1:4] == (0, 0, 72)
    rng = random.Random(731)
    for dst in range(6):
        for src in range(6):
            net.connect(src, dst, rng.randrange(-128, 128))
    for _ in range(256):
        net.clock(we=int(rng.randrange(5) == 0), src=rng.randrange(8), dst=rng.randrange(8),
                  w=rng.randrange(-128, 128), en=rng.getrandbits(1), stim=rng.randrange(64),
                  learn=rng.getrandbits(1))
    return data


def run_rtl(vectors):
    compiler, runner = shutil.which('iverilog'), shutil.which('vvp')
    if not (compiler and runner):
        print('RTL SKIP: iverilog + vvp not both on PATH. No HDL result claimed.')
        return
    with tempfile.TemporaryDirectory(prefix='rtl_', dir=ROOT) as tmp:
        work = Path(tmp)
        (work / 'vectors.txt').write_text('\n'.join(vectors) + '\n', encoding='ascii')
        env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
        for source in ('spark_lif.v', 'tb_spark_lif.sv'):
            shutil.copyfile(ROOT / source, work / source)
        subprocess.run([compiler, '-g2012', '-Wall', '-s', 'tb_spark_lif', '-o', 'sim.vvp',
                        'spark_lif.v', 'tb_spark_lif.sv'], cwd=work, env=env, check=True, timeout=60)
        result = subprocess.run([runner, 'sim.vvp'], cwd=work, env=env, check=True,
                                stdout=subprocess.PIPE, text=True, timeout=60)
        print(result.stdout.strip())
        assert f'RTL PASS: {len(vectors)} edges' in result.stdout.splitlines()


def main():
    if not __debug__:
        raise RuntimeError('Run without -O: assertions are the tests.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write-csv', action='store_true')
    parser.add_argument('--vectors', action='store_true')
    args = parser.parse_args()
    vectors = []
    data = checks(vectors)
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator='\n')
    out.writerow(HEADER)
    for case, rows in data.items():
        for t, row in enumerate(rows):
            out.writerow([case, t, *row.values()])
    path = ROOT / 'traces.csv'
    if args.write_csv:
        with path.open('x', newline='', encoding='ascii') as f:
            f.write(buf.getvalue())
    assert path.read_text(encoding='ascii') == buf.getvalue(), 'CSV mismatch'
    if args.vectors:
        with (ROOT / 'vectors.txt').open('x', encoding='ascii') as f:
            f.write('\n'.join(vectors) + '\n')
    print(f'Reference + CSV PASS: {sum(map(len, data.values()))} samples; {len(vectors)} clock vectors prepared')
    run_rtl(vectors)


if __name__ == '__main__':
    main()
