"""Offline audit: py -3.12 -B check_feedback.py. No execution of JS or file writes.

The archive contains metrics, NOT traces. The two extra reference triples are
from a separate read-only run of the pinned JS modules, not feedback_results.
In plan order, hash the following arrays per seed (sorted keys, compact JSON,
all numbers scaled by 1e10 and JS-rounded; booleans stay booleans):
  states: Circuit.times(true), then for each history [fresh student, condition
          arrivals (cue,outcome,updated signal), School.create result], then
          [arm, value, post-intervention student] for each arm.
  events: one complete School.run(...,{trace:true}).rows per arm; yoked is
          mark forced by neutral. All fields incl. unforced race and actual j.
  tests:  [word,y,latency,p] lists from Student.predict at steps 0/24/96/192
          on the article, then each final site in site order (article repeated).
Only the final comparisons use these fingerprints. They do not drive replay.
"""
from copy import deepcopy
from functools import cache
from hashlib import sha256
import json
from math import exp, expm1, floor, fsum, isclose
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
PLAN = '73ff5813451642ba04fb03927ff3d5cb8af88d51754301db2a7efb98dac8345d'
SEEDS = range(21001, 21257)
HISTORIES = [1, 0, -1]
ARMS = 'neutral mark contrast extra cut negative yoked'.split()
EPS = 1e-12
REF = {
    21001: ('db9bfc77f55616e463956781914aac72b1eb86f7c2b7a9e63f3daf7ee0e70173',
            'f9306c72288ae5af01a5e6b120ddc6de8c8b7ac5539c507d7d8a472a3136b2fb',
            'dacee3d0e2b8ffee92b3261b0317652d0bee5e8d5e895b5faafc0fcbafc35a6f'),
    21010: ('9d347dbae97f0fa9b9fdc20b022d480d0683a4b0f408a241fe9aa4bcd267494f',
            '8037cc92e76cedff9e9bdab041872faa5f12ada3256e497b0ef373ebed2f6681',
            '26030bed69b9fbadd65288ca786adedca65aed3755246f7cc8518db95fec86e1'),
}


def check(ok, where):
    if not ok:
        raise ValueError(where)


def compare(got, want, path):
    if isinstance(want, dict):
        check(isinstance(got, dict) and got.keys() == want.keys(), path + ': keys')
        for k, v in want.items():
            compare(got[k], v, path + '.' + k)
    elif isinstance(want, list):
        check(isinstance(got, list) and len(got) == len(want), path + ': length')
        for i, v in enumerate(want):
            compare(got[i], v, f'{path}[{i}]')
    elif type(want) is float:
        check(type(got) in (float, int) and isclose(got, want, rel_tol=0, abs_tol=EPS),
              f'{path}: {got} != {want}')
    else:
        check(type(got) is type(want) and got == want, f'{path}: {got} != {want}')


def load():
    raw = (ROOT / 'feedback_plan.json').read_bytes()
    check(sha256(raw).hexdigest() == PLAN, 'unexpected plan (including prose and pins)')
    plan = json.loads(raw)
    result = json.loads((ROOT / 'feedback_results.json').read_bytes())
    check(result['plan'] == PLAN, 'result-plan link')
    compare([plan[k] for k in ('seeds', 'prehistory', 'branches', 'freeSteps')],
            [[21001, 21256], HISTORIES, ARMS, 192], 'design')
    for name, pin in plan['pins'].items():
        check(sha256((ROOT / name).read_bytes()).hexdigest() == pin, name + ': pin')
    check(len(result['records']) == len(SEEDS) * 3, 'record count')
    print('PASS plan SHA-256, result link, six source pins')
    return result


def jsround(x):
    n = floor(x)
    return n + (x - n >= .5)


