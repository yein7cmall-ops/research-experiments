"""Re-use only identical precomputed answers for the exploratory fifth policy."""
import argparse
from collections import Counter
import json
from pathlib import Path

from bemula_minimal import FROZEN
from bemula_plan import HERE, DATA, check, jsonlines, sha, write
from bemula_reader import queue_items, validate_batch
from bemula_score import validated, make_source_table, probes, ci, sums


def load(root, out, model):
    previous=HERE/"evaluation"
    states,rows,queue,answers,usage=validated(root,previous,model)
    aux,edges=make_source_table(root,states)[-2:]
    spec=json.loads((out/"summary.json").read_text(encoding="utf8"))
    check(sha(HERE/"MIN_CUT_PROTOCOL.md")==spec["protocol"]==FROZEN,"Protocol")
    path=root/"minimal_queue.jsonl"
    check(sha(path)==spec["queue"],"Prompt hash")
    tasks=queue_items(path)
    extra={t["sha256"]:t["messages"] for t in tasks}
    check(not set(extra)&set(queue) and len(extra)==4,"Differential queue")
    queue.update(extra)
    extra_usage=Counter()
    if model:
        files=sorted((out/"reader").glob("batch-*.jsonl"))
        check(len(files)==(len(tasks)+1)//2,"Incomplete differential inference")
        for n,f in enumerate(files):
            check(f.name==f"batch-{n:04d}.jsonl","Incorrect order")
            ev=validate_batch(f,2*n,[t["sha256"] for t in tasks[2*n:2*n+2]])
            info=ev[3]["payload"]
            extra_usage.update(batches=1,prompt_tokens=info["prompt_tokens"],
                               completion_tokens=info["completion_tokens"])
            for e in ev[4:-1]:
                p=e["payload"]
                answers[p["prompt"]]=p["answer"]
                extra_usage["predictions"]+=1
        check(set(answers)==set(queue),"Model predictions do not cover all prompt hashes")
    views=list(map(json.loads,(out/"views.jsonl").read_text(encoding="utf8").splitlines()))
    recent={v["item_id"]:v for v in views}
    check(len(views)==len(recent)==488,"View coverage")
    impact=Counter()
    for row in rows:
        if row["suite"]=="retention":
            continue
        v=recent.pop(row["item_id"])
        check(all(row[k]==v[k] for k in ("instance_id","split","suite")),"View misalignment")
        check(v["view"]["prompt"] in queue,"Unscheduled view")
        if v["view"]["prompt"]!=row["views"]["ancestors"]["prompt"]:
            impact[row["split"]]+=1
        row["views"]["minimal"]=v["view"]
    check(not recent,"Unused views")
    decisions,_=probes(root,rows,queue,answers,aux,edges,arms=("minimal","ancestors"))
    new=[r for r in decisions if r["arm"]=="minimal"]
    summary=dict(protocol=FROZEN,official_score=None,usage_base=usage,
                 usage_increment=dict(extra_usage),changed_vs_ancestors=dict(impact),
                 structural=spec)
    for split in ("test","dev","all"):
        def keep(r):
            return split=="all" or r["split"]==split
        scores={}
        pairs={}
        for suite in ("efficacy","preservation","replacement","relearning"):
            scores[suite]=sums([r for r in new if keep(r) and r["suite"]==suite])
            if model and suite in ("efficacy","preservation"):
                pairs[suite]=ci([r for r in decisions if keep(r) and r["suite"]==suite],
                                 "minimal","ancestors","strict_pair")
        summary[split]=dict(probes=scores,paired_delta=pairs)
    return new,summary


def run(root,out,model,verify):
    decisions,summary=load(root,out,model)
    prefix="reader" if model else "retrieval"
    write(out/(prefix+"_decisions.jsonl"),jsonlines(decisions),verify)
    write(out/(prefix+"_summary.json"),json.dumps(summary,indent=2),verify)
    print("unique new predictions",summary["usage_increment"],"changed",summary["changed_vs_ancestors"])
    print(summary["test"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--out",type=Path,default=HERE/"minimal")
    p.add_argument("--verify",action="store_true")
    p.add_argument("--model",action="store_true")
    args=p.parse_args()
    run(args.data,args.out,args.model,args.verify)
