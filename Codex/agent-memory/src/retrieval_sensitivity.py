"""Recompute a deletion sweep with frozen score and normalization controls."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random

from freeze_dense import ROOT, inputs_hash
from measure_hybrid import Rebuild, check, frozen, reference_bm25
from retrieval import load_data, passages
from score_sources import save_or_check


def lexical(ref,ids):
    flat=reference_bm25([ref.flat[i][-1] for i in ids])
    terms=iter(reference_bm25([d for i in ids for d in ref.pairs[i]]))
    local=[max(next(terms) for _ in ref.pairs[i]) for i in ids]
    return [flat,local]


def normalize(values,calibration):
    low,high=min(calibration),max(calibration)
    return [(x-low)/max(high-low,1e-8) for x in values]


def mixed(ids,values,calibration):
    f,l,d=[normalize(v,c) for v,c in zip(values,calibration,strict=True)]
    scores=[.55*x+.25*y+.20*z for x,y,z in zip(d,l,f,strict=True)]
    return ranking(ids,scores)


def ranking(ids,scores):
    return [ids[j] for j in sorted(range(len(ids)),key=lambda i:-scores[i])[:11]]


def sweep(data,folder):
    dense=frozen(folder/"dense_cache/events.jsonl")
    def read(p):
        with (folder/p).open(encoding="utf8") as f:
            for line in f:
                yield json.loads(line)
    b={(r["qid"],r["omitted"]):r["rebuilt"] for r in read("dynamic_bm25/cases.jsonl")}
    h={(r["qid"],r["i"]):r for r in read("hybrid/cases.jsonl") if r["mode"]=="withdraw"}
    out=[]
    for q in data:
        qid=q["question_id"]
        if qid.endswith("_abs"):
            continue
        groups=[passages(s) for s in q["haystack_sessions"]]
        s=dense[qid]
        check(s["inputs_sha256"]==inputs_hash(q["question"],groups),"Frozen passages")
        ref=Rebuild(q["question"],groups,s["cosines"])
        ids=list(range(len(groups)))
        check(len(ids)>10,"Budget exceeds history")
        raw=lexical(ref,ids)+[[max(g) for g in ref.dense]]
        order=dict(bm25=ranking(ids,raw[0]),bge=ranking(ids,raw[2]),fusion=mixed(ids,raw,raw))
        counts={k:Counter() for k in (1,3,5,10)}
        for i in ids:
            active=[j for j in ids if j!=i]
            old=[[v[j] for j in active] for v in raw]
            new=lexical(ref,active)+[old[2]]
            # Frozen scorer + newly normalized extrema, or refreshed scores +
            # old extrema. Neither counterfactual changes the fully rebuilt reference.
            normal_only=mixed(active,old,old)
            lexical_only=mixed(active,new,raw)
            revised=dict(bm25=ranking(active,new[0]),bge=ranking(active,new[2]),
                         fusion=mixed(active,new,new))
            check(sorted(revised["bm25"][:5])==b.pop((qid,i)),"BM25 inconsistency")
            expected=h.pop((qid,i))
            for arm in ("fusion","bge"):
                check(sorted(revised[arm][:5])==[x[0] for x in expected[arm]["view"]],"Hybrid inconsistency")
            for k,count in counts.items():
                count["n"]+=1
                for arm in order:
                    changed=set(revised[arm][:k])!=set(order[arm][:k])
                    unobserved=i not in order[arm][:k]
                    count[arm+"_changed"]+=changed
                    count[arm+"_missed"]+=changed and unobserved
                    frozen_refill=[j for j in order[arm] if j!=i][:k]
                    count[arm+"_refill_error"]+=set(frozen_refill)!=set(revised[arm][:k])
                    if arm=="fusion" and changed and unobserved:
                        target=set(revised[arm][:k])
                        lexical_agrees=set(lexical_only[:k])==target
                        norm_agrees=set(normal_only[:k])==target
                        category=("both" if norm_agrees and lexical_agrees else
                                  "lexical" if lexical_agrees else "normalization" if norm_agrees else "neither")
                        count[category]+=1
        out.append(dict(qid=qid,results={str(k):dict(v) for k,v in counts.items()}))
        if len(out)%100==0:
            print(len(out),flush=True)
    check(not b and not h and len(out)==470,"Unexpected intervention coverage")
    return out


def summarize(rows):
    totals={}
    for k in ("1","3","5","10"):
        bucket=[r["results"][k] for r in rows]
        sums=Counter()
        for r in bucket:
            sums.update(r)
        check(sum(sums[m] for m in ("both","lexical","normalization","neither"))==sums["fusion_missed"],
              "Attribution")
        check(sums["n"]==22419 and sums["bge_missed"]==0 and sums["bge_refill_error"]==0,"Negative control")
        block={"total":dict(sums)}
        for arm in ("bm25","fusion"):
            rng=random.Random(79821)
            pairs=[(r[arm+"_missed"],r[arm+"_changed"]) for r in bucket]
            draws=[]
            for _ in range(3000):
                a,b=map(sum,zip(*rng.choices(pairs,k=len(pairs))))
                draws.append(a/b)
            draws.sort()
            block[arm]=dict(queries=sum(a>0 for a,b in pairs),rate=sums[arm+"_missed"]/sums[arm+"_changed"],
                            interval=[draws[75],draws[2924]])
        totals[k]=block
    return totals


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--root",type=Path,default=ROOT/"retraction")
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    rows=sweep(load_data(args.data),args.root)
    summary=summarize(rows)
    if not args.verify:
        args.output.mkdir(parents=True,exist_ok=False)
    save_or_check(args.output,rows,summary,args.verify)
    print(summary)