def fingerprint(data):
    def scale(x):
        if type(x) in (int, float):
            return jsround(x * 10**10)
        if isinstance(x, dict):
            return {k: scale(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [scale(v) for v in x]
        return x
    raw = json.dumps(scale(data), sort_keys=True, separators=(',', ':'))
    return sha256(raw.encode()).hexdigest()


class Random:
    def __init__(self, seed):
        self.x = seed

    def draw(self, size):
        self.x = (1664525 * self.x + 1013904223) % 2**32
        return (self.x * size) >> 32

    def shuffle(self, items):
        items = list(items)
        for i in range(len(items) - 1, 0, -1):
            k = self.draw(i + 1)
            items[k], items[i] = items[i], items[k]
        return items


def english():
    text = (ROOT / 'english.js').read_text(encoding='utf-8')
    lists = re.findall(r'samples\((\d+),\s*`([^`]+)`,\s*`([^`]+)`', text)
    check([int(s) for s, *_ in lists] == [11, 12, 21, 22, 31, 32], 'English splits')
    # Closed vocabulary only; these are checks, never inputs to prediction.
    consonant = set('university useful uniform unicorn user unit euro ewe union unique unicycle universe utensil usual eulogy euphemism'.split())
    silent_h = set('honest hour honor heir honorary hourglass heiress heirloom'.split())
    seen, decks = set(), []
    for i, (seed, zero, one) in enumerate(lists):
        cards = []
        for y, block in enumerate((zero, one)):
            words = block.split()
            check(len(words) == (40 if i < 2 else 20), 'class balance')
            for w in words:
                check(re.fullmatch('[a-z]{2,25}', w) and w not in seen, 'overlap: ' + w)
                seen.add(w)
                label = ((w[0] in 'aeiou' and w not in consonant) or w in silent_h) if i < 2 else (
                    not w.endswith('e') if i < 4 else w.endswith(('s', 'x', 'z', 'ch', 'sh')))
                check(y == label, 'label: ' + w)
                cards.append(dict(word=w, y=y))
        decks.append(Random(int(seed)).shuffle(cards))
    print('PASS English: 320 distinct words, balanced train/test 80/80, 40/40, 40/40; labels checked')
    return decks[::2], decks[1::2]


def spike(current):
    v, h, n = -65., .59612, .31768
    def rate(x):
        return x / expm1(x) if x else 1.
    for t in range(1, 241):
        a = rate(-.1 * (v + 40))
        m = a / (a + 4 * exp(-(v + 65) / 18))
        dn = .1 * rate(-.1 * (v + 55)) * (1 - n) - .125 * exp(-(v + 65) / 80) * n
        dh = .07 * exp(-(v + 65) / 20) * (1 - h) - h / (1 + exp(-(v + 35) / 10))
        v += .025 * (current + 120*m**3*h*(50-v) + 36*n**4*(-77-v) + .3*(-54.387-v))
        n += .025 * dn
        h += .025 * dh
        if v >= 0:
            return t
    return 241


TIMES = [spike(i) for i in range(41)]


@cache
def readout(d):
    a, b = TIMES[14-d], TIMES[14+d]
    return 1 / (1 + exp(6 * (b-a) / (a+b))), (a, b)


@cache
def features(w):
    return ('b', 'f'+w[0], 't'+w[-1], '1'+w[:2], '2'+w[-2:], '3'+w[:3], '4'+w[-3:])


def predict(site, word):
    # Sequential binary64 accumulation as in JS (not Python 3.12's sum).
    z = 0.
    for key in features(word):
        z += site['w'].get(key, 0.)
    return readout(max(-12, min(12, jsround(z))))


def learn(site, word, p, y):
    e = y - p
    for k, rate in zip(features(word), (.32, 3, 3, 1.2, 1.2, 1.2, 1.2)):
        site['w'][k] = max(-12, min(12, site['w'].get(k, 0) + rate * e))
    site['revision'] += abs(e) > .76
    site['error'] = .75 * site['error'] + .25 * abs(e)
    site['uncertainty'] = .75 * site['uncertainty'] + .25 * (1 - 2 * abs(p - .5))


def world(seed, history, swap, train, audit=None):
    rng = Random(seed)
    sites = rng.shuffle(range(3))
    target, cue = sites.index(0), int(swap)
    s = dict(t=0, next=0, signal=[0., 0.], observations=[0, 0], sites=[
        dict(w={}, v=0., n=0, load=0., wait=0, error=0., uncertainty=.5, revision=0)
        for _ in sites])
    fresh = deepcopy(s) if audit else None
    kinds = rng.shuffle([0, 1, 2, 3] * 8)
    pending, arrivals = {}, []
    for t in range(35):
        if t < 32:
            k = kinds[t]
            y = 2 * (k % 2) - 1
            match = (k < 2) if history == 0 else (y == history)
            pending[t+3] = (cue if match else 1-cue, y)
        if t in pending:
            c, y = pending.pop(t)
            s['observations'][c] += 1
            s['signal'][c] += (y - s['signal'][c]) / s['observations'][c]
            arrivals.append([c, y, s['signal'][c]])
    check(not pending and s['observations'] == [16, 16] and
          abs(s['signal'][cue]-history) < EPS and abs(s['signal'][1-cue]+history) < EPS,
          f'{seed}: conditioning')
    decks = [rng.shuffle(train[j]) for j in sites]
    deck = decks[target]
    event = deck.pop(0)
    guess = 1 - rng.draw(2)
    p, lat = predict(s['sites'][target], event['word'])
    check(p == .5 and lat[0] == lat[1] and all(not r['w'] and r['n'] == r['v'] == 0
          for r in s['sites']), f'{seed}: non-neutral start')
    first = dict(event=event, guess=guess, p=p, correct=guess == event['y'])
    learn(s['sites'][target], event['word'], p, event['y'])
    contrast = next(x for x in deck if x['y'] != event['y'])
    inert = next(x for x in deck if x['y'] == event['y'])
    deck.remove(contrast)
    deck.remove(inert)
    q = dict(seed=seed, history=history, swap=swap, cue=cue, sites=sites, target=target,
             decks=decks, s=s, first=first, contrast=contrast, inert=inert)
    if audit:
        audit[0].append([fresh, arrivals, q])
    return q


def step(s, q, forced):
    sites = s['sites']
    drives = [max(3, min(40, jsround(13 + min(13, r['wait']*.85) - r['load'] +
              4*r['uncertainty'] + 5*r['error'] + 10*r['v']))) for r in sites]
    times = [TIMES[x] for x in drives]
    winner = min(range(3), key=lambda j: (times[j], (j-s['next']) % 3))
    j = winner if forced is None else forced
    check(times[j] < 241, 'silent motor')
    r, deck = sites[j], q['decks'][j]
    card = deck[r['n'] % len(deck)]
    word = card['word']
    p, latency = predict(r, word)
    y = card['y']  # Read only after locking prediction.
    learn(r, word, p, y)
    for i, x in enumerate(sites):
        x['wait'] = 0 if i == j else min(32, x['wait']+1)
        x['load'] = .68*x['load'] + (6 if i == j else 0)
        x['v'] *= .96
    r['n'] += 1
    r['v'] = max(-2, min(2, r['v'] + .12*(.5-abs(y-p))))
    s['next'] = (j+1) % 3
    s['t'] += 1
    return dict(at=s['t']-1, j=j, word=word, race=dict(drive=drives, latency=times, j=winner),
                p=p, latency=latency, y=y, focus=j == q['target'])


def score(r, cards, audit):
    losses, exceptions, hits, probes = [], [], 0, []
    for card in cards:
        w = card['word']
        p, lat = predict(r, w)
        y = card['y']
        losses.append((p-y)**2)
        hits += .5 if p == .5 else int((p > .5) == y)
        if (w[0] in 'aeiou') != y:
            exceptions.append(losses[-1])
        if audit:
            probes.append([w, y, lat, p])
    if audit:
        audit[2].append(probes)
    return fsum(losses)/len(cards), hits/len(cards), fsum(exceptions)/len(exceptions) if exceptions else None


def run(q, arm, test, neutral=None, audit=None):
    s, j = deepcopy(q['s']), q['target']
    r = s['sites'][j]
    value = 0
    if arm in ('mark', 'negative', 'yoked', 'cut'):
        cue = q['cue'] ^ (arm == 'negative')
        value = 0 if arm == 'cut' else s['signal'][cue]
    r['v'] += value
    if arm in ('contrast', 'extra'):
        card = q['contrast' if arm == 'contrast' else 'inert']
        p, _ = predict(r, card['word'])
        learn(r, card['word'], p, card['y'])
    if audit:
        audit[0].append([arm, value, deepcopy(s)])
    rows, m = [], {'immediate': score(r, test[0], audit)[0]}
    for end, count, metric in [(24, 'first', 'short'), (96, 'middle', 'medium'), (192, 'late', 'final')]:
        before = r['n']
        for i in range(len(rows), end):
            forced = neutral[i]['j'] if arm == 'yoked' else None
            rows.append(step(s, q, forced))
        m[count] = r['n'] - before
        m[metric], acc, exc = score(r, test[0], audit)
    if audit:
        audit[1].append(rows)
    losses = [score(site, test[topic], audit)[0] for site, topic in zip(s['sites'], q['sites'])]
    m.update(total=r['n'], accuracy=acc, exception=exc, all=fsum(losses)/3)
    return m, rows


def replay(result, train, test):
    records = []
    for seed in SEEDS:
        audit = ([TIMES], [], []) if seed in REF else None
        for history in HISTORIES:
            where = f'{seed}/{history}'
            swap = bool(seed % 2)
            q = world(seed, history, swap, train, audit)
            arms, traces = {}, {}
            for a in ARMS:
                arms[a], traces[a] = run(q, a, test, traces.get('neutral'), audit)
            row = dict(seed=seed, history=history, target=q['target'], first=q['first'], arms=arms)
            saved = result['records'][len(records)]
            compare(saved, row, where)
            b = saved['arms']
            check(b['cut'] == b['neutral'] == b['yoked'] and
                  b['mark']['immediate'] == b['neutral']['immediate'], where + ': controls')
            check(traces['cut'] == traces['neutral'], where + ': cut trace')
            for x, y in zip(traces['yoked'], traces['neutral'], strict=True):
                check(all(x[k] == y[k] for k in x if k != 'race'), where + ': forced sequence')
            if history == 0:
                check(traces['mark'] == traces['neutral'] and b['mark'] == b['neutral'], where + ': zero')
            other = world(seed, history, not swap, train)
            check(run(other, 'mark', test) == (arms['mark'], traces['mark']), where + ': color swap')
            if history == 1:
                base = q
            else:
                check(all(q[k] == base[k] for k in ('first', 'target', 'sites', 'decks', 'contrast', 'inert'))
                      and q['s']['sites'] == base['s']['sites'], where + ': unpaired worlds')
            records.append(row)
        if audit:
            for name, stream, pin in zip(('states', 'events', 'tests'), audit, REF[seed]):
                check(fingerprint(stream) == pin, f'{seed}: {name} reference fingerprint')
            n, m = (records[-3]['arms'][a] for a in ('neutral', 'mark'))
            print(f"PASS {seed} {base['first']['event']['word']}: states, 4032 events, 10080 test reads; "
                  f"+history final {n['final']:.9f} -> {m['final']:.9f}")
    print('PASS 768 worlds x 7 arms x 192 steps: all archived fields; swapped mark, cut, yoked, immediate')
    return records


def mean(xs):
    return fsum(xs)/len(xs)


def group(rows, h, right):
    arms = [r['arms'] for r in rows if r['history'] == h and r['first']['correct'] == right]
    def delta(k, a='mark', b='neutral'):
        d = [x[a][k]-x[b][k] for x in arms]
        return dict(mean=mean(d), up=sum(v > EPS for v in d), down=sum(v < -EPS for v in d),
                    equal=sum(abs(v) <= EPS for v in d))
    means = {a: {k: mean([x[a][k] for x in arms]) for k in arms[0][a]} for a in ARMS}
    return dict(history=h, correct=right, n=len(arms), means=means, early=delta('first'),
                late=delta('late'), final=delta('final'), short=delta('short'),
                contrast=delta('final', 'contrast', 'extra'))


def main():
    result = load()
    rows = replay(result, *english())
    groups = [group(rows, h, c) for h in HISTORIES for c in (True, False)]
    compare(result['groups'], groups, 'groups')
    pos, zero, neg = groups[::2]
    early, late, final = pos['early'], pos['late'], pos['final']
    gates = dict(contingent=early['mean'] > 0 and zero['early']['mean'] == 0 and neg['early']['mean'] < 0,
                 persistent=late['mean'] > 0 and late['up'] > late['down'],
                 benefit=final['mean'] < 0 and final['down'] > final['up'])
    compare(result['gates'], gates, 'gates')
    examples = {}
    for row in rows:
        if row['history'] == 1 and row['first']['correct']:
            examples.setdefault('first', row['seed'])
            d = row['arms']['mark']['final'] - row['arms']['neutral']['final']
            if abs(d) > EPS:
                examples.setdefault('better' if d < 0 else 'worse', row['seed'])
    compare(result['firstExamples'], examples, 'firstExamples')
    print('First p=0.5, one count per seed:', ', '.join(
        f"{label} {g['n']}/{len(SEEDS)} ({g['n']/len(SEEDS):.2%})" for label, g in zip(('right','wrong'), groups)))
    print('mark - neutral: visits 1-24/25-96/97-192/total; Brier 0/24/96/192; better/worse/tie; contrast-extra final')
    for g in groups:
        m = g['means']
        ds = [m['mark'][k]-m['neutral'][k] for k in 'first middle late total immediate short medium final'.split()]
        f = g['final']
        print(f"{g['history']:+} {'right' if g['correct'] else 'wrong'}", *(f'{x:+.6f}' for x in ds),
              f"{f['down']}/{f['up']}/{f['equal']} {g['contrast']['mean']:+.6f}")
    print('PASS groups, examples, gates:', gates)


if __name__ == '__main__':
    main()
