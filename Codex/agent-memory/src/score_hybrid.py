"""Reconcile frozen retrieval inputs, single-sample Qwen calls and publications."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random

from event_protocol import EventLogger, load_events
from freeze_dense import digest, ROOT
from hybrid_reader import cases, finish, fingerprint, project, select
from measure_hybrid import check, frozen, summarize
from retrieval import DATA_SHA, load_data
from score_omission import differences
from score_sources import save_or_check


def lines(path):
    return list(map(json.loads, path.read_text(encoding="utf8").splitlines()))


def check_tables(folder, cache):
    tables = [lines(folder/(k+".jsonl")) for k in ("initial", "cases", "timings")]
    report = summarize(*tables)
    report["cache_sha256"] = digest(cache)
    check(report == json.loads((folder/"summary.json").read_text(encoding="utf8")), "Hybrid totals")
    base = {r["qid"]: r for r in tables[0]}
    for row in tables[1]:
        check(0 <= row["visits"] <= row["full"], "Score count")
        for method in ("bge", "fusion"):
            m = row[method]
            before = dict(base[row["qid"]][method])
            after = dict(m["view"])
            check(len(after)==5 and m["membership"] == (before.keys()!=after.keys()) and
                  m["read"] == (row["i"] in before) and m["missed"] == (m["changed"] and not m["read"]),
                  "Read-set indicators")
            if row["mode"] == "withdraw":
                check(row["i"] not in after and m["changed"] == (before != after), "Deleted session read")
    return report


def score(data, path, cache, edits):
    ev = load_events(path)
    header = ev[0]["payload"]
    chosen = select(edits)
    check(ev[-1]["event_type"] == "benchmark.completed" and ev[-1]["payload"]["edits"] == 24, "Partial trial")
    check(header["selected"] == chosen and header["dataset_sha256"] == DATA_SHA and
          header["cases_sha256"] == digest(edits) and header["cache_sha256"] == digest(cache), "Data provenance")
    qmap = {q["question_id"]: q for q in data}
    grouped, started = defaultdict(list), {}
    for e in ev:
        typ, p = e["event_type"], e["payload"]
        if "operation_id" in p:
            op = p["operation_id"]
            name, status = typ.rsplit(".", 1)
            if status == "started":
                check(op not in started, "Duplicate call")
                started[op] = name
            else:
                check(status == "completed" and started.pop(op) == name, "Failed model operation")
        if "pos" in p:
            grouped[p["pos"]].append(e)
        elif typ.startswith("model.call"):
            raise ValueError("Unattributed model generation")
    check(not started and sorted(grouped)==list(range(24)), "Incomplete operations")
    initial, rows, rng = {}, [], random.Random(3551)
    for pos, (item, before, after, first, view) in enumerate(cases(qmap, frozen(cache), chosen)):
        qid = item["qid"]
        events = grouped[pos]
        check(all(all(e["payload"][k] == v for k, v in item.items()) for e in events), "Wrong case")
        def gather(typ):
            return [e["payload"] for e in events if e["event_type"] == typ]
        init = gather("reader.initial")
        first_visit = qid not in initial
        check(len(init) == int(first_visit), "Initial coverage")
        if first_visit:
            check(init[0]["prompt"] == fingerprint(before), "Initial prompt")
            initial[qid] = init[0]["answer"]
        baseline = initial[qid]
        store, stale = project(EventLogger(), before, first, baseline, after, view)
        check(len(gather("memory.publish.rejected")) == int(stale), "Missing stale rejection")
        outs = gather("reader.output")
        order = ["cold", "warm", "indexed"]
        rng.shuffle(order)
        check([o["arm"] for o in outs] == order, "Generation order")
        expected = (["initial"] if first_visit else []) + [o["arm"] for o in outs if not o["hit"]]
        calls = gather("model.call.completed")
        check([c["arm"] for c in calls] == expected and all(c["batch_size"] == 1 and
              c["max_new_tokens"] == 48 and c["model"] == "Qwen2.5-7B-Instruct" for c in calls), "Usage")
        cost = {c["arm"]: [c["prompt_tokens"], c["completion_tokens"]] for c in calls}
        answers = {}
        for o in outs:
            arm = o["arm"]
            check(o["prompt"] == fingerprint(after) and tuple(map(tuple, o["view"])) == view, "New input")
            check(o["hit"] == (arm != "cold" and not stale), "Invalid reuse")
            check(not o["hit"] or o["answer"] == baseline, "Cached text mismatch")
            answers[arm] = o["answer"]
        finish(store, stale, answers["indexed"])
        writes = gather("memory.write")
        check([w["text"] for w in writes if w["key"]=="A/answer"] ==
              [baseline]+([answers["indexed"]] if stale else []), "Answer publication")
        check([w["text"] for w in writes if w["key"]=="A/draft"][-1] == "Draft: "+answers["indexed"],
              "Draft publication")
        check(gather("memory.retrieval")[-1]["hits"] == {"B/independent": baseline}, "Independent answer")
        rows.append({**item, "cost": cost, "input_changed": stale, "warm_exact": answers["warm"] == answers["cold"],
                     "indexed_exact": answers["indexed"] == answers["cold"],
                     "previous_exact": baseline == answers["cold"], **differences(baseline, answers["cold"])})
    report = {"n": len(rows), "questions": len(initial)}
    for arm in ("initial", "cold", "warm", "indexed"):
        usage = [r["cost"][arm] for r in rows if arm in r["cost"]]
        report[arm] = dict(calls=len(usage), prompt=sum(c[0] for c in usage), completion=sum(c[1] for c in usage),
                           tokens=sum(sum(c) for c in usage))
    for group in ("direct", "indirect", "stable", "all"):
        rr = [r for r in rows if r["role"]==group or group=="all"]
        report[group] = dict(n=len(rr), **{key:sum(r[key] for r in rr) for key in
                         ("input_changed", "indexed_exact", "warm_exact", "previous_exact", "changed", "numbers_changed")})
    return rows, report


def audit(data, root=ROOT/"retraction", verify=True):
    cache, folder, reader = root/"dense_cache/events.jsonl", root/"hybrid", root/"hybrid_reader"
    report = check_tables(folder, cache)
    rows, result = score(data, reader/"events.jsonl", cache, folder/"cases.jsonl")
    save_or_check(reader, rows, result, verify)
    return {"hybrid_edits": sum(report[m]["n"] for m in ("withdraw", "redact_last_exchange")),
            "reader": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(load_data(args.data), args.root, args.verify), indent=2))
