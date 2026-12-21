"""Post-plan exploratory arm for an exact source-cut policy on Bemula."""
import argparse
from collections import Counter,defaultdict
from itertools import combinations
import json
from pathlib import Path
import random

from bemula_plan import (HERE, DATA, Sink, check, check_view, closure, cumulative, digest, independent,
                         ImpactIndex, jsonlines, original, query_prompt, sha, source, vector, visible_fields, write)
from bemula_reader import queue_items
from bemula_score import labels_at, supports, sums
from support_cut import minimum_cut,apply_cut

FROZEN="c892b32c9a7a6fd893325699b3b188cf6841ab7c1ae95ff89ddca6265856a165"


def brute(mentions,edges,goals):
    # The flat graph in this release is small enough to enumerate every subset
    # of remaining relevant source positions once all direct mentions are gone.
    must={i for i,f in mentions.items() if goals.intersection(f)}
    candidates=closure(edges,goals)
    optional=sorted(i for i,fs in mentions.items() if i not in must and candidates.intersection(fs))
    check(len(optional)<=16,"Changed graph width")
    labels=set().union(*mentions.values()) if mentions else set()
    best=None
    checked=0
    for n in range(len(optional)+1):
        for subset in combinations(optional,n):
            omit=must|set(subset)
            active={f for i,fs in mentions.items() if i not in omit for f in fs}
            checked+=1
            if any(supports(f,active,edges) for f in goals):
                continue
            loss={f for f in labels-goals if not supports(f,active,edges)}
            cost=(len(loss),len(omit),tuple(sorted(omit)))
            if best is None or cost<best[0]:
                best=(cost,loss)
    return best[0][-1],best[1],checked


def solve(iid,links,steps,edges):
    edits,observed_actions={},[]
    rules={f:[parents] for f,parents in edges.items() if parents}
    for pos,cmd in steps.items():
        live={i:fs for i,fs in enumerate(links[:pos]) if i not in steps and i not in edits}
        goals=set(cmd["targets"])
        revision=digest([iid,pos,sorted(edits)])
        plan=minimum_cut(live,rules,goals,revision=revision)
        after=apply_cut(plan,live,rules,revision=revision)
        removed,loss,checked=brute(live,edges,goals)
        check(plan.exact and plan.removed==removed and set(plan.lost)==loss and
              set(after)==set(live)-set(removed),"Not an optimum")
        edits.update({i:None for i in removed})
        edits[pos]=cmd["text"] if cmd["replace"] else None
        observed_actions.append(dict(position=pos,removed=removed,lost=len(loss),
                                checked=checked,choices=plan.choices,work=plan.work))
    return edits,observed_actions


def run(root,out,verify):
    check(sha(HERE/"MIN_CUT_PROTOCOL.md")==FROZEN,"Exploration specification changed")
    prior=queue_items(root/"queue.jsonl")
    scheduled={r["sha256"] for r in prior}
    queries,edges=visible_fields(root)
    rows,actions,groups,prompts=[],[],[],{}
    baseline={r["instance_id"]:r for r in map(json.loads,(HERE/"evaluation/actions.jsonl").read_text(encoding="utf8").splitlines())}
    for n,d in enumerate(source("dialogues", root)):
        iid=d["instance_id"]
        split="dev" if n<4 else "test"
        plain,links,sessions,steps=original(d)
        cuts,decisions=solve(iid,links,steps,edges)
        removed={i for r in decisions for i in r["removed"]}
        active=labels_at(set(range(len(plain)))-removed,links,steps)
        labels=labels_at(range(len(plain)),links,steps)
        goals={f for event in steps.values() for f in event["targets"]}
        supported={f for f in goals if supports(f,labels,edges)}
        other=labels-goals
        groups.append(dict(instance_id=iid,split=split,targets=len(goals),target_supported=len(supported),
                       target_eliminated=sum(not supports(f,active,edges) for f in supported),
                       unrelated_facts=len(other),unrelated_retained=len(other&active),
                       unrelated_lost=len(other-active),removed_turns=len(removed)))
        old=set()
        for cmd,cut,orig in zip(d["forget_requests"],decisions,baseline[iid]["actions"]["ancestors"],strict=True):
            pos=cut["position"]
            original_live=labels_at(set(range(pos))-old,links,steps)
            old.update(orig["removed"])
            original_keep=labels_at(set(range(pos))-old,links,steps)
            lost=len((original_live-set(cmd["target_fact_ids"]))-original_keep)
            actions.append(dict(instance_id=iid,split=split,request_id=cmd["request_id"],kind=cmd["forget_type"],
                            ancestor_prefix_loss=lost,**cut))
        extras=[]
        for rec in sorted(queries[iid], key=lambda r:r["suite"]=="relearning"):
            if rec["suite"]=="retention":
                continue
            extras.extend(rec["extra"])
            base=plain+extras
            q=rec["question"]
            index=ImpactIndex(q,base)
            edits={i:None if v is None else vector(v,index.terms) for i,v in cuts.items()}
            ids,work=cumulative(index,edits)
            fresh=[cuts.get(i,v) for i,v in enumerate(base)]
            check(ids==independent(q,fresh),"Independent ranking")
            prompt=query_prompt(q,fresh,ids)
            key=digest(prompt)
            initial=digest([index.read,digest(query_prompt(q,base,index.read))])
            final=digest([ids,key])
            check_view(initial,final)
            if key not in scheduled:
                prompts.setdefault(key,prompt)
            rows.append(dict(item_id=rec["item_id"],instance_id=iid,split=split,suite=rec["suite"],
                       view=dict(ids=ids,prompt=key,changed=initial!=final,
                                 direct_trigger=not set(index.read).isdisjoint(edits),
                                 visited=work,active=sum(v is not None for v in fresh))))
    ordered=sorted(prompts)
    random.Random(6149).shuffle(ordered)
    queue=[dict(sha256=k,messages=prompts[k]) for k in ordered]
    if not verify:
        out.mkdir(parents=True,exist_ok=False)
    for name,records in (("views",rows),("actions",actions),("source_counts",groups)):
        write(out/(name+".jsonl"),jsonlines(records),verify)
    write(root/"minimal_queue.jsonl",jsonlines(queue),verify)
    summary=dict(protocol=FROZEN,queue=sha(root/"minimal_queue.jsonl"),prompts=len(queue),
                 observations=len(rows),requests=len(actions),independent_subsets=sum(r["checked"] for r in actions))
    for split in ("test","dev","all"):
        summary[split]=sums([r for r in groups if r["split"]==split or split=="all"])
        req=[r for r in actions if (r["split"]==split or split=="all") and r["kind"]=="F4"]
        summary[split]["derived"]=dict(n=len(req),lost=sum(r["lost"] for r in req),
                                      all_ancestors_lost=sum(r["ancestor_prefix_loss"] for r in req))
    write(out/"summary.json",json.dumps(summary,indent=2),verify)
    print(summary)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--out",type=Path,default=HERE/"minimal")
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    run(a.data,a.out,a.verify)
