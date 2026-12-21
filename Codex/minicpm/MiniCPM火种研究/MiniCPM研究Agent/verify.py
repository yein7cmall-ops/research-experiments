"""Self-contained CPU audit of all archived decisions. No base weights needed."""
from agent.common import *
from collections import Counter
import io,contextlib,sys,subprocess
def check():
    if not __debug__:raise ValueError('Do not disable assertions')
    listing=ROOT/'SHA256SUMS.txt'
    if listing.exists():
        n=0
        for line in load(listing).splitlines():
            h,name=line.split('  ',1);p=(ROOT/name).resolve(strict=True)
            assert p.is_relative_to(ROOT) and sha(p)==h,name
            n+=1
        print('PASS file hashes',n)
    from challenge import make as primary
    from composition import make as followup
    from reader import VIEWS,inputs,DATA,make_question,decode,rename
    from features import DER,public,annotate
    from adapt import embed,decisions
    from live import trained
    from evaluate import run
    from cell_audit import audit
    from cell import CELL,sources,candidates
    import gate,opportunity,upstream_runner
    assert rows(DATA/'inputs/challenge.jsonl')==primary()[0] and rows(DATA/'labels/challenge.jsonl')==primary()[1]
    assert rows(SOURCE/'composition/inputs.jsonl')==followup()[0] and rows(SOURCE/'composition/labels.jsonl')==followup()[1]
    assert len({r['text'] for r in primary()[0]+followup()[0]})==320
    for part in ('calibration','development','transfer','regression'):
        stamp=read(DATA/'source.json')['splits'][part]
        assert stamp['hash']==sha(DATA/'inputs'/(part+'.jsonl')) and stamp['labels']==sha(DATA/'labels'/(part+'.jsonl'))
    assert sha(DATA/'templates.jsonl')==read(DATA/'source.json')['templates']
    expected=read(SOURCE/'expected.json');enc,clf=trained()
    for sp in ['development','transfer','regression','challenge']:
        q=inputs(sp)
        assert all(rename(rename(t['text']))==t['text'] for t in q)
        for f,views in [(OUT/sp,VIEWS),(DER/sp/'quoted',('quoted',))]:
            req={}
            for x in q:
                for view in views:
                    msgs=annotate(x['text']) if view=='quoted' else make_question(x['text'],view);req[digest(msgs)]=msgs
            h=read(f/'complete.json');cfg=read(f/'settings.json')
            assert sha(f/'settings.json')==h['settings'] and sha(f/'responses.jsonl.gz')==h['hash']
            assert set(req)=={r['id'] for r in rows(f/'responses.jsonl.gz')} and h['n']==len(req)
            assert digest(sorted(req.items()))==cfg['workload'] and cfg['model']['hashes']==expected
        x,l=embed(sp);pred=decisions([r['text'] for r in q],x,l,enc,clf)
        assert pred==[r['views'] for r in rows(DER/sp/'views.jsonl.gz')]
    print('PASS generated prompts, reference splits, typed classifier outputs, 192+128 paired items')
    with contextlib.redirect_stdout(io.StringIO()):
        v=run();cell=audit();original=upstream_runner.run();router=gate.run();opp=opportunity.analyze()
    print('PASS two searches, grouped intervals, versioned ledger, per-item gate, follow-up and upstream selector')
    assert v['adapt']['tests']['challenge']['by_method']['final']['exact']==104
    assert opp['adapt']['parts']['challenge']['summary']['unused']==38
    assert [original['summary']['50/'+m]['best_dev'] for m in ['random','cycle','selector']]==[5,11,19]
    assert not router['eligible'] and cell['historical']['shape_reachable']==14
    physical=sum(r['n'] for k,t in v['usage'].items() if k!='encoding' for r in t.values())
    assert physical==2526
    live=read(OUT/'live.json');assert live['selection']==sha(DER/'selection.json') and live['source']==sha(ROOT/'live.py')
    assert live['model']['hashes']==expected and live['actual_writes']==0
    assert live['usage']['commit_reject']==6 and live['usage']['model_calls']==12 and live['usage']['hits']==12
    for event in live['events']:
        assert event['old_rejected'] and event['after']==['STOP',[]] and event['renewal']>event['first_revision']
    print('PASS receipt of live MiniCPM integration, 6 revocations and 0 external writes')
    if '--refit' in sys.argv:
        from adapt import build
        from cell import fit,grid
        e,m,info=build()
        assert info==read(DER/'training.json')
        trained_pair=fit();sel=read(CELL/'choice.json')
        for sp in ['development','transfer','regression','challenge','composition']:
            sub=None if sp=='development' else {sel['main'],sel['character'],sel['mini']}
            out=candidates(sp,trained_pair,sub)
            assert out=={r['method']:r['predictions'] for r in rows(CELL/sp/'predictions.jsonl.gz')}
        print('PASS independent CPU refit from frozen hidden states')
    return True
if __name__=='__main__':check()
