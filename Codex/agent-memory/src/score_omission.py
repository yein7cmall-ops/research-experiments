"""Audit paired free-text interventions and replay actual answers through Store."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from statistics import mean
import random

from event_protocol import EventLogger, load_events
from infer_sources import ROOT, digest, inputs
from omit_source import trials
from read_public import normalized
from retrieval import DATA_SHA, load_data
from score_sources import check, save_or_check
from semantic_memory import Store


def differences(a, b):
    def digits(text):
        return set(re.findall(r"\d+(?:[.:,/]\d+)*", text))
    u, v = (Counter(normalized(t).split()) for t in (a, b))
    f1 = 2*sum((u & v).values()) / max(1, sum(u.values()) + sum(v.values()))
    return {"changed": normalized(a) != normalized(b), "numbers_changed": digits(a) != digits(b),
            "f1": round(f1, 6), "low_overlap": f1 < .80}


def evidence_replay(texts, baseline, changed, omit, order, original_prompt, reduced_prompt):
    # Text is only available with all recorded inputs. No counterfactual answers
    # are materialized until the old read set has been invalidated and checked.
    store = Store(EventLogger())
    names = ["R/"+str(i) for i in range(1, 6)]
    for key, text in zip(names, texts, strict=True):
        store.write(key, text)
    capture = store.read_inputs([names[i-1] for i in order])
    check(original_prompt.startswith("\n\n".join(node.text for _, node in capture)+"\nToday: "),
          "Original context reconstruction")
    check(store.publish_answer("A/answer", baseline, capture), "Initial publish")
    store.write("A/draft", "Draft: {0}", ["A/answer"])
    store.write("B/copy", texts[omit-1])
    store.write("B/note", "Other: {0}", ["B/copy"])
    old = store.export()
    store.forget(names[omit-1])
    check(not store.retrieve("A"), "Old answer or draft still visible")
    check(not store.publish_answer("A/answer", baseline, capture), "Stale publish")
    kept = [names[i-1] for i in order if i != omit]
    fresh = store.read_inputs(kept)
    check(reduced_prompt.startswith("\n\n".join(node.text for _, node in fresh)+"\nToday: "),
          "Changed context reconstruction")
    check(store.publish_answer("A/answer", changed, fresh), "Fresh publish")
    store.write("A/draft", "Draft: {0}", ["A/answer"])
    state = store.export()
    check(set(state) == set(old)-{names[omit-1]}, "Wrong active keys")
    check(all(state[k] == old[k] for k in kept+["B/copy", "B/note"]), "Unrelated write")
    check(state["A/answer"]["provenance"] == tuple((k, 1) for k in kept)
          and state["A/draft"]["provenance"] == (("A/answer", 2),)
          and state["A/answer"]["version"] == state["A/draft"]["version"] == 2
          and store.retrieve("A") == {"A/answer": changed, "A/draft": "Draft: "+changed},
          "Published answer differs from reader replay")


def read_trial(path):
    events = load_events(path)
    part = path.parent/"continuation"/"events.jsonl"
    previous = 0
    if part.exists():
        second = load_events(part)
        h = second[0]["payload"]
        previous = h["previous"]
        check(h["prior_sha256"] == digest(path) and h["prior_run"] == events[0]["run_id"] and
              h["backfill"] is False and h["seed"] == 41697 and h["dataset_sha256"] == DATA_SHA and
              h["reader_sha256"] == events[0]["payload"]["reader_sha256"], "Continuation identity")
        check(events[-1]["event_type"] == "model.call.started" and
              events[-1]["payload"]["qid"] == next(e["payload"]["qid"] for e in second
              if e["event_type"] == "model.call.started"), "Interrupted question not replayed")
        check(sum(e["event_type"] == "model.call.completed" for e in events) == previous and
              sum(e["event_type"] == "omission.answered" for e in events) == 7*previous, "Broken prefix")
        check([e["payload"]["model"] for e in events if e["event_type"] == "model.load.completed"] ==
              [e["payload"]["model"] for e in second if e["event_type"] == "model.load.completed"],
              "Model identity")
        events = events[:-1]+second
    check(events[-1]["event_type"] == "benchmark.completed" and events[-1]["payload"] ==
          {"questions": 72-previous, "outputs": (72-previous)*7}, "Incomplete trial")
    opened = {}
    for e in events:
        p = e["payload"]
        if "operation_id" in p:
            kind, status = e["event_type"].rsplit(".", 1)
            key = (e["run_id"], p["operation_id"])
            if status == "started":
                check(key not in opened, "Repeated start")
                opened[key] = kind
            else:
                check(status == "completed" and opened.pop(key) == kind, "Missing generation")
    check(not opened, "Unpaired calls")
    return events, previous


def paired_difference(rows, field):
    # Pooled risk difference with whole-question resampling.
    groups = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        off = 0 if r["annotated"] else 2
        groups[r["qid"]][off] += int(r[field])
        groups[r["qid"]][off+1] += 1
    def diff(blocks):
        a, b, c, d = map(sum, zip(*blocks))
        return a/b - c/d
    rng = random.Random(6381)
    values = list(groups.values())
    draws = sorted(diff(rng.choices(values, k=len(values))) for _ in range(3000))
    return dict(difference=diff(values), ci95=[draws[75], draws[2924]])


def results(data, source_path, path):
    src = {r["qid"]: r for r in map(json.loads, source_path.read_text(encoding="utf-8").splitlines())
           if r["category"] == "knowledge-update"}
    events, previous = read_trial(path)
    first = events[0]["payload"]
    check(first["dataset_sha256"] == DATA_SHA and first["reader_sha256"] ==
          digest(ROOT/"official/full_qwen/events.jsonl") and first["backfill"] is False, "Wrong source")
    calls = [e["payload"] for e in events if e["event_type"] == "model.call.completed"]
    outputs = [e["payload"] for e in events if e["event_type"] == "omission.answered"]
    check(len(calls) == len(src) == 72 and len(outputs) == 504 and
          all(c["batch_size"] == 7 and c["max_new_tokens"] == 48 for c in calls), "Incomplete calls")
    texts, frozen = defaultdict(list), {}
    qmap = {q["question_id"]: q for q in data}
    for p in inputs(data):
        if p["qid"] in src:
            date = qmap[p["qid"]]["haystack_dates"][p["idx"]]
            texts[p["qid"]].append(date+"\nUser history: "+p["history"]+
                    "\nRelevant exchange (user first): "+p["snippet"])
            frozen[p["qid"]] = p["answer"]
    rows, dup, prior = [], [], []
    for pos, (qid, prompts, recs) in enumerate(trials(data)):
        check(qid == calls[pos]["qid"], "Wrong trial order")
        z = {}
        for actual, wanted in zip(outputs[pos*7:(pos+1)*7], recs, strict=True):
            check(actual["qid"] == qid and all(actual[k] == v for k, v in wanted.items()),
                  "Omission or prompt mismatch")
            z[actual["omit"]] = actual["answer"]
        check(set(z) == set(range(-1, 6)), "Omission coverage")
        dup.append(z[-1] == z[0])
        prior.append(z[0] == frozen[qid])
        original = next(r["indices"] for r in recs if r["omit"] == 0)
        order = sorted(range(1, 6), key=lambda i: original[i-1])
        by_omit = {r["omit"]: p[1]["content"] for r, p in zip(recs, prompts, strict=True)}
        for rank in range(1, 6):
            evidence_replay(texts[qid], z[0], z[rank], rank, order, by_omit[0], by_omit[rank])
            rows.append(dict(qid=qid, rank=rank, annotated=rank in src[qid]["gold"],
                        duplicate_equal=dup[-1], prior_equal=prior[-1],
                        priorities={arm: order.index(rank)+1 for arm, order in src[qid]["order"].items()},
                        **differences(z[0], z[rank])))
    check(len(rows) == 360, "Missing interventions")
    summary = dict(questions=len(src), interventions=len(rows), duplicates_equal=sum(dup),
                   interrupted_batches=int(bool(previous)), prefix_batches=previous,
                   prior_equal=sum(prior), replay_verified=len(rows),
                   usage={k: sum(c[k] for c in calls) for k in ("prompt_tokens", "completion_tokens")})
    for name, subset in (("all", rows), ("annotated", [r for r in rows if r["annotated"]]),
                         ("unannotated", [r for r in rows if not r["annotated"]]),
                         ("prior_equal", [r for r in rows if r["prior_equal"]])):
        summary["subset_"+name] = {"n": len(subset),
            **{key: sum(r[key] for r in subset) for key in ("changed", "numbers_changed", "low_overlap")},
            "mean_f1": round(mean(r["f1"] for r in subset), 6) if subset else None}
    for arm in rows[0]["priorities"]:
        summary[arm] = {}
        for k in range(1, 6):
            missed = [r for r in rows if r["priorities"][arm] > k]
            summary[arm][str(k)] = dict(skipped=len(missed), **{
                key: sum(r[key] for r in missed) for key in ("annotated", "changed", "numbers_changed", "low_overlap")})
    summary["annotated_minus_other"] = {field: paired_difference(rows, field)
        for field in ("changed", "numbers_changed", "low_overlap")}
    return rows, summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("data", "sources", "run"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, summary = results(load_data(args.data), args.sources/"decisions.jsonl", args.run/"events.jsonl")
    save_or_check(args.run, rows, summary, args.verify)
    print(json.dumps(summary, indent=2))
