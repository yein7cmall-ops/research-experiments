"""Secondary analyses, with no changes to the candidate weights."""
from pathlib import Path
from extract import ROOT,DATA_HASH,sha,get,stable,salt
from recall import clean,compile_session,matrix,rank,BASE,policy
from report_recall import collapse,interval,measure
from functools import lru_cache
import sys,json,hashlib,statistics,collections
def main(src,ext,root=ROOT):
    assert sha(src)==DATA_HASH
    ref=[json.loads(line) for line in ext.read_text('utf8').splitlines() if line.strip()]
    papr={z['question_id']:z for z in ref}
    assert len(papr)==len(ref)==500
    dataset=sorted([q for q in json.loads(src.read_text('utf8')) if not q['question_id'].endswith('_abs')],key=lambda q:salt(q['question_id']))
    sc=get(root/'recall_results.json');dev=get(root/'recall_dev_results.json')
    records={z['id']:z for z in dev+sc['test']}
    seen=set();supports=set();result={};census=[];w=policy()
    curves={};eligible=[];distinct=[];a_hits=collections.Counter()
    def hashed(pairs):
        return hashlib.sha256(json.dumps(pairs,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    for j,x in enumerate(dataset):
        qid=x['question_id'];z=records[qid]
        ids=x['haystack_session_ids'];gold=set(x['answer_session_ids'])
        sources=[clean(s) for s in x['haystack_sessions']];tags=[hashed(s) for s in sources]
        goldhash={tags[i] for i,sid in enumerate(ids) if sid in gold}
        if j<120:
            seen.update(tags);supports.update(goldhash)
        else:
            if not (goldhash&seen):eligible.append(z)
            if not (goldhash&supports):distinct.append(z)
        extrow=papr[qid];top=extrow['top20_session_ids']
        assert top[:5]==extrow['top5_session_ids']
        if not set(top)<=set(ids):a_hits['invalid_returned_ids']+=1
        best5=gold<=set(top[:5]);best20=gold<=set(top)
        own5=gold<=set(ids[k-1] for k in z['arms']['selected']['top5'])
        assert own5==(z['arms']['selected']['worst']<=5)
        row=dict(id=qid,k5=best5,k20=best20,eligible=j>=120 and not bool(goldhash&seen),kind=x['question_type'],own5=own5,
                 gold_size=len(gold),n=len(ids),phase='test' if j>=120 else 'development',
                 baseline5=z['arms']['base']['worst']<=5,own20=z['arms']['selected']['worst']<=20)
        if j>=120:
            # Control the number of distractors. Always retain the same support in the smaller conditions.
            docs=[compile_session(s) for s in sources]
            assert all(t==d[-1] for t,d in zip(tags,docs,strict=True))
            positive=[i for i,xid in enumerate(ids) if xid in gold]
            noise=sorted((i for i,xid in enumerate(ids) if xid not in gold),key=lambda i:salt(qid+'/'+tags[i]))
            c={}
            for n in (12,24,999):
                keep=sorted((positive+noise[:max(0,n-len(positive))]),key=lambda i:tags[i])
                A=matrix(x['question'],[docs[i] for i in keep])
                results=[rank(A,b) for b in (BASE,w)]
                c[str(n)]=dict(n=len(keep),base=gold<=set(ids[keep[i]] for i in results[0][:5]),
                         selected=gold<=set(ids[keep[i]] for i in results[1][:5]))
            assert c['999']['selected']==own5 and c['999']['base']==row['baseline5']
            row['curve']=c
        census.append(row)
        if (j+1)%100==0:print(j+1,'cases checked')
    def summary(rows):
        return dict(n=len(rows),k5=sum(d['k5'] for d in rows),k20=sum(d['k20'] for d in rows),
          own5=sum(d['own5'] for d in rows),own20=sum(d['own20'] for d in rows),ours_only=sum(d['own5'] and not d['k5'] for d in rows),
          papr_only=sum(not d['own5'] and d['k5'] for d in rows),both_wrong=sum(not d['own5'] and not d['k5'] for d in rows))
    for n in ('12','24','999'):
        zz=[r['curve'][n] for r in census[120:]]
        curves[n]=dict(mean=round(statistics.mean(d['n'] for d in zz),1),base=sum(d['base'] for d in zz),selected=sum(d['selected'] for d in zz))
    details=dict(external=sha(ext),extra=a_hits,same_test=summary(census[120:]),all=summary(census),
        unseen=collapse(eligible),unseen_delta=interval(eligible),distinct_gold=collapse(distinct),curves=curves,
        kinds={k:summary([r for r in census[120:] if r['kind']==k]) for k in sorted({r['kind'] for r in census})})
    print(details['all'],details['same_test'],details['unseen_delta'],details['curves'],details['extra'])
    stable(root/'overlap.json',dict(**details,rows=census))
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]) if len(sys.argv)>3 else ROOT)
