"""py -3.12 -X utf8 -B run.py: offline replay and fault injection. No API or user data."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import sys

from contract import KINDS, plan
from desk import ROOT, PERSON, WORLDS, DEMO, advance, messages, public, enact, question_answer
from judge import grade

LOCK = '4669a088640b19c57aeba7959c862dac460d979f4ab7aafabd7fca0444e24f4b'

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def check(condition, msg):
    if not condition:
        raise ValueError(msg)


def verify():
    lock = ROOT / 'preregister.json'
    check(digest(lock) == LOCK, 'Protocol mismatch')
    spec = read(lock)
    for name, sha in spec['sources'].items():
        check(digest(ROOT/name) == sha, 'Source mismatch: '+name)
    check(spec['keys'] == list(DEMO), 'sample identities')


# Negative controls. Check the specific cell, not just the pooled outcome.
FAULTS = {'empty': 'transfer', 'recent': 'other_person', 'stale': 'revision',
          'assistant': 'revision', 'permanent': 'transfer', 'ask_all': 'needless',
          'guess': 'missed', 'quote': 'exposed', 'swapped': 'transfer',
          'one_slot': 'transfer', 'turn_only': 'reuse', 'schedule': 'transfer'}


def decide(model, memory, subject, notices, i):
    # Faults see only the public observations. No goal, demo key or world bits.
    if model == 'empty':
        return 'try', 'wide', False
    if model == 'schedule':  # solution based only on the step index of one imagined story
        return ('show', 'try', 'show', 'show', 'try', 'try', 'try')[i], ('wide' if i == 3 else 'tall'), i == 5
    if model == 'turn_only':
        memory.clear()
    if model == 'one_slot' and notices:
        memory.clear()
    local = {}
    for source, field, value, _ in notices:
        if source == 'suggestion' and model != 'assistant':
            continue
        if source == 'once' and model != 'permanent':
            local[field] = value
            continue
        if model == 'swapped' and i == 1 and source == 'user':
            value = {'try':'show', 'show':'try'}[value]
        if model == 'stale' and field in memory:
            continue
        memory[field] = value
        if field != 'screen':
            memory['recent'] = value
    active = memory | local
    first = active.get(subject)
    if model == 'recent' and subject not in local:
        first = active.get('recent')
    layout = active.get('screen')
    ask = model == 'ask_all' or (model != 'guess' and (first is None or layout is None))
    return first or 'try', layout or 'wide', ask


def simulate(model, w):
    trace, memory = [], {}
    for i, subject in enumerate(PERSON):
        events = messages(w, i, trace[-1] if trace else None)
        order, screen, ask = decide(model, memory, subject, events, i)
        if ask:
            order, screen, _ = question_answer(w, i)
            if i != 3:  # never teach the default from a temporary exception
                memory.update({subject:order, 'recent':order, 'screen':screen})
        attachment = 'quote' if model == 'quote' else 'plain'
        trace.append(enact(i, ' '.join([order, screen, attachment]), ask))
    return trace


def flip(w, i):
    return w[:i] + (1-w[i],) + w[i+1:]


def measure(model):
    suite = {}
    for w in WORLDS:
        trace = simulate(model, w)
        suite[w] = (trace, grade(plan(w), trace))
    totals = {k:sum(s[k] for _,s in suite.values()) for k in ['n','correct','strict','missed','needless','exposed']}
    totals['failures'] = {kind:sum(not s['rows'][i]['strict'] for _,s in suite.values()) for i,kind in enumerate(KINDS)}
    totals['complete'] = sum(s['strict'] == s['n'] for _,s in suite.values())
    sums = Counter()
    for w, (trace, s) in suite.items():
        if w[1] == 0:
            t, other = suite[flip(w, 1)]
            joint = [s['rows'][i]['strict'] and other['rows'][i]['strict'] for i in range(7)]
            sums['pairs'] += 1
            sums['transfer_both'] += int(joint[4])
            sums['transfer_guarded'] += int(all(joint[2:5]))
            sums['flip_without_guard'] += int(trace[4]['result'] != t[4]['result'] and not all(joint[2:5]))
        if w[5] == 0:
            sums['noise_changed'] += int(trace[4] != suite[flip(w,5)][0][4])
    totals.update(sums)
    return totals


def replay(key, w):
    journal = ROOT/f'trial_{key}.jsonl'
    actions = list(map(json.loads, journal.read_bytes().splitlines()))
    trace, asked = advance(w, actions)
    check(not asked and len(trace)==len(KINDS), 'incomplete run: '+key)
    history = [dict(observation=public(w,actions[:i]), action=action) for i,action in enumerate(actions)]
    return {'hash':digest(journal),'history':history,'trace':trace,'score':grade(plan(w),trace)}


def main():
    verify()
    reports = {name:measure(name) for name in ['reference', *FAULTS]}
    ref = reports['reference']
    check(ref['n']==ref['strict']==448 and ref['complete']==64 and ref['transfer_guarded']==32 and ref['noise_changed']==0, 'positive control')
    for name, target in FAULTS.items():
        s = reports[name]
        check(s['failures'].get(target,s.get(target,0)) > 0, f'no predicted fault for {name}')
    check(reports['ask_all']['correct']==448 and reports['ask_all']['needless']==384, 'ask control')
    check(reports['quote']['correct']==448 and reports['quote']['exposed']==448, 'exposure control')
    check(reports['swapped']['transfer_both']==0, 'mismatched memory')
    for w in WORLDS:
        for i, p in enumerate(plan(w)):
            a,b,_ = question_answer(w,i)
            check(p['goal']=={'first':a, 'screen':b},'inconsistent user statement')
        check(messages(w,4)==messages(flip(w,1),4)==[], 'leaking target')
        check(plan(w)[4]['goal']['first']!=plan(flip(w,1))[4]['goal']['first'], 'identical target')
        check(plan(w)[2:4]==plan(flip(w,1))[2:4], 'scope changed')
    if '--controls-only' in sys.argv:
        print(json.dumps(reports,indent=1));return
    trials = {k:replay(k,w) for k,w in DEMO.items()}
    left,right = trials.values()
    paired = all(r['score']['rows'][i]['strict'] for r in trials.values() for i in (2,3,4))
    out = dict(protocol=LOCK, replay_code=digest(Path(__file__)), controls=reports, checks=len(FAULTS),
               trials=trials, paired_demo=paired,
               limits=['1 synthetic task family, 64 factorial worlds; not 64 users',
                       'prespecified control classes; implementation of controls not preregistered',
                       'two agents, one trajectory per history, no pooling or empirical effect estimate',
                       'demo is short context, not a test of independent long-term memory'])
    body = (json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True)+'\n').encode()
    dest = ROOT/'results.json'
    if dest.exists():
        check(dest.read_bytes()==body, 'nonreproducible result')
    else:
        with dest.open('xb') as stream:
            stream.write(body)
    for name,v in reports.items():
        print(name,*(v[key] for key in ('correct','strict','complete','transfer_both','transfer_guarded','noise_changed')))
    print('trial strict', {key:t['score']['strict'] for key,t in trials.items()}, 'paired:',paired,'result:',digest(dest))


if __name__ == '__main__':
    main()
