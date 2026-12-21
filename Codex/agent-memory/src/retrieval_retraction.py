"""Delete every session once. Test BM25 read-set invalidation against a fresh corpus."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from event_protocol import load_events
from retrieval import DATA_SHA, load_data, passages, words


def rank(counts, lengths, live, terms):
    # Independent reference with new corpus size, mean length and document frequencies.
    avg = max(1., sum(lengths[i] for i in live)/len(live))
    idf = {t: math.log((len(live)+1)/(sum(counts[i][t] > 0 for i in live)+.5)) for t in terms}
    def value(i):
        return sum(idf[t]*counts[i][t]*2.5/(counts[i][t]+1.5*(.25+.75*lengths[i]/avg))
                   for t in terms)
    return sorted(live, key=value, reverse=True)[:5]


class IndexedQuery:
    def __init__(self, counts, lengths, terms):
        self.n, self.total = len(counts), sum(lengths)
        self.lengths = lengths
        self.avg = max(1., self.total/self.n)
        self.post = {t: {i: doc[t] for i, doc in enumerate(counts) if doc[t]} for t in terms}
        self.df = {t: len(group) for t, group in self.post.items()}
        self.idf = {t: math.log((self.n+1)/(d+.5)) for t, d in self.df.items()}
        self.before = self.score(None, self.avg, self.idf)
        self.order = sorted(self.before, key=self.before.get, reverse=True)

    def score(self, omit, avg, weights):
        result = {i: 0. for i in range(self.n) if i != omit}
        for term, group in self.post.items():
            for i, count in group.items():
                if i != omit:
                    result[i] += weights[term]*count*2.5/(count+1.5*(.25+.75*self.lengths[i]/avg))
        return result

    def remove(self, omit):
        avg = max(1., (self.total-self.lengths[omit])/(self.n-1))
        freq = {t: self.df[t]-(omit in group) for t, group in self.post.items()}
        weights = {t: math.log(self.n/(d+.5)) for t, d in freq.items()}
        ratios = [weights[t]/self.idf[t] for t, d in freq.items() if d]
        if ratios and omit not in self.order[:5]:
            # Each nonnegative surviving term contribution is scaled by an IDF ratio
            # times (a+b/avg_old)/(a+b/avg_new), where a>0 and b>=0.
            low = min(ratios)*min(1., avg/self.avg)
            high = max(ratios)*max(1., avg/self.avg)
            if self.before[self.order[4]]*low > self.before[self.order[5]]*high + 1e-10:
                return sorted(self.order[:5]), True
        scores = self.score(omit, avg, weights)
        return sorted(sorted(scores, key=scores.get, reverse=True)[:5]), False


def evaluate(data, trace):
    events = load_events(trace)
    if events[0]["payload"]["dataset_sha256"] != DATA_SHA or events[-1]["event_type"] != "benchmark.completed":
        raise ValueError("Unexpected baseline")
    prior = {e["payload"]["question_id"]: e["payload"]["indices"][:5] for e in events
             if e["event_type"] == "memory.retrieval" and e["payload"]["strategy"] == "bm25"}
    rows = []
    for q in data:
        qid = q["question_id"]
        if qid.endswith("_abs"):
            continue
        terms = sorted(set(words(q["question"])))
        counts, lengths = [], []
        for session in q["haystack_sessions"]:
            tokens = words("\n".join(passages(session)))
            lengths.append(len(tokens))
            raw = Counter(tokens)
            counts.append(Counter({t: raw[t] for t in terms if raw[t]}))
        ids = list(range(len(counts)))
        index = IndexedQuery(counts, lengths, terms)
        before = sorted(rank(counts, lengths, ids, terms))
        if before != sorted(prior[qid]) or before != sorted(index.order[:5]):
            raise ValueError(("Initial ranking mismatch", qid))
        for i in ids:
            picked, certified = index.remove(i)
            rebuilt = sorted(rank(counts, lengths, [j for j in ids if j != i], terms))
            if picked != rebuilt or (certified and picked != before):
                raise ValueError(("Unsafe reuse", qid, i))
            rows.append(dict(qid=qid, omitted=i, before=before, rebuilt=rebuilt,
                             indexed=picked, certified=certified))
    if len({r["qid"] for r in rows}) != 470:
        raise ValueError("Missing queries")
    misses = [r for r in rows if r["omitted"] not in r["before"] and r["before"] != r["rebuilt"]]
    summary = dict(questions=470, edits=len(rows), read=sum(r["omitted"] in r["before"] for r in rows),
                   changed=sum(r["before"] != r["rebuilt"] for r in rows),
                   missed_by_readset=len(misses), queries_with_misses=len({r["qid"] for r in misses}),
                   certified=sum(r["certified"] for r in rows), indexed_matches=len(rows))
    return rows, summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for key in ("data", "trace", "output"):
        p.add_argument("--"+key, type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, summary = evaluate(load_data(args.data), args.trace)
    if not args.verify:
        args.output.mkdir(parents=True, exist_ok=False)
    for name, text in (("cases.jsonl", "".join(json.dumps(r)+"\n" for r in rows)),
                       ("summary.json", json.dumps(summary, indent=2))):
        path = args.output/name
        if args.verify:
            if path.read_text(encoding="utf-8") != text:
                raise ValueError(path)
        else:
            with path.open("x", encoding="utf-8") as stream:
                stream.write(text)
    print(summary)
