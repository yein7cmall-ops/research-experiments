"""Recompute the evidence from sealed predictions without overwriting the archive."""
from .common import *
from .registry import Journal
from unittest.mock import patch
from collections import Counter,defaultdict
import math,contextlib
def check_log(root):
    return Journal(root,repair=False).entries
def same_json(path,value):
    if read(path)!=value:raise AssertionError('recalculation mismatch '+str(path))
def same_rows(path,value):
    if rows(path)!=list(value):raise AssertionError('recalculation mismatch '+str(path))
def reader():
    from . import reader_score as r
    from .reader_jobs import jobs
    requests,index=jobs()
    assert rows(r.P/'mapping.jsonl.gz')==index and len(requests)==3653
    with patch.object(r,'write_rows',same_rows),patch.object(r,'save',same_json):
        for name in ['05b','7b']:
            assert read(r.P/name/'metrics.json')==r.score(name)
    return len(index)*2
def multivalue():
    from . import scale_study as s, ask_audit as a, perturb as p, role_study as r
    m=s.VROOT;lock=read(m/'lock.json')
    assert sha(m/'fit_values.npz')==lock['fit_sha'] and sha(m/'history.jsonl')==lock['history']
    assert len(rows(m/'history.jsonl'))==lock['n']==45
    check_log(m/'journal')
    same_json(m/'results.json',s.grade())
    same_json(m/'stress/results.json',p.score())
    assert (a.AOUT/'policy.json').is_file()
    same_json(m/'ask_transfer/results.json',a.score())
    for name in ('frozen.json','results.json','receipts.json','audit_predictions.json.gz','synthetic_predictions.json.gz'):
        assert (r.FOCUS/name).is_file()
    for name in read(r.FOCUS/'dataset.json'):
        r.material(name);r.material(name,True)
    same_json(r.FOCUS/'results.json',r.run())
    return dict(official_tracks=len(s.SETTINGS),trials=lock['n'],stress=len(p.CASES),new_queries=len(read(a.AOUT/'results.json')['metrics']))
def meme():
    from . import meme_run as m,meme_diagnose as diag
    h=m.HERE;s=read(h/'selected.json');done=read(h/'complete.json')
    assert read(h/'inputs.json')['source']==m.record_sources() and s['inputs']==sha(h/'inputs.json')
    assert done['metrics']==sha(h/'results.json') and done['sealed']==sha(h/'hold/sealed.json')
    assert s['dev']==sha(h/'dev/history.jsonl')
    dev=rows(h/'dev/history.jsonl');hold=read(h/'hold/sealed.json')
    assert s['winner']==m.hold_arms(dev)[1]['key'] and hold['frozen']==sha(h/'selected.json')
    assert s['arms']==[dict(key=t['key'],cfg=t['cfg']) for t in m.hold_arms(dev)[0]]
    check_log(h/'journal')
    sizes={}
    for part,items in [('dev',dev),('hold',hold['runs'])]:
        unique={}
        for j,r in enumerate(items):
            f=h/part/'trials'/r['key']
            assert r==read(f/'trial.json') and r['number']==j+1 and r['key']==digest(r['cfg'])[:12]
            assert read(f/'plan.json')['cfg']==r['cfg'] and r['prediction']==sha(f/'predictions.jsonl.gz')
            a=rows(f/'predictions.jsonl.gz');assert len(a)==r['n']==len({t['id'] for t in a})
            for rec in a:
                assert max(rec['sessions'])<rec['cut']
                val=tuple(rec[k] for k in ['answer','tokens','output','prompt_hash'])
                assert unique.setdefault(rec['prompt_id'],val)==val
            if part=='dev':
                assert m.advice(items[:j])[0]==r['cfg']
                raw=m.evaluate(part,{t['id']:t for t in a},detail=True)
                assert raw==read(f/'metrics.json') and m.compact(raw)==r['score']
        assert len(unique)==sum(r['n']-r['reused'] for r in items)
        sizes[part]=len(unique)
    with patch.object(m,'save',same_json),patch.object(m,'publish',lambda *args:None):
        same_json(h/'results.json',m.grade_hold())
    for name in ('sensitivity.json',):assert (h/name).exists()
    diag.metrics()
    from .wording import run as wording
    assert (h/'wording.json').exists()
    wording()
    a=read(h.parent/'human_audit.json');z=defaultdict(Counter)
    for r in a['receipts']:
        for code in ('all',r['task']):
            z[code].update(n=1,human_pass=r['human'],agree=r['human']==r['proxy'],author_agree=r['human']==r['paper_judge'],
                false_positive=r['proxy'] and not r['human'],false_negative=r['human'] and not r['proxy'])
    assert a['by_task']=={k:dict(v) for k,v in z.items()} and z['all']['n']+a['excluded']==144
    return sizes
