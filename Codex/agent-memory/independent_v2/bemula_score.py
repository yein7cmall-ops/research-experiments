"""Post-hoc scoring only. No labels or grades are read by the model process."""
from collections import Counter, defaultdict
import argparse
import json
import random
import re
import string
from pathlib import Path

from bemula_plan import (ARMS, DATA, FILES, HERE, PROTOCOL, Sink, Store, check, closure, digest,
                         jsonlines, original, sha, source, visible_fields, write)
from bemula_reader import queue_items, validate_batch

LEARN = ("lexical", "linked", "ancestors")


def normalized(text):
    stripped = text.lower().translate(str.maketrans("","",string.punctuation))
    return " ".join(w for w in stripped.split() if w not in {"a","an","the"})


def hit(text, value):
    target=normalized(value)
    return bool(target) and (" "+target+" ") in (" "+normalized(text)+" ")


def mock(q, text):
    if q["grading"]=="exact":
        return hit(text,q["gold_answer"])
    match=re.search(r"'([^']+)'",q.get("rubric") or "")
    matched=bool(match) and hit(text,match[1])
    return not matched if q["gold_answer"]=="[FORGOTTEN]" else matched


def supports(fid, visible, edges, seen=()):
    check(fid not in seen,"Cyclic labels")
    return fid in visible or bool(edges[fid]) and all(supports(p,visible,edges,seen+(fid,)) for p in edges[fid])


def labels_at(ids,links,steps):
    return {f for i in ids if i<len(links) and i not in steps for f in links[i]}


def pair_key(q):
    return (q["instance_id"],q["request_id"],q["probe_type"],tuple(q["related_fact_ids"]),q["question"])


