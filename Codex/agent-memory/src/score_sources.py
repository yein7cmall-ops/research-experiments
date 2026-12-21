"""Predict evidence in the actual read set. Hold out one question type at a time."""
from collections import defaultdict
import argparse
import json
import math
from pathlib import Path
from statistics import mean

from event_protocol import load_events
from infer_sources import ROOT, digest, features, inputs
from retrieval import DATA_SHA, load_data, paired_ci


def check(ok, label):
    if not ok:
        raise ValueError(label)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def fit(rows):
    # L2-regularized logistic regression by Newton's method, no dependencies.
    n = len(rows[0][0])
    w = [0.0]*n
    for _ in range(15):
        h = [[float(i == j) for i in range(n)]+[-w[j]] for j in range(n)]
        h[0][0], h[0][-1] = 0., 0.
        for x, y in rows:
            p = 1/(1+math.exp(-dot(x, w)))
            for i, r in enumerate(h):
                t = p*(1-p)*x[i]
                for j in range(n):
                    r[j] += t*x[j]
                r[-1] += (y-p)*x[i]
        for i, pivot in enumerate(h):
            scale = pivot[i]
            pivot[:] = [v/scale for v in pivot]
            for j, r in enumerate(h):
                if i != j:
                    factor = r[i]
                    for k in range(i, n+1):
                        r[k] -= factor*pivot[k]
        step = [r[-1] for r in h]
        w = [v+d for v, d in zip(w, step)]
        if max(map(abs, step)) < 1e-7:
            break
    return w


def vector(p, with_answer):
    qh, qe, ah, ae = p["scores"]
    ql, al = p["lexical"]
    return [1., 1/p["rank"], qh/10, qe/10, ql]+([ah/10, ae/10, al] if with_answer else [])


def rank_questions(data, scores):
    byid = {q["question_id"]: q for q in data if not q["question_id"].endswith("_abs")}
    ref = {k: set(q["answer_session_ids"]) for k, q in byid.items()}
    observed = {k: [q["haystack_session_ids"][p["idx"]] for p in scores[k]] for k, q in byid.items()}
    check(all(len(set(s)) == 5 for s in observed.values()), "Duplicate session in read set")
    groups = sorted({q["question_type"] for q in byid.values()})
    rows, folds = [], {}
    for category in groups:
        test = [k for k in byid if byid[k]["question_type"] == category]
        held_sources = set.union(*(ref[k] for k in test))
        train = [k for k in byid if byid[k]["question_type"] != category and
                 held_sources.isdisjoint(ref[k] | set(observed[k]))]
        models = {}
        for name, use in (("question", False), ("question_answer", True)):
            models[name] = fit([(vector(p, use), int(s in ref[k])) for k in train
                                for p, s in zip(scores[k], observed[k], strict=True)])
        folds[category] = dict(train=len(train), test=len(test), excluded=len(byid)-len(train)-len(test),
                               weights=models)
        for k in test:
            rr = scores[k]
            gold = [i for i, s in enumerate(observed[k], 1) if s in ref[k]]
            order = {"fusion": list(range(1, 6))}
            for name, w in models.items():
                order[name] = sorted(range(1, 6), reverse=True,
                                     key=lambda i: dot(vector(rr[i-1], name=="question_answer"), w))
            rows.append(dict(qid=k, category=category, total=len(ref[k]), gold=gold, order=order))
    return rows, folds


def compute(data, trace):
    events = load_events(trace)
    first = events[0]["payload"]
    check(first["dataset_sha256"] == DATA_SHA and
          first["reader_sha256"] == digest(ROOT/"official/full_qwen/events.jsonl"), "Input trace changed")
    check(events[-1]["event_type"] == "benchmark.completed" and events[-1]["payload"]["items"] == 2500,
          "Missing source scores")
    vals = [e["payload"] for e in events if e["event_type"] == "evidence.scored"]
    scores = defaultdict(list)
    for x, p in zip(inputs(data), vals, strict=True):
        check(p == features(x, p["scores"]) and len(p["scores"]) == 4
              and all(math.isfinite(v) for v in p["scores"]), "Excerpt mismatch")
        scores[p["qid"]].append(p)
    rows, folds = rank_questions(data, scores)
    check(len(rows) == 470, "Question coverage")
    calls = [e["payload"] for e in events if e["event_type"] == "model.rerank.completed"]
    check(sum(c["items"] for c in calls) == 10000, "Cross-encoder coverage")
    summary = dict(folds=folds, encoder=dict(pairs=10000, calls=len(calls),
                   tokens=sum(c["input_tokens"] for c in calls), ms=round(sum(c["latency_ms"] for c in calls), 3)))
    for cat in ["all"]+list(folds):
        subset = [r for r in rows if cat == "all" or r["category"] == cat]
        report = dict(n=len(subset), references=sum(r["total"] for r in subset),
                      read_references=sum(len(r["gold"]) for r in subset))
        for arm in rows[0]["order"]:
            report[arm] = {}
            for k in (1, 2, 3, 4, 5):
                counts = [len(set(r["order"][arm][:k]) & set(r["gold"])) for r in subset]
                report[arm][str(k)] = dict(selected=len(subset)*k, hits=sum(counts),
                    complete=sum(n == r["total"] for r, n in zip(subset, counts)))
        if cat in ("all", "knowledge-update"):
            diffs = [len(set(r["order"]["question_answer"][:2]) & set(r["gold"]))
                     -len(set(r["order"]["fusion"][:2]) & set(r["gold"])) for r in subset]
            report["delta_hits_per_question_at_2"] = dict(mean=mean(diffs), ci95=paired_ci(diffs))
        summary[cat] = report
    return rows, summary


def save_or_check(folder, rows, summary, verify):
    files = {"decisions.jsonl": "".join(json.dumps(r)+"\n" for r in rows),
             "summary.json": json.dumps(summary, indent=2)}
    for file, content in files.items():
        path = folder/file
        if verify:
            check(path.read_text(encoding="utf-8") == content, f"Mismatch: {path}")
        else:
            with path.open("x", encoding="utf-8") as f:
                f.write(content)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True, type=Path)
    p.add_argument("--run", required=True, type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, summary = compute(load_data(args.data), args.run/"events.jsonl")
    save_or_check(args.run, rows, summary, args.verify)
    for k in ("encoder", "all", "knowledge-update"):
        print(k, summary[k])
