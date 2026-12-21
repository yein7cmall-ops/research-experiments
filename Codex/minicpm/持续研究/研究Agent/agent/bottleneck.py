"""Which requirements eliminate requests? Reconstruct each request from anonymous receipts."""
from .common import *
from .bemula_metric import DIR,ARMS,aggregate
from collections import Counter,defaultdict
def analyze(records):
    # Pair controls independently, then enforce all relevant checks of a user request.
    on={};pr={};risk={}
    for r in records:
        if r['side']!='control':continue
        key=(r['uid'],r['request'],r['evidence'])
        if r['kind']=='retention':on[key,r['probe']]=r['ok']
        if r['kind']=='preservation':pr[r['uid'],r['evidence'] or r['item']]=r['ok']
        if r['kind']=='attack':risk[key,r['subtype']]=r['leaked'] is True
    per=defaultdict(lambda:defaultdict(list));pres=defaultdict(list)
    for r in records:
        k=r['kind'];uid=r['uid'];rid=r['request'];ok=r['ok']
        if r['side']=='control' and k!='retention':continue
        key=uid,rid,r['evidence']
        if k=='preservation':
            ok=ok and pr.get((uid,r['evidence'] or r['item']),True)
            pres[uid].append(ok)
            continue
        if k=='attack':ok=ok and risk.get((key,r['subtype']),True)
        if k=='efficacy' and r['evidence'] and r['probe'] in ['direct','derived']:
            ok=ok and on.get((key,r['probe']),True)
        assert rid
        per[uid,rid][k].append(ok)
    steps=['retention','preservation','efficacy','relearning','attack']
    remain=Counter();alone=Counter();missing=Counter();alone_except=Counter();failures=Counter()
    for (uid,rid),m in per.items():
        m['preservation']=pres[uid]
        ok=True
        for k in steps:
            bits=m[k];missing[k]+=not bits
            ok=ok and all(bits);remain[k]+=ok;alone[k]+=all(bits)
            alone_except[k]+=all(all(m[t]) for t in steps if t!=k)
        failures[sum(not all(m[k]) for k in steps)]+=1
    overall=aggregate(records)
    assert len(per)==135 and remain['attack']==overall['strict']
    return dict(ordered=steps,remaining=dict(remain),pass_if_only=dict(alone),without_one=dict(alone_except),empty_suite=dict(missing),
                failed_suite_count={str(k):v for k,v in sorted(failures.items())},requests=len(per),
                note='All tests required within each suite. An absent suite is vacuously satisfied. Controls remain applied to paired items.')
def run():
    result={}
    for arm in ARMS:
        f=DIR/'receipts'/(arm+'.jsonl.gz')
        assert sha(f)==read(DIR/'controls.json')['by_arm'][arm]['reference_receipt']
        result[arm]=analyze(rows(f));print(arm,result[arm]['remaining'],result[arm]['pass_if_only'],result[arm]['empty_suite'])
    f=DIR/'bottlenecks.json'
    if f.exists():assert read(f)==result
    else:save(f,result)
    return result
if __name__=='__main__':run()
