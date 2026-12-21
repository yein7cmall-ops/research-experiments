"""Compare all rankers with identical date/user/exchange excerpt construction."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from event_protocol import load_events
from freeze_dense import ROOT, inputs_hash
from measure_hybrid import check, frozen, excerpt
from retrieval import load_data, passages
from score_sources import save_or_check


def evaluate(data, root):
    cached = frozen(root/"dense_cache/events.jsonl")
    original = {(p["question_id"], p["strategy"]): p for e in load_events(ROOT/"longmemeval_s/events.jsonl")
                if e["event_type"] == "memory.retrieval" and (p := e["payload"])}
    def edits(folder):
        with (root/folder/"cases.jsonl").open(encoding="utf8") as stream:
            for line in stream:
                yield json.loads(line)

    bm = {(r["qid"], r["mode"], r["idx"]): r["chosen"] for r in edits("impact")}
    qmap = {q["question_id"]: q for q in data}
    rows = []
    prev = None
    for row in edits("hybrid"):
        qid, mode, i = row["qid"], row["mode"], row["i"]
        if prev != qid:
            q = qmap[qid]
            groups = [passages(s) for s in q["haystack_sessions"]]
            sims = cached[qid]["cosines"]
            check(inputs_hash(q["question"], groups) == cached[qid]["inputs_sha256"], "Input digest")
            pair, shorter, offset = [], [], 0
            for j, g in enumerate(groups):
                s = sims[offset:offset+len(g)]
                pair.append(s.index(max(s)))
                shorter.append(s.index(max(s[:-1])) if len(s)>1 else None)
                offset += len(g)
            views, old_text = {}, {}
            for method in ("bm25", "bge", "fusion"):
                h = original[qid, method]
                views[method] = sorted(h["indices"][:5])
                check([pair[j] for j in h["indices"][:5]] == h["pair_indices"][:5], "Original pair")
                old_text[method] = [excerpt(q, j, pair[j], False) for j in views[method]]
            prev = qid
        record = dict(qid=qid, mode=mode, i=i)
        for method in ("bm25", "bge", "fusion"):
            old = views[method]
            if method == "bm25":
                now = bm.pop((qid, mode, i))
            else:
                now = [j for j, _ in row[method]["view"]]
            read = i in old
            changed = False
            if now != old or i in now:
                check(mode != "withdraw" or i not in now, "Withdrawn ID")
                new_text = [excerpt(q, j, shorter[j] if j==i else pair[j], j==i) for j in now]
                changed = new_text != old_text[method]
            if method != "bm25":
                check(changed == row[method]["prompt_changed"], ("Projection mismatch", qid, mode, i))
            record[method] = dict(read=read, changed=changed, missed=changed and not read,
                                  unnecessary=read and not changed)
        rows.append(record)
    check(not bm and len(rows)==43395, "Paired edit coverage")
    summary = {}
    for mode in ("withdraw", "redact_last_exchange"):
        group = [r for r in rows if r["mode"]==mode]
        summary[mode] = {"edits": len(group)}
        for method in ("bm25", "bge", "fusion"):
            summary[mode][method] = {key: sum(r[method][key] for r in group)
                                    for key in ("read", "changed", "missed", "unnecessary")}
    return rows, summary


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for k in ("data", "root"):
        p.add_argument("--"+k, type=Path, required=True)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    rows, summary = evaluate(load_data(args.data), args.root)
    path = args.root/"projections"
    if not args.verify:
        path.mkdir(parents=True, exist_ok=False)
    save_or_check(path, rows, summary, args.verify)
    print(summary)
