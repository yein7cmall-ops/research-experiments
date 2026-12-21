"""Paired Qwen responses for update edits, with the original short-answer reader."""
import argparse
import json
from pathlib import Path

from encode_changes import interventions
from event_protocol import EventLogger, load_events
from freeze_dense import ROOT, digest
from hybrid_reader import fingerprint
from measure_hybrid import check
from model_client import Qwen
from read_public import messages
from retrieval import DATA_SHA, load_data


def plans(data, decisions):
    records = {(r["qid"], r["group"]):r for r in
               map(json.loads, decisions.read_text(encoding="utf8").splitlines())}
    original = {e["payload"]["question_id"]: sorted(e["payload"]["indices"])
                for e in load_events(ROOT/"qwen_user_history/events.jsonl") if e["event_type"]=="memory.retrieval"}
    result = []
    for meta,q,prior,_,_ in interventions(data):
        group, qid = meta["group"], meta["qid"]
        if group == "random_restore":
            continue
        rec = records[qid,group]
        def prompt(sessions, view):
            return messages({**q,"haystack_sessions":sessions}, {"indices":[i for i,_ in view]}, "user_history")
        old = prompt(prior,rec["fusion"]["old"])
        now = prompt(q["haystack_sessions"],rec["passage"]["fusion"]["view"])
        full = prompt(q["haystack_sessions"],rec["fusion"]["full"])
        check([i for i,_ in rec["fusion"]["full"]] == original[qid], ("Reference drift",qid))
        result.append(dict(**meta, read=rec["fusion"]["read"], old=old, now=now, full=full))
    check(len(result)==140, "Missing evidence updates")
    return result


def schedule(rows):
    # The same 72 original post-edit histories serve both intervention types.
    # Generate a given corrected prompt once, in the order of the historic baseline.
    for group in ("restore", "correct"):
        group_rows = [r for r in rows if r["group"]==group]
        for start in range(0,len(group_rows),2):
            yield "before_"+group, [(r["qid"],r["old"]) for r in group_rows[start:start+2]]
    seen = {}
    for r in rows:
        # Do not substitute the reference response for a changed input.
        key = r["qid"], fingerprint(r["now"])
        seen.setdefault(key,r["now"])
    prompts = [(k[0],v) for k,v in seen.items()]
    for start in range(0,len(prompts),2):
        yield "after",prompts[start:start+2]


def run(args):
    tasks = plans(load_data(args.data),args.decisions)
    args.output.mkdir(parents=True,exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    log.emit("benchmark","benchmark.started",dict(data=DATA_SHA, decisions=digest(args.decisions),
             reader="user_history", batch=2, controlled_edits=len(tasks)))
    model = Qwen(args.model,log)
    count = 0
    for n,(phase,batch) in enumerate(schedule(tasks)):
        model.torch.cuda.empty_cache()
        log.context = {"phase":phase, "batch":n}
        answers = model.batch([p for _,p in batch],limit=48)
        for (qid,prompt), answer in zip(batch,answers,strict=True):
            log.emit("agent","update.answered",dict(qid=qid,prompt_sha256=fingerprint(prompt),answer=answer.strip()))
            count+=1
        if n%10==0:
            print(count, phase, flush=True)
    log.context = {}
    log.emit("benchmark","benchmark.completed",{"answers":count})


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    for k in ("data","decisions","output","model"):
        p.add_argument("--"+k,type=Path,required=True)
    run(p.parse_args())