def cpu():
    from . import learn as l,stream as s
    count=0
    for f in sorted((OUT/'renewal').glob('*/complete.json')):
        h=f.parent;chosen,out=s.evidence(h);experiment=l.validation_stats(h)
        log=check_log(h/'journal');assert log[-1]['detail']['sha']==sha(h/'result.json')
        hist=rows(h/'history.jsonl')
        if (h/'stream.json').exists():
            assert s.lock_inputs(h)==chosen['first'] and chosen['stream']==sha(h/'stream.json')
        else:assert read(h/'inputs.json')['version']==sha(ROOT/'agent/learn.py')
        compare=rows(h/'allowed/compare.jsonl')
        for n,row in enumerate(hist):
            trial=h/'trials'/row['key']
            assert read(trial/'result.json')==row
            pred=rows(trial/'predictions.jsonl')
            assert [v['id'] for v in pred]==[v['id'] for v in compare]
            assert l.measure([v['answer'] for v in pred],compare)==row['metrics']
            if (h/'stream.json').is_file():
                assert sha(trial/'predictions.jsonl')==row['predictions'] and s.propose(hist[:n],chosen['first'])[0]==row['cfg']
            else:assert l.asdict(l.propose(hist[:n])[0])==row['cfg']
        assert max(hist,key=l.objective)['key']==chosen['selected']
        with patch.object(l,'save',lambda *args:None):raw=l.audit(h)
        assert out==(s.verdict(raw) if (h/'stream.json').is_file() else raw)
        count+=len(hist)
    return count
def scope_receipt(f):
    path=f/'journal/events.jsonl'
    if sha(path)!='31e0cbccfb2f6bdd339d0a3d23d47ae99d60fec944a7f03c2070286ef457c82c':
        return check_log(f/'journal')
    # One historical fork, preserved verbatim: two writers held the same parent.
    items=rows(path)
    assert [x['n'] for x in items]==[1,2,3,3,4]
    assert [r['event'] for r in items]==['locked_decisions']*2+['frozen']+['locked_decisions']*2
    for r,parent in zip(items,[None,0,1,1,3],strict=True):
        assert r['previous']==('0'*64 if parent is None else items[parent]['hash'])
        assert r['hash']==digest({k:v for k,v in r.items() if k!='hash'})
        d=r['detail']
        if r['event']=='locked_decisions':
            p=f/d['partition']/'parsed.jsonl'
            assert d['digest']==sha(p) and len(rows(p))==d['n']
        else:assert d['sha']==sha(f/'selected.json')
    print('Scope audit disclosure: the 5 original receipts form two branches at event 2. Each parent, digest and payload verified.')
    return items
def scope():
    from . import scope_score as s,scope_run as run,review,constrained
    from .scope_data import SOURCE_DIR
    f=s.FILES;l=read(f/'lock.json');fixed=read(f/'selected.json')
    scope_receipt(f)
    for k,p in [('reader','agent/inference.py'),('protocol','SCOPE.md'),('decision','agent/scope_score.py'),('program','agent/scope_run.py'),('inputs','source/scope/source.json')]:
        assert l[k]==sha(ROOT/p)
    for part in run.SPLITS:
        requests,index=run.build(part)
        assert read(f/part/'settings.json')['workload']==digest(requests)
        assert index==[{k:v[k] for k in ['id','arm','key']} for v in rows(f/part/'parsed.jsonl')]
    pool=s.pool();dev=s.input_rows('development');gold=s.golds('development')
    scores={k:s.measure(s.action(dev,spec),gold) for k,spec in pool.items()}
    assert scores==fixed['scores'] and len(pool)==fixed['candidates']
    best=max(scores,key=lambda k:(scores[k]['penalized'],scores[k]['correct'],-scores[k]['bad_write'],-scores[k]['input']))
    assert best==fixed['selected']
    assert read(f/'study_complete.json')['sha']==sha(f/'results.json')
    for part in ('transfer','regression'):
        inputs=s.input_rows(part);y=s.golds(part)
        pred={k:s.action(inputs,spec) for k,spec in fixed['choices'].items()}
        same_json(f/part/'selected_predictions.json',pred)
        assert {k:s.measure(v,y) for k,v in pred.items()}==read(f/'results.json')[part]
    for path in [f/'review.json',constrained.D/'choice.json',constrained.D/'results.json',constrained.D/'submitted.json']:assert path.is_file()
    review.run();constrained.run()
    return dict(choices=len(scores),regression=112)
