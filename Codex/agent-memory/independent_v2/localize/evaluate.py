"""Score committed request-only decisions. No production labels enter the ranking functions."""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
import json
from pathlib import Path
import random

from run import HERE, BASE, DATA, BASELINES, POLICIES, check, digest, fingerprint, jsonlines, sha, source, write
from bemula_plan import original
from bemula_score import labels_at, supports
from independent_check import audit as independent


def ceiling(live, goals, budget=3):
    """Maximum count losing every *direct* mention at one pristine request.
    A feasible solution is the union of required utterances for some subset of goals.
    Enumerate these unions only, filtering those above budget. No look-ahead.
    """
    sources={f:frozenset(i for i,linked in live.items() if f in linked) for f in goals}
    required=[s for s in sources.values() if s]
    states={frozenset()}
    for s in required:
        states.update([u|s for u in states if len(u|s)<=budget])
    return max(sum(s<=u for s in required) for u in states),len(required)


def evaluate_episode(n,d,all_edits,edges):
    texts,links,_,steps=original(d)
    labels=labels_at(range(len(texts)),links,steps)
    goals={f for r in steps.values() for f in r["targets"]}
    targets={f for f in goals if supports(f,labels,edges)}
    other=labels-goals
    oracle={}
    for pos,step in steps.items():
        unedited={i:links[i] for i in range(pos) if i not in steps}
        ref={f for ids in unedited.values() for f in ids}
        addressed=set(step["targets"])
        eligible={f for f in addressed if supports(f,ref,edges)}
        related={j for j,v in unedited.items() if addressed.intersection(v)}
        bound,covered=ceiling(unedited,addressed)
        oracle[pos]=(addressed,eligible,related,bound,covered)
    for name,edits in all_edits.items():
        totals=Counter()
        used=set()
        requested=set()
        events=[]
        for pos,act in zip(steps,edits,strict=True):
            t,eligible,related,bound,covered=oracle[pos]
            prev={i for i in range(pos) if i not in steps and i not in used}
            chosen=set(act["removed"])
            check(pos==act["position"] and chosen<=prev and len(chosen)==len(act["removed"])<=3,
                  "Invalid online action")
            live=labels_at(prev,links,steps)
            after=labels_at(prev-chosen,links,steps)
            blocked_before={f for f in eligible if not supports(f,live,edges)}
            blocked_after={f for f in eligible if not supports(f,after,edges)}
            check(blocked_before<=blocked_after,"Deletion restored a label")
            raw_hits=len(related&chosen)
            fresh_direct=sum(all(i in chosen for i in related if f in links[i]) for f in t
                             if any(f in links[i] for i in related))
            check(fresh_direct<=bound,"Budget ceiling")
            item=dict(requests=1,removed=len(chosen),matched=raw_hits,available=len(related&prev),
                      common_sources=len(related),any_hit=int(raw_hits>0),with_direct=int(bool(related)),
                      eligible=len(eligible),newly_blocked=len(blocked_after-blocked_before),
                      already_missing=len(blocked_before-requested),repeat_missing=len(blocked_before&requested),
                      immediate=len(blocked_after),still_supported=len(eligible-blocked_after),
                      direct_supported=covered,direct_ceiling=bound,all_direct_fresh=fresh_direct,
                      latest_removed_unrelated=len((live-requested-t)-after))
            totals.update(item)
            events.append(dict(position=pos,**item))
            used.update(chosen)
            requested.update(t)
        after=labels_at(set(range(len(texts)))-used,links,steps)
        totals.update(n=1,target_supported=len(targets),
                      target_eliminated=sum(not supports(f,after,edges) for f in targets),
                      unrelated_facts=len(other),unrelated_lost=len(other-after))
        yield dict(episode=n,method=name,events=events,counts=dict(totals))


def bootstrap(rows,which,control,num,den):
    pairs=[(r[which][num]-r[control][num],r[which][den]) for r in rows]
    check(all(r[which][den]==r[control][den] for r in rows),"Unpaired denominators")
    def ratio(items):
        a,b=map(sum,zip(*items))
        return a/b
    rng=random.Random(6179)
    values=sorted(ratio(rng.choices(pairs,k=len(rows))) for _ in range(3000))
    return dict(delta=ratio(pairs),interval=[values[75],values[2924]])


def run(a):
    folder=a.folder
    raw=(folder/"actions.jsonl").read_bytes()
    seal=json.loads((folder/"seal.json").read_text())
    check(seal["frozen"]==digest(fingerprint()) and seal["actions"]==sha(folder/"actions.jsonl"),
          "Seal changed")
    control=independent(a.data,raw)
    check(control==json.loads((folder/"independent.json").read_text()),"Independent recount failed")
    baseline=json.loads((BASE/"text/summary.json").read_text())
    plans=defaultdict(dict)
    for event in map(json.loads,raw.splitlines()):
        plans[event["episode"]][event["method"]]=event["edits"]
    edges={f["fact_id"]:tuple(f["source_facts"]) for p in source("profiles",a.data) for f in p["facts"]}
    observations=[]
    for n,d in enumerate(source("dialogues",a.data)):
        check(set(plans[n])==set(BASELINES+POLICIES),"Missing methods")
        observations.extend(evaluate_episode(n,d,plans[n],edges))
    results=dict(actions=seal["actions"],official_score=None,methods=list(BASELINES+POLICIES))
    for split in ("test","dev","all"):
        groups=defaultdict(dict)
        aggregate=defaultdict(Counter)
        for r in observations:
            n=r["episode"]
            if split!="all" and ((n<4)!=(split=="dev")):
                continue
            groups[n][r["method"]]=r["counts"]
            aggregate[r["method"]].update(r["counts"])
        for method,c in aggregate.items():
            check(c["immediate"]==c["newly_blocked"]+c["already_missing"]+c["repeat_missing"]
                  and c["immediate"]+c["still_supported"]==c["eligible"],"Time accounting")
            if split!="all":
                for k in ("n","requests","matched","available","removed","target_supported",
                          "target_eliminated","unrelated_facts","unrelated_lost"):
                    check(control[split][method][k]==c[k],(split,method,k))
                    if method in BASELINES:
                        check(baseline[split][method][k]==c[k],"Old baseline changed")
        results[split]=dict(aggregate)
        if split=="test":
            check(len(groups)==46 and all(r["eligible"]==250 and r["requests"]==129 for r in aggregate.values()),
                  "Held-out request coverage")
            results["paired"]={}
            for method,base in (("hybrid","bm25_3"),("hybrid","lexical"),("lexical","bm25_3"),
                                 ("cross_focus","cross_raw"),("hybrid_cap","bm25_3")):
                results["paired"][method+"_minus_"+base]={
                    key:bootstrap(list(groups.values()),method,base,num,den) for key,num,den in
                    (("blocking","target_eliminated","target_supported"),("loss","unrelated_lost","unrelated_facts"),
                     ("immediate","newly_blocked","eligible"),("source_recall","matched","common_sources"))}
    write(folder/"by_episode.jsonl",jsonlines(observations),a.verify)
    write(folder/"summary.json",json.dumps(results,sort_keys=True,indent=2),a.verify)
    for name in BASELINES+POLICIES:
        c=results["test"][name]
        print(name,*(c[k] for k in ("removed","matched","target_eliminated","unrelated_lost",
                  "newly_blocked","already_missing","repeat_missing","all_direct_fresh","direct_ceiling")))
    print(results["paired"]["hybrid_minus_bm25_3"])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--folder",type=Path,default=HERE/"run")
    p.add_argument("--verify",action="store_true")
    run(p.parse_args())
