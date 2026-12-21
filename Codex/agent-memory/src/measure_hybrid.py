"""Exhaustive comparisons for BGE and the deployed three-channel ranker."""
import argparse
from collections import Counter
import json
from math import log
from pathlib import Path
import random
from statistics import median
from time import perf_counter_ns

from event_protocol import load_events
from freeze_dense import ROOT, digest, inputs_hash
from hybrid_index import HybridIndex
from retrieval import DATA_SHA, load_data, passages, scale, words


def check(condition, context):
    if not condition:
        raise ValueError(context)


def frozen(path):
    source = load_events(path)
    check(source[0]["payload"]["dataset_sha256"] == DATA_SHA and
          source[-1]["event_type"] == "benchmark.completed", "Dense cache incomplete")
    sims = {p["qid"]: p for e in source if e["event_type"] == "similarity.frozen" and (p := e["payload"])}
    check(len(sims) == source[-1]["payload"]["questions"] == 470, "Cache coverage")
    check(sum(len(p["cosines"]) for p in sims.values()) == source[-1]["payload"]["pairs"], "Pair count")
    return sims


def reference_bm25(docs):
    # Independent of the incremental index. Recount document frequency at each edit.
    n = len(docs)
    if not n:
        return []
    avg = max(1., sum(d[0] for d in docs)/n)
    df = Counter(t for _, terms in docs for t, _ in terms)
    idf = {t: log((n+1)/(d+.5)) for t, d in df.items()}
    return [sum(idf[t]*f*2.5/(f+1.5*(.25+.75*size/avg)) for t, f in counts)
            for size, counts in docs]


class Rebuild:
    def __init__(self, question, groups, cosines, k=5):
        query = set(words(question))
        def doc(text):
            t = words(text)
            return len(t), sorted(Counter(word for word in t if word in query).items())
        self.flat, self.pairs, self.dense = [], [], []
        self.k = k
        j = 0
        for g in groups:
            self.flat.append([doc("\n".join(g[:n])) for n in range(1, len(g)+1)])
            self.pairs.append([doc(p) for p in g])
            self.dense.append(cosines[j:j+len(g)])
            j += len(g)

    def __call__(self, edits):
        keep = [(i, edits.get(i, len(g))) for i, g in enumerate(self.pairs) if edits.get(i, len(g))]
        if not keep:
            return {"bge": (), "fusion": ()}
        flat = reference_bm25([self.flat[i][n-1] for i, n in keep])
        pair = reference_bm25([d for i, n in keep for d in self.pairs[i][:n]])
        dense, local, slots = [], [], []
        offset = 0
        for i, n in keep:
            sims = self.dense[i][:n]
            dense.append(max(sims))
            slots.append((i, sims.index(dense[-1])))
            local.append(max(pair[offset:offset+n]))
            offset += n
        mix = [.55*d+.25*t+.20*s for d, t, s in zip(scale(dense), scale(local), scale(flat))]
        return {method: tuple(sorted(slots[j] for j in sorted(range(len(scores)),
                key=scores.__getitem__, reverse=True)[:self.k])) for method, scores in (("bge", dense), ("fusion", mix))}


def shortened(session):
    last = max(i for i, t in enumerate(session) if t["role"] == "user")
    return session[:last]


def excerpt(q, i, pair, trim):
    session = q["haystack_sessions"][i]
    if trim:
        session = shortened(session)
    return (q["haystack_dates"][i], "\n".join(t["content"] for t in session if t["role"]=="user")[:950],
            passages(session)[pair][:550])