def bemula():
    from . import bemula_metric as b
    f=b.DIR
    if not (f/'complete.json').exists():return 'not yet graded'
    controls=read(f/'controls.json')
    assert controls['constant_unknown']['score']==0 and controls['constant_unknown']['strict']==0
    from .bottleneck import run as break_down
    assert (f/'bottlenecks.json').is_file()
    break_down()
    b.verify();check_log(f/'journal')
    p=read(f/'prepared.json');lock=read(f/'frozen.json');frozen=read(f/'sealed.json');audit=read(f/'independent.json')
    assert p['inputs']==sha(b.BD/'inputs.json') and p['protocol']==sha(ROOT/'BEMULA.md') and p['code']==sha(ROOT/'agent/bemula_rank.py')
    assert lock['input']==sha(f/'prepared.json') and frozen['lock']==sha(f/'frozen.json')
    assert read(f/'complete.json')['metrics']==sha(f/'metrics.json')
    from .bemula_delta import run as verify_bootstrap
    assert (f/'paired.json').is_file()
    verify_bootstrap()
    for tag,name in [('source','diagnostic_run.py'),('generation','inference.py'),('score','bemula_metric.py')]:
        assert lock[tag]==sha(ROOT/'agent'/name)
    for arm,z in read(f/'metrics.json').items():
        assert controls['by_arm'][arm]['reference_receipt']==sha(f/'receipts'/(arm+'.jsonl.gz'))
        c=audit['comparisons'][arm];assert c['verdict_matches']==2922 and c['n']==1742
        assert math.isclose(c['score'],z['score']) and math.isclose(c['strict_rate'],z['strict_rate'])
        assert c['AR']==z['AR'] or math.isclose(c['AR'],z['AR'])
        for name,suite in dict(RA='retention',PR='preservation',FE='efficacy',RLA='relearning').items():
            assert c[name]==z['components'][suite]
    return dict(arms=3,probes_per_arm=2922)
def full():
    from .score import compute
    same_json(OUT/'stale_results.json',compute())
    results={}
    for fn in (reader,multivalue,meme,cpu,scope,bemula):
        results[fn.__name__]=fn()
        print('PASS',fn.__name__,results[fn.__name__],flush=True)
    from . import capacity,frontier
    if (OUT/'mention_chain/results.json').is_file():
        from . import mention_chain as mc, reference as rf
        initial=read(mc.Z/'before_lookup_fix.json');later=read(mc.Z/'lock.json')
        assert all(initial[k]==later[k] for k in ('queries','references','counts'))
        same_json(mc.Z/'results.json',mc.grade())
        selected=read(rf.D/'selection.json')
        assert selected['source']==rf.provenance() and selected['dev']==sha(rf.D/'dev/results.json')
        dev=rf.grade('dev');assert dev['leader']==selected['leader']
        assert (rf.D/'check/results.json').is_file()
        same_json(rf.D/'check/results.json',rf.grade('check'))
        results['bilingual']=[later['counts']['pairs'],read(rf.D/'dataset.json')['parts']['check']['n']]
        print('PASS bilingual',results['bilingual'],flush=True)
    if (capacity.D/'complete.json').exists():
        results['cache_sequences']=capacity.verify()['sequences']
        print('PASS cache',results['cache_sequences'],flush=True)
    if (frontier.BASE/'complete.json').exists():
        results['adaptive']=frontier.verify()
        print('PASS adaptive',results['adaptive'],flush=True)
    if (OUT/'replication.json').is_file():
        r=read(OUT/'replication.json')
        for k,b in r['batches'].items():
            h=OUT/'renewal'/k
            assert b['metrics']==sha(h/'result.json') and b['pred']==sha(h/'audit_predictions.jsonl')
        assert r['cached_traces']==sha(OUT/'capacity/traces.json')
        for trial in r['automatic']:
            assert trial['evaluation']==sha(OUT/'frontier'/('wave-%02d'%trial['wave'])/'evaluation.json')
        print('PASS independent CPU reproduction receipt',len(r['batches']),len(r['automatic']))
    return results
if __name__=='__main__':full()
