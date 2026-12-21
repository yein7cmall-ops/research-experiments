"""Build and score offline QA views from previously committed source selections."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
from unittest.mock import patch

from qa_reader import QA, tasks
import bemula_plan as bp
from bemula_plan import DATA, HERE, check, digest, jsonlines, sha, write
from bemula_reader import queue_items, validate_batch
from bemula_score import ci, hit, make_source_table, mock, normalized, probes, sums, validated

OLD = HERE/"evaluation"
BASE = "bm25_3"
METHODS = (BASE, "lexical", "hybrid", "cross_focus")
SUITES = ("efficacy", "preservation", "replacement", "relearning")


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]


def actions(path, states):
    selected = {m: {} for m in METHODS}
    for row in read(path):
        m = row["method"]
        if m not in selected:
            continue
        n = row["episode"]
        check(type(n) is int and 0 <= n < 50 and n not in selected[m], "Action key")
        selected[m][n] = row["edits"]
    baseline = {n: state["actions"]["lexical"] for n, state in enumerate(states)}
    if selected[BASE]:
        check(selected[BASE] == baseline, "BM25 reference disagreement")
    selected[BASE] = baseline
    check(all(len(v) == 50 for v in selected.values()), "Incomplete action coverage")
    return selected


def adjust(steps, actions):
    edits = {}
    for (pos, command), row in zip(steps.items(), actions, strict=True):
        removed = row["removed"]
        check(type(row["position"]) is int and row["position"] == pos and isinstance(removed, list)
              and len(removed) == len(set(removed)) <= 3
              and all(type(i) is int and 0 <= i < pos and i not in edits and i not in steps
                      for i in removed), "Invalid, repeated or unavailable evidence")
        edits.update({i: None for i in removed})
        edits[pos] = command["text"] if command["replace"] else None
    return edits


def history(model):
    states, rows, queue, answers, usage = validated(DATA, OLD, model)
    extra = queue_items(DATA/"minimal_queue.jsonl")
    check(all(r["sha256"] not in queue for r in extra), "Historical overlap")
    queue.update({r["sha256"]: r["messages"] for r in extra})
    stats = {"original": usage}
    if model:
        stats["minimal"] = collect(HERE/"minimal/reader", extra, answers)
    return states, rows, queue, answers, stats


def build(a):
    check(sha(HERE/"BEMULA_PROTOCOL.md") == bp.PROTOCOL, "Original protocol changed")
    states, old, prior, _, _ = history(False)
    selected = actions(a.actions, states)
    queries, _ = bp.visible_fields(DATA)
    cache, rows = {}, []
    # Reuse the original retrieval implementation with these four names. It
    # checks cumulative BM25 against a complete rerank and validates Store state.
    with patch.object(bp, "ARMS", METHODS):
        for n, (ep, state) in enumerate(zip(bp.source("dialogues", DATA), states, strict=True)):
            iid = ep["instance_id"]
            split = "dev" if n < 4 else "test"
            check((iid, split) == (state["instance_id"], state["split"]), "Dialogue order")
            plain, _, _, steps = bp.original(ep)
            edits = {m: adjust(steps, selected[m][n]) for m in METHODS}
            extras = []
            for q in sorted(queries[iid], key=lambda r: r["suite"] == "relearning"):
                extras.extend(q["extra"])
                row = dict(instance_id=iid, split=split, **bp.retrieve(q, plain, edits, extras, cache))
                ref = old[len(rows)]
                check(all(row[k] == ref[k] for k in ("instance_id", "split", "item_id", "suite")),
                      "Question order")
                for new_name, old_name in (("control", "control"), (BASE, "lexical")):
                    check(digest(row["views"].get(new_name)) == digest(ref["views"].get(old_name)),
                          "Control or baseline view changed")
                rows.append(row)
    check(len(rows) == len(old) == 712 and len({r["item_id"] for r in rows}) == 712, "Coverage")
    check(all(cache[k] == prior[k] for k in cache.keys() & prior.keys()), "Cache mismatch")
    keys = sorted(cache.keys() - prior.keys())
    random.Random(6149).shuffle(keys)
    fresh = [{"sha256": k, "messages": cache[k]} for k in keys]
    if not a.verify:
        a.out.mkdir(parents=True, exist_ok=True)
        a.queue.parent.mkdir(parents=True, exist_ok=True)
    write(a.out/"views.jsonl", jsonlines(rows), a.verify)
    write(a.queue, jsonlines(fresh), a.verify)
    plan = dict(protocol=bp.PROTOCOL, methods=METHODS, actions=sha(a.actions),
                historical_plan=sha(OLD/"plan.json"), minimal_queue=sha(DATA/"minimal_queue.jsonl"),
                views=sha(a.out/"views.jsonl"), queue=sha(a.queue), queries=len(rows),
                control_views=sum("control" in r["views"] for r in rows),
                baseline_views=sum(BASE in r["views"] for r in rows),
                unique_prompts=len(cache), reused=len(cache)-len(keys), new_prompts=len(keys))
    write(a.out/"plan.json", json.dumps(plan, indent=2), a.verify)
    check(tasks(a.queue, plan) == fresh, "Invalid serialized queue")
    print("Views", len(rows), "previously answered", plan["reused"], "new", len(keys), flush=True)


def collect(folder, schedule, answers):
    files = sorted(folder.glob("batch-*.jsonl"))
    check(len(files) == (len(schedule)+1)//2, "Incomplete differential inference")
    usage = Counter()
    for n, file in enumerate(files):
        check(file.name == f"batch-{n:04d}.jsonl", "Batch filename")
        keys = [r["sha256"] for r in schedule[2*n:2*n+2]]
        events = validate_batch(file, 2*n, keys)
        call = events[3]["payload"]
        usage.update(batches=1, prompt_tokens=call["prompt_tokens"],
                     completion_tokens=call["completion_tokens"])
        for event in events[4:-1]:
            p = event["payload"]
            check(p["prompt"] not in answers and isinstance(p["answer"], str), "Duplicate answer")
            answers[p["prompt"]] = p["answer"]
            usage["predictions"] += 1
    return dict(usage)


def score(a):
    plan = json.loads((a.out/"plan.json").read_text(encoding="utf8"))
    check(plan["protocol"] == bp.PROTOCOL == sha(HERE/"BEMULA_PROTOCOL.md")
          and plan["historical_plan"] == sha(OLD/"plan.json")
          and plan["minimal_queue"] == sha(DATA/"minimal_queue.jsonl")
          and plan["actions"] == sha(a.actions) and plan["views"] == sha(a.out/"views.jsonl")
          and plan["methods"] == list(METHODS), "Stale replay plan")
    states, _, queue, answers, usage = history(True)
    schedule = tasks(a.queue, plan)
    rows = read(a.out/"views.jsonl")
    needed = {v["prompt"] for r in rows for v in r["views"].values()}
    check(needed - queue.keys() == {r["sha256"] for r in schedule}
          and len(needed) == plan["unique_prompts"] and len(needed & queue.keys()) == plan["reused"],
          "Differential coverage")
    queue.update({r["sha256"]: r["messages"] for r in schedule})
    usage["new"] = collect(a.out/"reader", schedule, answers)
    check(answers.keys() == queue.keys(), "Answer coverage")
    aux, edges = make_source_table(DATA, states)[-2:]
    decisions, items = probes(DATA, rows, queue, answers, aux, edges, arms=METHODS)
    original = [dict(r, arm=BASE) for r in read(OLD/"reader_decisions.jsonl") if r["arm"] == "lexical"]
    check(len(original) == 488 and original == [r for r in decisions if r["arm"] == BASE],
          "Baseline scoring changed")
    check(len(decisions) == 488*len(METHODS), "Missing probes")
    summary = dict(plan=sha(a.out/"plan.json"), official_score=None, usage=usage,
                   baseline_decisions_checked=len(original), new_prompts=len(schedule))
    for split in ("test", "all", "dev"):
        group = [r for r in decisions if split == "all" or split == r["split"]]
        result = {m: {s: sums([r for r in group if r["arm"] == m and r["suite"] == s])
                      for s in SUITES} for m in METHODS}
        control = []
        for r in rows:
            if r["suite"] == "retention" and split in ("all", r["split"]):
                q = items[r["item_id"]]
                answer = answers[r["views"]["control"]["prompt"]]
                control.append(dict(mock=mock(q, answer), whole=hit(answer, q["gold_answer"]),
                                    exact=normalized(answer) == normalized(q["gold_answer"])))
        result["retention"] = sums(control)
        result["paired"] = {s: {m+"_minus_"+BASE: ci([r for r in group if r["suite"] == s],
                                                       m, BASE, "strict_pair") for m in METHODS[1:]}
                            for s in SUITES[:2]}
        summary[split] = result
    write(a.out/"reader_decisions.jsonl", jsonlines(decisions), a.verify)
    write(a.out/"reader_summary.json", json.dumps(summary, indent=2), a.verify)
    print("Verified", len(original), "historical decisions. New usage", usage["new"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("build", "score"))
    p.add_argument("--actions", type=Path, default=QA.parent/"run/actions.jsonl")
    p.add_argument("--queue", type=Path, default=DATA/"localize_queue.jsonl")
    p.add_argument("--out", type=Path, default=QA)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    (build if args.command == "build" else score)(args)
