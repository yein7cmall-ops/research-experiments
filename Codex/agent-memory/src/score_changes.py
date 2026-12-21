"""Audit encoder inputs and independently compare updated read views and prompts."""
import argparse
from collections import Counter, defaultdict
import itertools
import json
from math import isfinite
from pathlib import Path
import random

from encode_changes import ARMS, SEED, compose_scores, documents, interventions, operations, text_hash
from event_protocol import EventLogger, load_events
from freeze_dense import inputs_hash
from hybrid_index import HybridIndex
from hybrid_reader import fingerprint, reader_prompt
from measure_hybrid import Rebuild, check
from retrieval import DATA_SHA, load_data
from score_sources import save_or_check
from stream_hybrid import HybridView


def replacement(final, scores, i):
    start = sum(map(len, final[:i]))
    return scores[start:start+len(final[i])]


def state_test(q, before, source, initial, target_scores, start, expected):
    view = HybridView({**q, "haystack_sessions":before}, initial, EventLogger())
    v0, p0, capture = view.capture()
    check(v0 == start, "Initial mismatch")
    check(view.publish(fingerprint(p0), capture), "Publication")
    changed, _ = view.replace({source:(q["haystack_sessions"][source], target_scores)})
    selected, prompt, fresh = view.capture()
    check(selected == expected and prompt == reader_prompt(q, expected), "Replacement view")
    check(changed == (selected != start or prompt != p0), "Notification")
    if changed:
        check(not view.active() and not view.publish("late",capture), "Stale answer")
        check(view.publish(fingerprint(prompt),fresh), "New answer")
    check(view.active() == {"out/answer":fingerprint(prompt)}, "Current visibility")
    check(view.replace({source:None})[0] == changed, "Restore")
    check(view.capture()[:2] == (v0,p0), "Restoration mismatch")
    if changed:
        check(not view.publish("old",capture,"delayed"), "ABA")
    return changed


def evaluate_one(item, encoded):
    meta, q, before, prior, final = item
    i = meta["i"]
    check(all(encoded[k]==v for k,v in meta.items()) and
          encoded["before"]==inputs_hash(q["question"],prior) and
          encoded["after"]==inputs_hash(q["question"],final), "Wrong edit")
    for arm in ("initial",)+ARMS:
        values = encoded[arm]
        check(len(values)==len(operations(meta,prior,final,arm)) and all(isfinite(x) for x in values), arm)
    initial = encoded["initial"]
    idx = HybridIndex(q["question"],prior,initial)
    original = Rebuild(q["question"],prior,initial)({})
    final_full = Rebuild(q["question"],final,encoded["full"])({})
    prior_q = {**q, "haystack_sessions":before}
    row = dict(**meta, count={k:len(encoded[k]) for k in ("initial",)+ARMS})
    for method in ("fusion","bge"):
        old, new = original[method], final_full[method]
        changed = reader_prompt(prior_q,old) != reader_prompt(q,new)
        row[method] = dict(old=old, full=new, read=i in dict(old), entered=i not in dict(old) and i in dict(new),
                           changed=changed, missed=changed and i not in dict(old))
    for arm in ("session","passage"):
        scores = compose_scores(meta,prior,final,initial,arm,encoded[arm])
        subset = replacement(final,scores,i)
        edits = {i:(final[i],subset)}
        # Reconstruct with the same cosines to isolate index errors from floating-point drift.
        paired = Rebuild(q["question"],final,scores)({})
        fusion, count = idx.fused({},replacements=edits)
        dense = idx.dense_view({},replacements=edits)
        check(paired["fusion"]==fusion and paired["bge"]==dense, ("Index mismatch",meta,arm))
        row[arm] = dict(max_drift=max(abs(a-b) for a,b in zip(scores,encoded["full"],strict=True)), visits=count)
        for method, actual in (("bge",dense),("fusion",fusion)):
            ref = final_full[method]
            row[arm][method] = dict(view=actual, exact=actual==ref,
                prompt_exact=reader_prompt(q,actual)==reader_prompt(q,ref))
        if arm=="passage":
            row["notified"] = state_test(q,before,i,initial,subset,original["fusion"],fusion)
    return row


def evaluate(data, path):
    events = load_events(path)
    header = events[0]["payload"]
    check(header["dataset_sha256"]==DATA_SHA and header["seed"]==SEED and header["group_size"]==8 and
          events[-1]["event_type"]=="benchmark.completed" and events[-1]["payload"]["n"]==538, "Coverage")
    rng = random.Random(SEED+1)
    items = iter(interventions(data))
    ev = iter(events[1:-1])
    usage, rows = defaultdict(Counter), []
    while batch := list(itertools.islice(items,8)):
        order = list(ARMS)
        rng.shuffle(order)
        for arm in ["initial"]+order:
            texts, _ = documents(batch,arm)
            begin, end = next(ev),next(ev)
            p = end["payload"]
            check(begin["event_type"]=="model.embedding.started" and end["event_type"]=="model.embedding.completed"
                  and p["operation_id"]==begin["payload"]["operation_id"] and p["offset"]==len(rows)
                  and p["arm"]==arm and p["text_sha256"]==text_hash(texts) and p["rows"]==len(texts)
                  and p["batches"]==(len(texts)+127)//128 and 0<=p["tokens"]<=p["padded"]<=256*len(texts),
                  ("Wrong embedding batch",arm,len(rows)))
            usage[arm].update({k:p[k] for k in ("rows","batches","tokens","padded","latency_ms")})
        for item in batch:
            rec = next(ev)
            check(rec["event_type"]=="correction.encoded", "Missing scores")
            rows.append(evaluate_one(item,rec["payload"]))
    check(next(ev,None) is None and len(rows)==538, "Extra scores")
    report = {"usage":dict(usage)}
    for group in ("correct","restore","random_restore","all"):
        rr = [r for r in rows if group=="all" or r["group"]==group]
        stats = dict(n=len(rr), notified=sum(r["notified"] for r in rr))
        for method in ("bge","fusion"):
            stats[method] = {k:sum(r[method][k] for r in rr) for k in ("read","entered","missed","changed")}
        for arm in ARMS:
            stats[arm] = dict(encoded=sum(r["count"][arm] for r in rr))
            if arm!="full":
                stats[arm]["max_drift"] = max(r[arm]["max_drift"] for r in rr)
                for method in ("bge","fusion"):
                    stats[arm][method] = {k:sum(r[arm][method][k] for r in rr) for k in ("exact","prompt_exact")}
        report[group]=stats
    return rows, report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("data","run"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--verify",action="store_true")
    args=p.parse_args()
    rows, summary=evaluate(load_data(args.data),args.run/"events.jsonl")
    save_or_check(args.run, rows, summary, args.verify)
    print(json.dumps(summary,indent=2))
