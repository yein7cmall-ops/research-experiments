"""Only stage that opens sealed test-key JSONL files for StaleBench."""
from .common import *
from .frozen import F,S,validate
from .retrieve_dev import score_one,FIELDS,TRACKS
from .registry import Journal,monitor,publish,brief
from collections import Counter
import subprocess,numpy as np,math,statistics
def compare(diffs):
    assert len(diffs)==468
    v=np.array(diffs,dtype=np.int8);rng=np.random.default_rng(601201)
    parts=[v[rng.integers(0,len(v),size=(500,len(v)))].mean(axis=1) for _ in range(20)]
    hi=np.quantile(np.concatenate(parts),[.025,.975])
    return dict(delta=float(v.mean()),ci=hi.tolist(),wins=int(sum(v==1)),losses=int(sum(v==-1)))
def grade(track,paths):
    keys=ST/f'key_{track}_test.jsonl'
    pinned={r['path']:r['hash'] for r in read(ST.parent/'pinned.json')['files']}
    for name in [keys.name,f'statements_{track}_test.jsonl',f'queries_{track}_test.jsonl']:
        if sha(ST/name)!=pinned['release/'+name]:raise RuntimeError('release changed')
    items={r['id']:r['text'] for r in rows(ST/f'statements_{track}_test.jsonl')}
    targets={r['query_id']:(set(r['fact_ids']),set(r['current_ids'])) for r in rows(keys)}
    qids=list(targets);assert len(qids)==468
    metrics={};reference={};timing=read(S/track/'timing.json')
    for method,h in paths.items():
        f=S/track/(method+'.jsonl')
        assert sha(f)==h
        raw=rows(f);pred={r['query_id']:r['ranking'] for r in raw}
        if len(raw)!=468 or pred.keys()!=targets.keys():raise ValueError('one ranking per question')
        assert all(len(v)==len(set(v))<=5 and all(x in items for x in v) for v in pred.values())
        if not method.startswith('public_'):assert all(len(v)==5 for v in pred.values())
        matches=[score_one(pred[q],*targets[q],5) for q in qids]
        counts={m:int(sum(x[m] for x in matches)) for m in FIELDS}
        scores={k:v/468 for k,v in counts.items()}
        assert sum(counts[k] for k in FIELDS[:3])==468
        # Check the unmodified public CLI, in addition to the per-query scorer.
        proc=subprocess.run([sys.executable,'-B',str(ST/'evaluate.py'),'--key',str(keys),'--submission',str(f),'--k','5'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env={**os.environ,'PYTHONUTF8':'1'})
        if proc.returncode:raise RuntimeError(proc.stderr.decode('utf8','replace')[-1000:])
        cli=json.loads(proc.stdout);assert cli==dict(n_queries=468,**scores)
        if method.startswith('public_'):
            paper=read(ST/'manifest.json')['trivial_baselines'].get(track,{}).get(method[len('public_'):])
            if paper:assert all(math.isclose(paper[k],scores[k]) for k in FIELDS)
        reference[method]=matches
        metrics[method]=dict(scores=scores,counts=counts,short=sum(len(v)<5 for v in pred.values()),slots=len(items),
                mean_text_chars=statistics.mean(sum(len(items[i]) for i in rr) for rr in pred.values()))
    diffs={}
    for k,z in reference.items():
        if k=='main':continue
        diffs[k]={m:compare([int(x[m]-y[m]) for x,y in zip(reference['main'],z)]) for m in ['current@1','contamination@5','current@5']}
    assert diffs['no_suppression']['current@1']['wins']==diffs['no_suppression']['current@1']['losses']==0
    return dict(metrics=metrics,diffs=diffs,timing=timing)
def render(data):
    body=['| 配置 | 当前版本排第一 | 旧版本排第一 | 未命中 | 当前版本在前五 | 前五新旧并存 | 保留记录 |',
          '|---|---:|---:|---:|---:|---:|---:|']
    for track in TRACKS:
        m=data[track]['metrics']['main']
        body.append('| '+track+' | '+' | '.join(f"{m['counts'][k]}/468" for k in FIELDS)+f" | {m['slots']:,} |")
    return '\n'.join(body)
def compute():
    validate();frozen=read(F/'predictions.json');assert frozen['sealed']==sha(F/'policy.json')
    data={}
    for k in TRACKS:
        data[k]=grade(k,frozen['hashes'][k])
        print(k,data[k]['metrics']['main']['counts'],flush=True)
    return data
def run():
    with single_lock(OUT/'controller.lock'):
        f=OUT/'stale_results.json'
        if f.exists():
            assert read(f)==compute();print('reproduced');return
        result=compute();save(f,result)
        Journal().add('external_scored',sealed=sha(F/'policy.json'),predictions=sha(F/'predictions.json'),scores=sha(f))
        monitor(OUT,dict(phase='stale_complete',pid=os.getpid()))
        publish(OUT,brief('持续研究 · StaleBench 一次性测试','原版评分器已核验。这里只评价英文时间序列中检索出的证据。多个配置共用同一批 468 道问题。',render(result)))
if __name__=='__main__':run()

