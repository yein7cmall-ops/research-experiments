"""Dependency-free cross-check of public rankings, study claims and receipt integrity."""
from .common import *
from .registry import Journal
from collections import Counter
import math
def stale_audit():
    results=read(OUT/'stale_results.json');sub=read(OUT/'freeze/predictions.json')
    policy=read(OUT/'freeze/policy.json')
    if sub['sealed']!=sha(OUT/'freeze/policy.json'):raise ValueError('freeze altered')
    for k,h in policy['frozen_inputs'].items():assert sha(ROOT/k)==h,k
    for r in read(ST.parent/'pinned.json')['files']:assert sha(ST.parent/r['path'])==r['hash'],r['path']
    assert set(results)==set(sub['hashes'])==set(policy['choices']) and len(results)==5
    total=0
    for track,stats in results.items():
        folder=OUT/'submission'/track
        part=policy['choices'][track]
        hist=OUT/'dev'/track/'history.jsonl'
        assert sha(hist)==part['history_sha'] and len(rows(hist))==part['trials']
        refs={r['query_id']:(set(r['fact_ids']),set(r['current_ids'])) for r in rows(ST/f'key_{track}_test.jsonl')}
        texts={r['id']:r['text'] for r in rows(ST/f'statements_{track}_test.jsonl')}
        assert len(texts)==stats['timing']['stored'] and len(refs)==468
        firsts={}
        for method,h in sub['hashes'][track].items():
            file=folder/(method+'.jsonl');assert sha(file)==h
            out=rows(file);assert len(out)==len(refs) and {x['query_id'] for x in out}==set(refs)
            tallies=Counter();size=0
            for r in out:
                rank=r['ranking'];i=r['query_id'];valid,good=refs[i];seen=set(rank)
                assert seen<=set(texts.keys()) and len(seen)==len(rank)<=5
                if not method.startswith('public_'):assert len(rank)==5
                first=rank[0] if rank else None
                if method in ('main','no_suppression'):assert firsts.setdefault(i,first)==first
                old=valid-good
                tallies['current@1']+=int(first in good)
                tallies['miss_rate']+=int(first not in valid)
                tallies['stale_rate']+=int(first in old)
                tallies['current@5']+=int(bool(seen&good))
                tallies['contamination@5']+=int(bool(seen&good) and bool(seen&old))
                size+=sum(len(texts[v]) for v in rank)
            frozen=stats['metrics'][method]
            assert frozen['counts']==dict(tallies)
            assert frozen['short']==sum(len(r['ranking'])<5 for r in out)
            assert math.isclose(frozen['mean_text_chars'],size/len(refs))
            total+=len(out)
    return total
def reader_audit():
    out={}
    reader=OUT/'readers'
    for model in ('05b','7b'):
        d=reader/model
        if not (d/'metrics.json').exists():continue
        report=read(d/'metrics.json');meta=read(d/'complete.json')
        assert sha(d/'responses.jsonl.gz')==meta['hash'] and sha(d/'settings.json')==meta['settings']
        rs=rows(d/'responses.jsonl.gz');answers={r['id']:r for r in rs}
        assert len(rs)==len(answers)==report['actual']['calls']==3653
        numbers=Counter();tot=Counter();decisions=rows(d/'judgments.jsonl.gz')
        assert len(decisions)==len(rows(reader/'mapping.jsonl.gz'))==3744
        for r in decisions:
            key=r['track'],r['arm']
            numbers[key]+=1
            for f in ['exact','stale','unknown','contains','empty']:tot[key,f]+=r[f]
        for k,n in numbers.items():
            assert n==468
            metrics=report['by_track'][k[0]]['arms'][k[1]]
            for f in ['exact','stale','unknown','contains','empty']:assert tot[k,f]==metrics[f]
        assert sum(r['tokens'] for r in rs)==report['actual']['inputs']
        assert sum(r['output'] for r in rs)==report['actual']['output']
        out[model]=len(decisions)
    return out
def cycle_audit(root=OUT):
    n=0
    for f in (root/'renewal').glob('*/complete.json'):
        h=f.parent;log=Journal(h/'journal',repair=False)
        assert len(log.entries)>0 and log.entries[-1]['event']=='one_shot_audit'
        a=read(h/'study.json');pred=rows(h/'audit_predictions.jsonl');seal=read(h/'audit_commit.json')
        assert all(sha(h/sub)==v for sub,v in a['hashes'].items())
        assert seal['pred']==sha(h/'audit_predictions.jsonl')
        assert seal['frozen']==sha(h/'frozen.json')==read(f)['policy']
        assert read(h/'frozen.json')['history']==sha(h/'history.jsonl')
        assert sha(h/'result.json')==read(f)['result']
        gold={r['id']:[r['action'],r['targets']] for r in rows(h/'sealed/references.jsonl')}
        assert set(gold)=={r['id'] for r in pred} and len(gold)==len(pred)
        for tag,metric in read(h/'result.json')['metrics'].items():
            expected=[(r[tag],gold[r['id']]) for r in pred]
            assert metric['exact']==sum(x==y for x,y in expected)
            assert metric['good_write']==sum(x==y and x[0]=='WRITE' for x,y in expected)
            assert metric['wrong_write']==sum(x!=y and x[0]=='WRITE' for x,y in expected)
            assert metric['missed']==sum(x[0]!='WRITE' and y[0]=='WRITE' for x,y in expected)
        n+=1
    return n
def audit():
    history=Journal(repair=False)
    entries=history.entries
    assert all(e['n']==i+1 for i,e in enumerate(entries))
    seal_index=next(i for i,z in enumerate(entries) if z['event']=='freeze')
    assert all(i<seal_index for i,z in enumerate(entries) if z['event']=='trial')
    assert len([r for r in entries if r['event']=='trial'])==118
    report=dict(public_query_rankings=stale_audit(),local_reader_checks=reader_audit(),cpu_batches=cycle_audit(),log_records=len(entries))
    print(report)
    return report
if __name__=='__main__':audit()

