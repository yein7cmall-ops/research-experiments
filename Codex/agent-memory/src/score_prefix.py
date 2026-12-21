"""Replay the paired decoder protocol and reconcile token-by-token forward costs."""
import argparse
from collections import defaultdict
from pathlib import Path
import json
import random
from statistics import median

from prefix_reuse import (ARMS, LIMIT, SEED, common, digest, fingerprint, keep_count, load_data,
                          load_events, order, tokenize, DATA_SHA, check)
from read_public import normalized
from score_sources import save_or_check


def interval(rows,baseline,arm,field):
    buckets=defaultdict(lambda:[0,0])
    for r in rows:
        v=buckets[r["qid"]]
        v[0]+=r[baseline][field]
        v[1]+=r[arm][field]
    rng=random.Random(908)
    pairs=list(buckets.values())
    observations=[]
    for _ in range(3000):
        a,b=map(sum,zip(*rng.choices(pairs,k=len(pairs))))
        if a:
            observations.append(1-b/a)
    observations.sort()
    if len(observations)<3000:
        return None
    return [round(observations[j],6) for j in (75,2924)]


def all_stats(rows):
    summary={}
    for group in ("restore","correct","all"):
        rr=[r for r in rows if group=="all" or r["group"]==group]
        if not rr:
            continue
        report=dict(n=len(rr),questions=len({r["qid"] for r in rr}),
                    changed=sum(r["changed"] for r in rr),
                    median_prefix=median(r["common"] for r in rr))
        for method in ("initial","full","answer_cache","block_16","prefix"):
            arm=[r[method] for r in rr]
            report[method]={key:sum(x[key] for x in arm) for key in
                ("calls","prefill","decode","processed","output_tokens","text_equal","ids_equal","em")}
            report[method]["elapsed_ms"]=round(sum(x["elapsed_ms"] for x in arm),3)
            report[method]["median_ms"]=round(median(x["elapsed_ms"] for x in arm),3)
            report[method]["mismatches"]=[r["qid"] for r in rr if not r[method]["ids_equal"]]
        report["contrasts"]={}
        for base in ("full","answer_cache","block_16"):
            report["contrasts"][base]={}
            for k in ("prefill","processed","elapsed_ms"):
                d=report[base][k]
                report["contrasts"][base][k]=dict(reduction=round(1-report["prefix"][k]/d,6) if d else None,
                              interval=interval(rr,base,"prefix",k))
        summary[group]=report
    return summary


def audit(data,decisions,folder,model_path=None,pilot=0):
    from prefix_reuse import __file__ as source
    model=None
    tokenizer_sha=None
    if model_path is not None:
        from transformers import AutoTokenizer
        model=AutoTokenizer.from_pretrained(model_path,local_files_only=True,padding_side="left")
        tokenizer_sha=digest(model_path/"tokenizer.json")
    script_sha, decisions_sha = digest(Path(source)), digest(decisions)
    tasks=list(order(data,decisions))
    if pilot:
        tasks=tasks[:pilot]
    refs={q["question_id"]:normalized(q["answer"]) for q in data}
    check(len(list(folder.glob("case-*.jsonl")))==len(tasks),"Missing or extra decoder batches")
    rows=[]
    for i,(t,methods) in enumerate(tasks):
        events=load_events(folder/f"case-{i:03d}.jsonl")
        begin,config,inputs=[e["payload"] for e in events[:3]]
        check(events[-1]["event_type"]=="benchmark.completed" and events[-1]["payload"]=={"observations":3},
              "Interrupted pair")
        check(begin["n"]==len(tasks) and begin["seed"]==SEED and begin["index"]==i
              and begin["group"]==t["group"] and begin["qid"]==t["qid"] and begin["data"]==DATA_SHA
              and begin["script"]==script_sha and begin["decisions_sha256"]==decisions_sha
              and begin["limit"]==LIMIT and config["quantization"]=="NF4" and config["decoding"]=="greedy"
              and config["model"]==begin["model"]=="Qwen2.5-7B-Instruct","Protocol")
        a,b=inputs["old"],inputs["new"]
        check(inputs["old_sha"]==fingerprint(t["old"]) and inputs["new_sha"]==fingerprint(t["full"]) and
              t["full"]==t["now"] and inputs["order"]==methods and inputs["common"]==common(a,b),"Prompt pair")
        if model is not None:
            check(begin["tokenizer"]==tokenizer_sha
                  and tokenize(model,t["old"])==a and tokenize(model,t["now"])==b,"Tokenizer drift")
        raw={}
        it=iter(events[3:-2])
        for method in ["initial"]+methods:
            entry=next(it)
            if method in ("block_16","prefix") and a==b:
                check(entry["event_type"]=="prefix.answer_hit" and entry["payload"]["method"]==method and
                      entry["payload"]["output"]==raw["initial"]["output"] and
                      entry["payload"]["answer"]==raw["initial"]["answer"],"Wrong answer reuse")
                raw[method]=dict(answer=raw["initial"]["answer"],output=raw["initial"]["output"],
                                calls=0,prefill=0,decode=0,elapsed_ms=0)
                continue
            done=next(it)
            p=done["payload"]
            check(entry["event_type"]=="prefix.generate.started" and done["event_type"]=="prefix.generate.completed"
                  and entry["payload"]["operation_id"]==p["operation_id"] and
                  entry["payload"]["method"]==method==p["method"],"Call mismatch")
            n=len(a) if method=="initial" else len(b)
            kept=0 if method=="initial" else keep_count(a,b,method)
            tokens=p["output"]
            check(0<len(tokens)<=LIMIT and p["reused"]==kept and p["prefill"]==n-kept and
                  p["decode"]==len(tokens)-1 and p["elapsed_ms"]>0 and
                  p["forwards"]==[[n-kept,kept]]+[[1,n+j] for j in range(len(tokens)-1)],"Invalid forward trace")
            if model is not None:
                check(model.decode(tokens,skip_special_tokens=True).strip()==p["answer"],"Decode mismatch")
            raw[method]={**p,"calls":1}
        check(next(it,None) is None and events[-2]["event_type"]=="prefix.compared" and
              events[-2]["payload"]=={k:raw[k]["output"]==raw["full"]["output"] for k in ARMS},"Output equality")
        raw["answer_cache"]=raw["full"] if a!=b else raw["prefix"]
        row=dict(qid=t["qid"],group=t["group"],common=common(a,b),changed=a!=b)
        for arm,p in raw.items():
            row[arm]=dict(calls=p["calls"],prefill=p["prefill"],decode=p["decode"],
                 processed=p["prefill"]+p["decode"],output_tokens=p["calls"]*len(p["output"]),
                 elapsed_ms=p["elapsed_ms"],answer=p["answer"],text_equal=p["answer"]==raw["full"]["answer"],
                 ids_equal=p["output"]==raw["full"]["output"],em=normalized(p["answer"])==refs[t["qid"]])
        rows.append(row)
    return rows,all_stats(rows)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("data","decisions","run","model"):
        p.add_argument("--"+key,type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--pilot",type=int,default=0)
    a=p.parse_args()
    rows,summary=audit(load_data(a.data),a.decisions,a.run,a.model,a.pilot)
    save_or_check(a.run,rows,summary,a.verify)
    print(json.dumps(summary["all"],indent=2))