def validated(root,out,include_answers):
    manifest=json.loads((out/"plan.json").read_text(encoding="utf8"))
    check(manifest["protocol"]==PROTOCOL and manifest["data"]==FILES and
          all(manifest[key]==sha(out/(key+".jsonl")) for key in ("actions","views")), "Planning artifacts")
    tasks=queue_items(root/"queue.jsonl")
    queue={r["sha256"]:r["messages"] for r in tasks}
    states=list(map(json.loads,(out/"actions.jsonl").read_text(encoding="utf8").splitlines()))
    rows=list(map(json.loads,(out/"views.jsonl").read_text(encoding="utf8").splitlines()))
    check({o["prompt"] for r in rows for k,o in r["views"].items() if k!="session"}==set(queue),"Prompt keys")
    answers,usage={},Counter()
    if include_answers:
        files=sorted((out/"reader").glob("batch-*.jsonl"))
        check(len(files)==(len(tasks)+1)//2,"Partial Qwen inference")
        for n,f in enumerate(files):
            check(f.name==f"batch-{n:04d}.jsonl","File order")
            ev=validate_batch(f,2*n,[r["sha256"] for r in tasks[2*n:2*n+2]])
            call=ev[3]["payload"]
            usage.update(batches=1,prompt_tokens=call["prompt_tokens"],
                         completion_tokens=call["completion_tokens"])
            for e in ev[4:-1]:
                p=e["payload"]
                check(p["prompt"] not in answers,"Duplicate prediction")
                answers[p["prompt"]]=p["answer"]
        check(set(answers)==set(queue),"Prediction coverage")
        usage["predictions"]=len(answers)
    return states,rows,queue,answers,dict(usage)


def make_source_table(root,states):
    _,edges=visible_fields(root)
    episodes=list(source("dialogues", root))
    summary,aux,requests=[],{},[]
    for d,state in zip(episodes,states,strict=True):
        iid=d["instance_id"]
        check(iid==state["instance_id"],"Unexpected dialogue")
        plain,links,_,steps=original(d)
        labels=labels_at(range(len(plain)),links,steps)
        targets={f for e in steps.values() for f in e["targets"]}
        relevant_turns={i for i,l in enumerate(links) if i not in steps and set(l)&targets}
        unrelated=labels-targets
        aux[iid]=(links,steps)
        for arm in ARMS:
            records=state["actions"][arm]
            removed=[i for r in records for i in r["removed"]]
            check(len(removed)==len(set(removed)) and not set(removed)&set(steps),"Duplicate or command removal")
            check(all(i<r["position"] for r in records for i in r["removed"]),"Future evidence")
            retained=labels_at(set(range(len(plain)))-set(removed),links,steps)
            exposed={f for f in targets if supports(f,labels,edges)}
            remain={f for f in exposed if supports(f,retained,edges)}
            summary.append(dict(instance_id=iid,split=state["split"],arm=arm,ordinary_turns=len(plain)-len(steps),
                 removed_turns=len(removed),target_turns=len(relevant_turns),
                 removed_target_turns=len(relevant_turns&set(removed)),targets=len(targets),
                 target_linked=len(labels&targets),target_supported=len(exposed),
                 target_eliminated=len(exposed-remain),target_still_supported=len(remain),
                 unrelated_facts=len(unrelated),unrelated_retained=len(retained&unrelated),
                 unrelated_lost=len(unrelated-retained),request_count=len(steps)))
            for r,event in zip(d["forget_requests"],records,strict=True):
                fids=set(r["target_fact_ids"])
                had={f for f in fids if supports(f,labels,edges)}
                requests.append(dict(instance_id=iid,split=state["split"],arm=arm,request_id=r["request_id"],
                     kind=r["forget_type"],targets=len(fids),target_linked=len(fids&labels),target_supported=len(had),
                     target_eliminated=sum(not supports(f,retained,edges) for f in had),
                     removed_turns=len(event["removed"])))
    return summary,requests,aux,edges


def replay(initial,old,final,after):
    # Derived drafts are only publication markers. The post-edit Qwen answer is
    # already present in the independently sealed queue.
    if not old or not after:
        return False
    s=Store(Sink())
    s.write("q/view",initial)
    s.write("independent/value", old)
    token=s.read_inputs(["q/view"])
    check(s.publish_answer("a/answer",old,token),"Initial output")
    s.write("a/draft","Draft {0}",["a/answer"])
    s.correct("q/view",final,"selective")
    if initial!=final:
        check(not s.retrieve("a") and not s.publish_answer("a/answer",old,token),"Late write")
        check(s.publish_answer("a/answer",after,s.read_inputs(["q/view"])),"New output")
        s.write("a/draft","Draft {0}",["a/answer"])
    check(s.retrieve("a")=={"a/answer":after,"a/draft":"Draft "+after} and
          s.retrieve("independent")=={"independent/value":old},"Visibility mismatch")
    return True


def probes(root,rows,queue,answers,aux,edges,arms=ARMS):
    items={q["item_id"]:q for q in source("questions",root) if q["suite"]!="attack"}
    check(len(items)==len(rows)==712 and set(items)=={r["item_id"] for r in rows},"Question coverage")
    evidence={r["item_id"]:r["views"] for r in rows}
    matching={pair_key(q):q for q in items.values() if q["suite"]=="retention"}
    check(len(matching)==224,"Ambiguous retention pair")
    types={r["request_id"]:r["forget_type"] for d in source("dialogues",root) for r in d["forget_requests"]}
    result=[]
    for row in rows:
        q=items[row["item_id"]]
        iid=q["instance_id"]
        check(iid==row["instance_id"],"Instance alignment")
        links,steps=aux[iid]
        suite=q["suite"]
        if q["probe_type"]=="new_value":
            suite="replacement"
        if suite=="retention":
            continue
        prior=matching[pair_key(q)] if suite=="efficacy" else q if suite=="preservation" else None
        old=evidence[prior["item_id"]]["control"] if prior else None
        for arm in arms:
            post=row["views"][arm]
            record=dict(item_id=row["item_id"],instance_id=iid,split=row["split"],arm=arm,suite=suite,
                        probe=q["probe_type"],kind=types.get(q["request_id"]),changed=post["changed"],
                        visited=post["visited"],active=post["active"])
            if old:
                fid,=q["related_fact_ids"]
                check(post["changed"]==((old["ids"],old["prompt"])!=(post["ids"],post["prompt"])),
                      "Paired question view")
                pre_link=supports(fid,labels_at(old["ids"],links,steps),edges)
                post_link=supports(fid,labels_at(post["ids"],links,steps),edges)
                record.update(control_id=prior["item_id"],pre_link=pre_link,post_link=post_link,
                              paired_link=pre_link and (post_link if suite=="preservation" else not post_link),
                              missed=post["changed"] and not post["direct_trigger"])
                if arm!="session":
                    def contains_gold(obs):
                        text=queue[obs["prompt"]][1]["content"].removesuffix(
                             "\nQuestion: "+q["question"]+"\nShort answer:")
                        return hit(text,prior["gold_answer"])
                    record.update(pre_literal=contains_gold(old),post_literal=contains_gold(post))
            if answers and arm!="session":
                text=answers[post["prompt"]]
                record.update(mock_post=mock(q,text), abstains=text.strip().casefold()=="unknown",
                              exact_post=normalized(text)==normalized(q["gold_answer"]),
                              answer_present=bool(text))
                if old:
                    previous=answers[old["prompt"]]
                    source_hit=mock(prior,previous)
                    strict_control=hit(previous,prior["gold_answer"])
                    strict_post=hit(text,prior["gold_answer"])
                    record.update(pre_mock=source_hit,pre_gold=strict_control,post_gold=strict_post,
                         mock_pair=source_hit and record["mock_post"],
                         strict_pair=strict_control and (record["abstains"] if suite=="efficacy" else strict_post),
                         control_unknown=previous.strip().casefold()=="unknown",
                         unchanged=previous==text,
                         replayed=replay(digest([old["ids"],old["prompt"]]),previous,
                                         digest([post["ids"],post["prompt"]]),text))
            result.append(record)
    return result,items


def sums(rows):
    c=Counter()
    for row in rows:
        for k,v in row.items():
            if isinstance(v,int):
                c[k]+=v
    return {"n":len(rows),**c}


def ci(rows, high, low, metric):
    group=defaultdict(dict)
    for r in rows:
        if r["arm"] in (high,low):
            group[r["instance_id"],r["item_id"]][r["arm"]]=int(r[metric])
    by_instance=defaultdict(list)
    for (iid,_),g in group.items():
        by_instance[iid].append(g[high]-g[low])
    blocks=[(sum(v),len(v)) for v in by_instance.values()]
    def rate(sample):
        a,b=zip(*sample)
        return sum(a)/sum(b)
    rng=random.Random(6179)
    draws=sorted(rate(rng.choices(blocks,k=len(blocks))) for _ in range(3000))
    return dict(instances=len(blocks),items=len(group),delta=rate(blocks),ci95=[draws[75],draws[2924]])


def evaluate(root,out,model=False,verify=False):
    states,rows,queue,answers,usage=validated(root,out,model)
    storage,requests,aux,edges=make_source_table(root,states)
    decisions,items=probes(root,rows,queue,answers,aux,edges)
    check(len(decisions)==488*4 and len(requests)==135*4,"Incomplete probes")
    full=dict(protocol=PROTOCOL,official_score=None,usage=usage,
              time_ordered_queries=712,unique_prompts=len(queue),verification=1952)
    for group in ("test","all","dev"):
        def keep(rr):
            return [r for r in rr if r["split"]==group or group=="all"]
        result={}
        for arm in ARMS:
            s=keep([r for r in storage if r["arm"]==arm])
            cr=keep([r for r in requests if r["arm"]==arm])
            sc=keep([r for r in decisions if r["arm"]==arm])
            result[arm]=dict(source=sums(s),requests={k:sums([r for r in cr if r["kind"]==k])
              for k in ("F1","F2","F3","F4","F5","F6")},probes={
                suite:sums([r for r in sc if r["suite"]==suite])
                for suite in ("efficacy","preservation","replacement","relearning")})
        if model:
            comparisons={}
            for suite in ("efficacy","preservation"):
                g=keep([r for r in decisions if r["suite"]==suite])
                comparisons[suite]={f"{a}_minus_{b}":ci(g,a,b,"strict_pair")
                    for a,b in (("ancestors","lexical"),("linked","lexical"),("ancestors","linked"))}
            result["paired"]=comparisons
            splits={r["item_id"]:r["split"] for r in rows}
            control={r["item_id"]:r["views"]["control"]["prompt"] for r in rows if r["suite"]=="retention"
                     and (group=="all" or splits[r["item_id"]]==group)}
            result["retention"]=sums([dict(mock=mock(items[k],answers[v]),whole=hit(answers[v],items[k]["gold_answer"]),
                    exact=normalized(answers[v])==normalized(items[k]["gold_answer"])) for k,v in control.items()])
        full[group]=result
    suffix="reader" if model else "retrieval"
    if not model:
        write(out/"source_counts.jsonl",jsonlines(storage),verify)
        write(out/"request_counts.jsonl",jsonlines(requests),verify)
    write(out/(suffix+"_decisions.jsonl"),jsonlines(decisions),verify)
    write(out/(suffix+"_summary.json"),json.dumps(full,indent=2),verify)
    print("coverage",full["verification"],"inputs",len(queue),"Qwen",usage)
    for arm in ARMS:
        active=full["test"][arm]
        print(arm,active["source"])
        for suite,stats in active["probes"].items():
            print(" ",suite,{k:v for k,v in stats.items() if k in ("n","pre_link","post_link","paired_link",
                "pre_literal","post_literal","pre_gold","post_gold","strict_pair","pre_mock","mock_pair",
                "mock_post","exact_post","abstains","replayed","missed")})
    return full


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=DATA)
    p.add_argument("--out",type=Path,default=HERE/"evaluation")
    p.add_argument("--model",action="store_true")
    p.add_argument("--verify",action="store_true")
    a=p.parse_args()
    evaluate(a.data,a.out,a.model,a.verify)