def work(data, scores, repeats):
    old = {(p["question_id"], p["strategy"]): p for e in load_events(ROOT/"longmemeval_s/events.jsonl")
           if e["event_type"] == "memory.retrieval" and (p := e["payload"])}
    rows, times, base = [], [], []
    rng = random.Random(13911)
    for pos, q in enumerate(data):
        qid = q["question_id"]
        if qid.endswith("_abs"):
            continue
        groups = [passages(s) for s in q["haystack_sessions"]]
        frozen_row = scores[qid]
        check(inputs_hash(q["question"], groups) == frozen_row["inputs_sha256"], qid)
        sims = frozen_row["cosines"]
        index, ref = HybridIndex(q["question"], groups, sims), Rebuild(q["question"], groups, sims)
        initial = ref({})
        check(index.fused({})[0] == initial["fusion"] and index.dense_view({}) == initial["bge"], qid)
        for method, view in initial.items():
            h = old[qid, method]
            historical = tuple(sorted(zip(h["indices"][:5], h["pair_indices"][:5])))
            check(view == historical, ("Original differs", qid, method))
        base.append(dict(qid=qid, **initial))
        for mode in ("withdraw", "redact_last_exchange"):
            edits = []
            for i, g in enumerate(groups):
                n = 0 if mode == "withdraw" else len(g)-1
                if mode != "withdraw" and not n:
                    continue
                if n:
                    check(passages(shortened(q["haystack_sessions"][i])) == g[:-1], (qid, i))
                change = {i: n}
                edits.append(change)
                expected = ref(change)
                fusion, visits = index.fused(change)
                exhaustive, full = index.fused(change, True)
                dense = index.dense_view(change)
                check(fusion == expected["fusion"] == exhaustive and dense == expected["bge"],
                      ("Mismatch", qid, mode, i, expected, dense, fusion, exhaustive))
                row = dict(qid=qid, mode=mode, i=i, visits=visits, full=full)
                for method, new in (("bge", dense), ("fusion", fusion)):
                    prior = initial[method]
                    read = i in dict(prior)
                    membership = dict(new).keys() != dict(prior).keys()
                    changed = new != prior
                    if n and read and not changed:
                        j = dict(new)[i]
                        changed = excerpt(q, i, j, True) != excerpt(q, i, j, False)
                    # Distinguish a source-identity change from a bytewise change.
                    prompt_changed = changed and (
                        [excerpt(q, s, p, False) for s, p in prior] !=
                        [excerpt(q, s, p, s == i) for s, p in new])
                    row[method] = dict(view=new, read=read, membership=membership,
                        changed=changed, prompt_changed=prompt_changed, missed=changed and not read)
                rows.append(row)
            if not repeats or not edits:
                continue
            for full in (False, True):
                index.fused(edits[0], full)
            for repeat in range(repeats):
                order = [False, True]
                rng.shuffle(order)
                tm = dict(qid=qid, mode=mode, repeat=repeat, n=len(edits))
                for full in order:
                    start = perf_counter_ns()
                    for spec in edits:
                        index.fused(spec, full)
                    tm["full" if full else "bounded"] = perf_counter_ns()-start
                times.append(tm)
        if len(base)%50 == 0:
            print(len(base), "questions", len(rows), "edits", flush=True)
    return base, rows, times


def summarize(base, rows, times):
    summary = {"questions": len(base)}
    check(len(base) == len({r["qid"] for r in base}) == 470, "Initial coverage")
    for mode, n in (("withdraw", 22419), ("redact_last_exchange", 20976)):
        group = [r for r in rows if r["mode"] == mode]
        check(len(group) == len({(r["qid"], r["i"]) for r in group}) == n, mode)
        record = dict(n=n, visits=sum(r["visits"] for r in group), full=sum(r["full"] for r in group))
        for method in ("bge", "fusion"):
            record[method] = {key: sum(r[method][key] for r in group)
                              for key in ("read", "membership", "changed", "prompt_changed", "missed")}
            record[method]["questions_with_misses"] = len({r["qid"] for r in group if r[method]["missed"]})
        cost = [r for r in times if r["mode"] == mode]
        expected = Counter(r["qid"] for r in group)
        check(len(cost) == 3*len(expected) and {(r["qid"],r["repeat"]): r["n"] for r in cost} ==
              {(qid, j): m for qid, m in expected.items() for j in range(3)}, "Timing coverage")
        for key in ("full", "bounded"):
            record[key+"_ms"] = [sum(r[key] for r in cost if r["repeat"] == j)/1e6 for j in range(3)]
            record[key+"_median_ms"] = median(record[key+"_ms"])
        summary[mode] = record
    return summary


def main(args):
    base, rows, times = work(load_data(args.data), frozen(args.cache), 0 if args.verify else 3)
    if args.verify:
        times = list(map(json.loads, (args.output/"timings.jsonl").read_text(encoding="utf8").splitlines()))
    else:
        args.output.mkdir(parents=True, exist_ok=False)
    report = summarize(base, rows, times)
    report["cache_sha256"] = digest(args.cache)
    for name, obj in (("initial.jsonl", base), ("cases.jsonl", rows), ("timings.jsonl", times),
                      ("summary.json", report)):
        text = json.dumps(obj, indent=2) if name.endswith(".json") else "".join(json.dumps(r)+"\n" for r in obj)
        path = args.output/name
        if args.verify:
            check(path.read_text(encoding="utf8")==text, name)
        else:
            with path.open("x", encoding="utf8") as f:
                f.write(text)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("data", "cache", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    main(parser.parse_args())
