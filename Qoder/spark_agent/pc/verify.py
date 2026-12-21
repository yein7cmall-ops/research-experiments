"""Run from the unpacked folder with py -3.12 -B -X utf8 pc/verify.py. Local only."""
from pathlib import Path
import json
import hashlib
import subprocess
import sys
import math
import check_results as check

ROOT = Path(__file__).resolve().parent


def require(cond, label):
    if not cond:
        raise ValueError(label)


def read(name):
    return json.loads((ROOT / name).read_text(encoding='utf8'), object_pairs_hook=check.unique_object)


def costs():
    plan, result = read('cost_plan.json'), read('cost_results.json')
    require(result['plan'] == hashlib.sha256((ROOT / 'cost_plan.json').read_bytes()).hexdigest(), 'changed plan')
    rows = result['records']
    require([r['seed'] for r in rows] == list(range(15101, 15229)), 'cost seed coverage')
    require(len(result['summary']) == 6 and all(len(r['data']) == 6 for r in rows), 'permutation coverage')
    require(len(set(tuple(p) for p in plan['orders'] if sorted(p)==[1,2,3])) == 6, 'price order')
    gates = []
    for i, summary in enumerate(result['summary']):
        require(summary['price'] == plan['orders'][i], 'price index')
        data = [r['data'][i] for r in rows]
        require(all(len(s)==4 and all(len(a)==5 for a in s) for s in data), 'metric coverage')
        for j, arm in enumerate(plan['arms']):
            for k, m in enumerate(summary['byArm'][arm]):
                require(abs(math.fsum(v[j][k] for v in data)/128 - m)<1e-12, 'per-seed mean')
        wins = sum(s[0][1] < s[1][1] for s in data)
        losses = sum(s[0][1] > s[1][1] for s in data)
        require((summary['wins'],summary['losses']) == (wins,losses), 'cost outcomes')
        m = summary['byArm']
        beats = lambda key: m['plastic'][1] < m[key][1] and m['plastic'][2] > m[key][2]
        passed = beats('disconnected') and (summary['price'][1]==1 or (beats('locked') and wins>losses))
        require(passed == summary['pass'], 'permutation gate')
        gates.append(passed)
    require(all(gates)==result['passed'], 'cost gate')
    print('cost gates',gates,flush=True)


def run(*args):
    subprocess.run(['node',*args], cwd=ROOT, check=True)


if __name__=='__main__':
    check.main()
    costs()
    run('build.cjs','--check')
    run('--test','test_field.cjs','test_life.cjs','test_cost.cjs')
    run('recheck_causal.cjs')
    run('test_watch.cjs')
    run('pressure.cjs')
    run('cost_study.cjs')
    print('PASS: reproducibility checks, NOT an overall research victory.')
