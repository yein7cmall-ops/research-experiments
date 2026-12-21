"""Post-inference reader diagnostics. Gold values are only accessible to this evaluator."""
from .common import *
from .reader_jobs import jobs,TRACKS_R,ARMS
from .linker import unpack,load_public
from .score import compare
import string,unicodedata,re,statistics
from collections import Counter,defaultdict
P=OUT/'readers'
def norm(s):
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().split()).strip(string.punctuation+' “”—’‘「」。！？')
def assessment(answer,gold,obsolete):
    x=norm(answer);v=norm(gold)
    assert v
    return dict(exact=int(x==v),contains=int(bool(re.search(r'(?<!\w)'+re.escape(v)+r'(?!\w)',x))),
        stale=int(x in obsolete and x!=v),unknown=int(x=='unknown'),empty=int(not x))
def score(flavour):
    folder=P/flavour
    assert sha(folder/'responses.jsonl.gz')==read(folder/'complete.json')['hash']
    index=rows(P/'mapping.jsonl.gz')
    assert len(index)==3744
    predictions=rows(folder/'responses.jsonl.gz');pred={r['id']:r for r in predictions}
    assert len(pred)==len(predictions)==len({r['id'] for r in index})
    times={r['batch_id']:r['elapsed_ns'] for r in predictions}
    scores={};cases=[]
    for track in TRACKS_R:
        rowdata=[r for r in index if r['track']==track]
        keys={r['query_id']:r for r in rows(ST/f'key_{track}_test.jsonl')}
        ss,qs=load_public(track,'test')
        parsed={key:unpack(t)[2] for key,t,y,ts in ss}
        stats={};per_query=defaultdict(dict)
        for arm in ARMS:
            subset=[r for r in rowdata if r['arm']==arm]
            cnt=Counter()
            assert len(subset)==468
            for r in subset:
                q=r['query_id'];g=keys[q];x=pred[r['id']]
                stale={norm(parsed[i]) for i in set(g['fact_ids'])-set(g['current_ids'])}
                v=assessment(x['answer'],g['gold_value'],stale);cnt.update(v)
                cnt.update(n=1,input=x['tokens'],output=x['output'],capped=int(x['capped']))
                per_query[arm][q]=v;cases.append(dict(track=track,arm=arm,q=q,**v))
            stats[arm]=dict(cnt)
        # Pure relation parser, independent of any reader or answer key at inference.
        records=rows(OUT/'submission'/track/'main.jsonl')
        direct=sum(norm(parsed[r['ranking'][0]])==norm(keys[r['query_id']]['gold_value']) for r in records)
        diffs={a:compare([per_query['main'][q]['exact']-per_query[a][q]['exact'] for q in keys]) for a in ARMS[1:]}
        scores[track]=dict(arms=stats,delta_exact=diffs,parser_top1=direct)
        print(track,[(k,v['exact'],v['stale'],v['input'],v['output']) for k,v in stats.items()],flush=True)
    out=dict(flavour=flavour,by_track=scores,actual=dict(calls=len(predictions),batches=len(times),generation_seconds=sum(times.values())/1e9,
        inputs=sum(r['tokens'] for r in predictions),output=sum(r['output'] for r in predictions),peak_bytes=max(r['device_peak'] for r in predictions)))
    write_rows(folder/'judgments.jsonl.gz',cases);save(folder/'metrics.json',out);return out
if __name__=='__main__':score(sys.argv[1])
