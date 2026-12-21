"""Reconstruct prompt inputs from the pinned corpus before scoring the actual reader logs."""
import argparse
from collections import Counter, defaultdict
import json
from math import comb
from pathlib import Path

from check_order import ARMS, HERE, ROOT, CORR, PUBLIC, check, run, save
from run_reader import RUN, schedule, read_result
from read_public import normalized


def em(a, target):
    return normalized(a)==normalized(target)


def paired(rows,a,b):
    gains=sum(r[b] and not r[a] for r in rows)
    losses=sum(r[a] and not r[b] for r in rows)
    d=gains+losses
    pv=min(1.,2*sum(comb(d,k) for k in range(min(gains,losses)+1))/2**d)
    return dict(gain=gains,loss=losses,exploratory_two_sided_p=pv)


def replay(work, refs, outputs):
    post, decisions=[],[]
    pairs={}
    by_arm={}
    historical=json.loads((PUBLIC/"summary.json").read_text(encoding="utf8"))
    passage=json.loads((CORR/"correction_answers/summary.json").read_text(encoding="utf8"))
    def responses(r):
        old=r["old_answer"]
        if not r["changed"]:
            return old,old,old
        # Both text orders are regenerated at batch size one on the affected cases.
        p=outputs[r["old_sha"]]
        s=outputs[r["sha"]]
        check(pairs.setdefault(r["old_sha"],old)==old,"Inconsistent original answer")
        return old,p,s
    for row in work["all_post_cases"]:
        qid,arm=row["qid"],row["arm"]
        answers=responses(row)
        by_arm[qid,arm]=answers
        orig,paired_orig,strict=answers
        post.append(dict(qid=qid,arm=arm,changed=row["changed"],membership_changed=row["membership_changed"],
                         old_sha=row["old_sha"],sha=row["sha"],historical_answer=orig,
                         recorded_answer=paired_orig,strict_answer=strict,
                         historical_em=em(orig,refs[qid]),recorded_em=em(paired_orig,refs[qid]),
                         strict_em=em(strict,refs[qid]),ordering_answer_changed=paired_orig!=strict,
                         generation_drift=orig!=paired_orig))
    for row in work["all_pre_cases"]:
        qid,arm,group=row["qid"],row["arm"],row["phase"]
        post_ans=by_arm[qid,arm]
        check(row["recorded_missed"]==row["strict_missed"], "Review changed miss set")
        # When the old read set contains the edited record, direct policy also refreshes.
        # When the input is unchanged, both controls read exactly the same cached string.
        direct_ans=responses(row) if row["strict_missed"] else post_ans
        rec=dict(qid=qid,arm=arm,group=group,missed=row["strict_missed"],
                 old_sha=row["old_sha"],sha=row["sha"])
        for k,view,direct in zip(("historical","recorded","strict"),post_ans,direct_ans,strict=True):
            rec[k+"_direct_em"]=em(direct,refs[qid])
            rec[k+"_view_em"]=em(view,refs[qid])
            rec[k+"_agreement"]=direct==view
        decisions.append(rec)
    report={"post":{},"restore":{},"correct":{}}
    for arm in ARMS:
        p=[r for r in post if r["arm"]==arm]
        check(len(p)==72,"Post coverage")
        report["post"][arm]=dict(n=len(p),**{k:sum(x[k] for x in p) for k in
          ("changed","membership_changed","historical_em","recorded_em","strict_em",
           "ordering_answer_changed","generation_drift")},order_effect=paired(p,"recorded_em","strict_em"))
        for g in ("restore","correct"):
            z=[r for r in decisions if r["arm"]==arm and r["group"]==g]
            base=passage[g] if arm=="passage" else historical[g]["letta" if arm=="letta_latest" else arm]
            summary=dict(n=len(z),missed=sum(r["missed"] for r in z))
            for name in ("historical","recorded","strict"):
                summary[name]={key:sum(r[name+"_"+key] for r in z) for key in ("direct_em","view_em","agreement")}
                summary[name].update(paired(z,name+"_direct_em",name+"_view_em"))
            h=summary["historical"]
            check(summary["n"]==base["n"] and h["direct_em"]==base.get("readset_em",base.get("direct_em"))
                  and h["view_em"]==base.get("view_em",base.get("indexed_em"))
                  and h["agreement"]==base.get("readset_agreement",base.get("direct_exact")),
                  ("Historical replay drift",arm,g))
            report[g][arm]=summary
    report["repeatability"]=dict(unique_recorded_prompts=len(pairs),
        exact=sum(outputs[h]==ans for h,ans in pairs.items()),
        differing_hashes=sorted(h for h,ans in pairs.items() if outputs[h]!=ans))
    return post,decisions,report


def main(args):
    refs={}
    summary,d,work=run(args.data,refs)
    save(HERE/"summary.json",summary,True)
    save(HERE/"histories.jsonl",d,True)
    tasks=schedule(work["paired_prompts"])
    if args.check_plan:
        # Check only the historical (batch-two) observations. No reader outputs are written.
        old={r["old_sha"]:r["old_answer"] for r in work["all_post_cases"]+work["all_pre_cases"]}
        replay(work,refs,defaultdict(str,old))
        print("Historical replay and prompt reconstruction verified.",len(tasks),"planned calls")
        return
    check(len(list(args.output.glob("case-*.jsonl")))==len(tasks),"Incomplete or extra calls")
    outputs={}
    usage=Counter()
    configs=[]
    for _,h in tasks:
        ans,c,cfg=read_result(args.output/f"case-{h['index']:03d}.jsonl",h)
        outputs[h["sha"]]=ans
        if cfg not in configs:
            configs.append(cfg)
        usage.update(calls=1,prompt_tokens=c["prompt_tokens"],completion_tokens=c["completion_tokens"])
    check(len(configs)==1 and len(outputs)==len(tasks),"Mixed model configuration")
    post,decisions,report=replay(work,refs,outputs)
    report.update(usage=dict(usage),model=configs[0],official_judge=None)
    save(args.output/"post.jsonl",post,args.verify)
    save(args.output/"decisions.jsonl",decisions,args.verify)
    save(args.output/"summary.json",report,args.verify)
    print(json.dumps({k:report[k] for k in ("usage","repeatability","post")},indent=2))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,required=True)
    p.add_argument("--output",type=Path,default=RUN)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--check-plan",action="store_true")
    main(p.parse_args())

