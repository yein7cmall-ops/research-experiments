"""Recompute the public counts and exercise SQLite without loading a model or using a network."""
from __future__ import annotations
from pathlib import Path
import sys,collections,json,hashlib,statistics,gzip,math,io,contextlib,unittest
from extract import ROOT,sha,stable,get,load
def integrity():
    manifest=ROOT/'SHA256SUMS.json'
    if manifest.is_file():
        listed=get(manifest)
        for n,d in listed.items():
            p=(ROOT/n).resolve()
            assert ROOT in p.parents and p.is_file() and sha(p)==d,n
        print('文件核验通过',len(listed))
    else:print('源码模式，不检查分发压缩包清单。')
def agg_q():
    from qa_score import aggregate
    qa=get(ROOT/'qa2_results.json');orig=get(ROOT/'qa_results.json');old={x['id']:x for x in orig['rows']}
    rows=qa['rows'];assert len(rows)==len(old)==380
    assert all(all(x['scores'][k]==v for k,v in old[x['id']]['scores'].items()) for x in rows)
    for k,part in [('all',[x for x in rows if not x['absent']]),('short',[x for x in rows if x['short']]),('absent',[x for x in rows if x['absent']])]:
        for arm,totals in qa[k].items():assert aggregate(part,arm)==totals,(arm,k)
    for k,arms in qa['by_kind'].items():
        part=[x for x in rows if not x['absent'] and x['kind']==k]
        for arm,v in arms.items():assert aggregate(part,arm)==v
    assert [qa['all'][k]['exact'] for k in ['base','selected','hybrid','focused','oracle']]==[94,94,93,101,118]
    from semantic_score import main
    with contextlib.redirect_stdout(io.StringIO()):main()
    print('问答摘要、逐题分数和 100 题语义抽查通过。未重新生成自由文本。')
def reference():
    ext=get(ROOT/'overlap.json');own=get(ROOT/'dense_results.json')
    for subset,rows in [('all',ext['rows']),('same_test',ext['rows'][120:])]:
        a=ext[subset]
        for k in ('k5','k20','own5','own20'):
            assert sum(x[k] for x in rows)==a[k]
    ix={r['id']:r for r in ext['rows']};assert len(ix)==470
    assert sum(v['k5'] for v in ix.values())==460
    assert len(own['rows'])==470
    active=own['rows'][120:]
    assert all(k['id']==r['id'] for k,r in zip(active,ext['rows'][120:],strict=True))
    plans=get(ROOT/'stress_results.json');assert len(plans['rows'])==350
    for depth,measures in plans['overall'].items():
        for m,v in measures.items():
            last=[r['depth'][depth][m] for r in plans['rows']]
            assert v['k5']==sum(w<=5 for w in last) and v['k20']==sum(w<=20 for w in last)
    receipts=get(ROOT/'external_qa.json')
    results=receipts['receipts'];assert len(results)==500
    assert [sum(d['judgments'][i] for d in results.values()) for i in (0,1)]==[492,493]
    assert {k for k,d in results.items() if d['judgments'][0]!=d['judgments'][1]}==set(receipts['differ'])
    print('外部对照与压力曲线计数通过。按原始数据编号重算见说明。')
def main():
    if not __debug__:raise RuntimeError('请不要使用 -O。断言是本复核的一部分。')
    integrity()
    import old_score,report_recall,learn_write,report_write,special_run,v2_run,dense_report,stress2_report,reask_report
    with contextlib.redirect_stdout(io.StringIO()):
        old=old_score.compute()
        assert old['stats']['full']['ok']==163 and old['stats']['bridge']['ok']==161
        reask_report.report()
        for name in ('ranking_lock.json','write_freeze.json','special_lock.json','v2_lock.json'):
            for k,h in get(ROOT/name).items():assert sha(ROOT/k)==h
        learned=learn_write.learn([learn_write.replay(r) for r in load(ROOT/'write_training.json.gz')])
        assert json.loads(json.dumps(learned))==get(ROOT/'write_policy.json')
    print('旧卷 163/192、实际桥接 161/192、复读 168/192 及候选规则重算通过。')
    with contextlib.redirect_stdout(io.StringIO()):
        report_write.main()
        special_run.grade();v2_run.grade()
        from freeze_special import regression
        from v2_fit import regress
        assert regression()==get(ROOT/'special_dev.json')
        assert regress()==get(ROOT/'v2_dev.json')
    print('SQLite 回放五批新数据，含 226 题助手答卷和 56 题复核预算。')
    with contextlib.redirect_stdout(io.StringIO()):
        report_recall.main();dense_report.main();stress2_report.main()
    reference();agg_q()
    print('候选集复核通过，检索 300 / 310 / 325，分母 350。')
    if '--search' in sys.argv:
        import learn,dense_fit,stress2_fit
        with contextlib.redirect_stdout(io.StringIO()):
            learn.fit();dense_fit.fit();stress2_fit.main()
        print('复跑三轮检索选型，结果与冻结策略完全一致。')
    from station import demo,replay_saved,summarize
    assert demo()['after']=='ASK' and summarize(replay_saved())['patched']['bad']==35
    if '--tests' in sys.argv:
        import test_memory,test_lab
        suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in [test_memory,test_lab])
        result=unittest.TextTestRunner(verbosity=1).run(suite)
        if not result.wasSuccessful() or result.skipped:raise RuntimeError('有测试没有通过')
    print('全部指定检查通过。')
if __name__=='__main__':main()
