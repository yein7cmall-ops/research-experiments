"""Grade only against final references; prior responses represent stale-cache controls."""
import argparse
from collections import Counter
import json
from math import comb
from pathlib import Path
from statistics import mean

from answer_changes import plans, schedule
from event_protocol import load_events
from freeze_dense import ROOT, digest
from hybrid_reader import fingerprint
from measure_hybrid import check
from read_public import normalized
from retrieval import DATA_SHA, load_data, paired_ci
from score_sources import save_or_check


def paired_stats(rows):
    """Exact two-sided McNemar test on discordant final-answer outcomes within each stratum."""
    table={}
    for group in ("restore","correct"):
        subset=[r for r in rows if r["group"]==group]
        gains=sum(r["recovered"] for r in subset)
        losses=sum(r["lost"] for r in subset)
        n=gains+losses
        p=min(1.,2*sum(comb(n,k) for k in range(min(gains,losses)+1))/2**n)
        table[group]=dict(improved=gains,worsened=losses,discordant=n,exact_two_sided_p=p,
                          missed_question_ids=[r["qid"] for r in subset if r["direct_missed_change"]])
    return table


def evaluate(data, decisions, events):
    tasks = plans(data, decisions)
    questions = {q["question_id"]:q for q in data}
    old = load_events(ROOT/"qwen_user_history/events.jsonl")
    check(old[-1]["event_type"]=="benchmark.completed", "Incomplete original full reader")
    prior = {p["question_id"]:p["hypothesis"] for e in old
             if e["event_type"]=="agent.run.completed" and (p:=e["payload"])}
    check(len(prior)==72, "Missing historic hypotheses")
    raw = load_events(events)
    h = raw[0]["payload"]
    check(h["data"]==DATA_SHA and h["decisions"]==digest(decisions) and h["batch"]==2, "Source changed")
    check(raw[-1]["event_type"]=="benchmark.completed", "Incomplete update trial")
    it = iter(raw[1:-1])
    for status in ("started","completed"):
        e = next(it)
        check(e["event_type"]=="model.load."+status and e["payload"]["model"]=="Qwen2.5-7B-Instruct",
              "Model changed")
    answers, usage = {}, Counter()
    for n,(phase,batch) in enumerate(schedule(tasks)):
        s,e=next(it), next(it)
        c=e["payload"]
        check(s["event_type"]=="model.call.started" and e["event_type"]=="model.call.completed"
              and c["operation_id"]==s["payload"]["operation_id"] and c["phase"]==phase
              and c["batch"]==n and c["batch_size"]==len(batch) and c["max_new_tokens"]==48,
              ("Missing generation", phase,n))
        usage["calls"]+=1
        usage["prompt_tokens"]+=c["prompt_tokens"]
        usage["completion_tokens"]+=c["completion_tokens"]
        for qid,prompt in batch:
            result=next(it)
            a=result["payload"]
            key=(phase,qid,fingerprint(prompt))
            check(result["event_type"]=="update.answered" and a["batch"]==n and
                  (a["phase"],a["qid"],a["prompt_sha256"])==key and key not in answers, key)
            answers[key]=a["answer"]
    check(next(it,None) is None and len(answers)==raw[-1]["payload"]["answers"],"Unexpected outputs")
    rows=[]
    for t in tasks:
        qid,g=t["qid"],t["group"]
        gold=normalized(questions[qid]["answer"])
        a=answers["before_"+g,qid,fingerprint(t["old"])]
        b=answers["after",qid,fingerprint(t["now"])]
        invariant=t["old"]==t["now"]
        full=prior[qid]
        direct=b if t["read"] else a
        published=a if invariant else b
        rows.append(dict(qid=qid,group=g, read=t["read"], input_changed=not invariant,
              same_input_as_original=t["now"]==t["full"], regenerated_exact=b==full,
              indexed_exact=published==full,direct_exact=direct==full,
              direct_missed_change=not t["read"] and a!=b, changed=normalized(a)!=normalized(b),
              stale_em=normalized(a)==gold, direct_em=normalized(direct)==gold,
              indexed_em=normalized(published)==gold, full_em=normalized(full)==gold,
              recovered=normalized(direct)!=gold and normalized(published)==gold,
              lost=normalized(direct)==gold and normalized(published)!=gold))
    report = dict(usage=dict(usage),outputs=len(answers),official_score=None)
    for group in ("restore","correct"):
        selected=[r for r in rows if r["group"]==group]
        diff=[int(r["indexed_em"])-int(r["direct_em"]) for r in selected]
        report[group]=dict(n=len(selected),**{k:sum(r[k] for r in selected)
             for k,v in selected[0].items() if isinstance(v,bool)},delta=mean(diff),ci95=paired_ci(diff))
    return rows,report


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("data","decisions","output"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    rows,summary=evaluate(load_data(args.data),args.decisions,args.output/"events.jsonl")
    save_or_check(args.output,rows,summary,args.verify)
    paired=args.output/"paired.json"
    stats=paired_stats(rows)
    if args.verify:
        check(json.loads(paired.read_text(encoding="utf8"))==stats,"Paired tests")
    else:
        with paired.open("x",encoding="utf8") as stream:
            json.dump(stats,stream,indent=2)
    print(json.dumps(summary,indent=2))
