"""Exhaustive session withdrawals and last-exchange redactions on public histories."""
from collections import Counter
import argparse
import json
from pathlib import Path
import random
from statistics import median
from time import perf_counter_ns

from event_protocol import EventLogger
from impact_index import ImpactIndex, vector
from retrieval import load_data, passages, words
from retrieval_retraction import rank
from semantic_memory import Store


def exercise(before, after):
    # A membership change outside the visible read set must still invalidate
    # a pending publication. This projection carries indices, not a QA answer.
    store = Store(EventLogger())
    store.write("Q/view", json.dumps(before))
    old = store.read_inputs(["Q/view"])
    store.write("Q/input", "Reader context {0}", ["Q/view"])
    store.correct("Q/view", json.dumps(after), "selective")
    if store.publish_answer("Q/answer", "late", old):
        raise ValueError("Obsolete retrieval accepted")
    if store.retrieve("Q")["Q/input"] != "Reader context "+json.dumps(after):
        raise ValueError("Retrieval projection did not change")


def run(data, reference, repeats):
    base = {(r["qid"], r["omitted"]): r for r in
            map(json.loads, reference.read_text(encoding="utf-8").splitlines())}
    rng = random.Random(719)
    rows, timings = [], []
    for q in data:
        qid = q["question_id"]
        if qid.endswith("_abs"):
            continue
        groups = [passages(s) for s in q["haystack_sessions"]]
        docs = ["\n".join(g) for g in groups]
        idx = ImpactIndex(q["question"], docs)
        counts = [Counter(dict(zip(idx.terms, v))) for _, v in idx.docs]
        sizes = [size for size, _ in idx.docs]
        ids = list(range(idx.n))
        for mode in ("withdraw", "redact_last_exchange"):
            probes = []
            for i in ids:
                baseline = base[qid, i]
                if list(idx.read) != baseline["before"]:
                    raise ValueError("Baseline query differs")
                if mode == "withdraw":
                    new = None
                    ref = baseline["rebuilt"]
                else:
                    if len(groups[i]) < 2:
                        continue
                    shortened = "\n".join(groups[i][:-1])
                    new = vector(shortened, idx.terms)
                    # Reconstruct the whole ranking from the remaining tokens.
                    changed_counts, changed_sizes = counts.copy(), sizes.copy()
                    raw = words(shortened)
                    changed_counts[i], changed_sizes[i] = Counter(raw), len(raw)
                    ref = sorted(rank(changed_counts, changed_sizes, ids, idx.terms))
                chosen, visited = idx.probe(i, new)
                if list(chosen) != ref or chosen != idx.full(i, new):
                    raise ValueError(("Rebuild mismatch", qid, mode, i))
                hidden = chosen != idx.read and i not in idx.read
                if hidden:
                    exercise(idx.read, chosen)
                rows.append(dict(qid=qid, mode=mode, idx=i, chosen=chosen, was_read=i in idx.read,
                                 membership_changed=chosen != idx.read, missed_by_readset=hidden,
                                 visits=visited, available=idx.n-(new is None)))
                probes.append((i, new))
            if not probes or not repeats:
                continue
            for method in (idx.full, idx.probe):
                method(*probes[0])
            for repeat in range(repeats):
                methods = [idx.full, idx.probe]
                rng.shuffle(methods)
                row = dict(qid=qid, mode=mode, repeat=repeat, n=len(probes))
                for method in methods:
                    t = perf_counter_ns()
                    for params in probes:
                        method(*params)
                    row[method.__name__] = perf_counter_ns()-t
                timings.append(row)
    summary = {}
    for mode in ("withdraw", "redact_last_exchange"):
        selected = [r for r in rows if r["mode"] == mode]
        summary[mode] = dict(n=len(selected), questions=len({r["qid"] for r in selected}),
            invalidations=sum(r["was_read"] or r["membership_changed"] for r in selected),
            **{key: sum(r[key] for r in selected) for key in
               ("was_read", "membership_changed", "missed_by_readset", "visits", "available")})
    return rows, timings, summary


def timing_summary(timings, count):
    result = {}
    for mode in ("withdraw", "redact_last_exchange"):
        group = [r for r in timings if r["mode"] == mode]
        totals = {}
        for key in ("probe", "full"):
            totals[key] = [sum(r[key] for r in group if r["repeat"] == j)/1e6 for j in range(count)]
            totals[key+"_median_ms"] = median(totals[key])
        result[mode] = totals
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("data", "reference", "output"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, timings, summary = run(load_data(args.data), args.reference, 0 if args.verify else 5)
    if args.verify:
        timings = list(map(json.loads, (args.output/"timings.jsonl").read_text(encoding="utf-8").splitlines()))
        by_query = Counter((r["qid"], r["mode"]) for r in rows)
        observed = {(r["qid"], r["mode"], r["repeat"]): r["n"] for r in timings}
        if len(observed) != len(timings) or observed != {
                (q, m, j): n for (q, m), n in by_query.items() for j in range(5)}:
            raise ValueError("Timing coverage")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
    summary["timings"] = timing_summary(timings, 5)
    for name, text in (("cases.jsonl", "".join(json.dumps(r)+"\n" for r in rows)),
                       ("timings.jsonl", "".join(json.dumps(r)+"\n" for r in timings)),
                       ("summary.json", json.dumps(summary, indent=2))):
        path = args.output/name
        if args.verify:
            if path.read_text(encoding="utf-8") != text:
                raise ValueError(path)
        else:
            with path.open("x", encoding="utf-8") as stream:
                stream.write(text)
    print(summary)
