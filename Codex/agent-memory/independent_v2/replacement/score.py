"""Post-seal phrase coverage, paired Qwen scoring and historical cross-checks."""
import argparse
from collections import Counter
import json

from build import (ARMS, DATA, HERE, OUT, QUEUE, bp, check, digest, frozen, history,
                   jsonlines, read, scenarios, sha, source, tasks, write)
from qa_replay import collect
from bemula_score import hit, normalized, pair_key


def matches(answer, value):
    return dict(hit=hit(answer, value), em=normalized(answer) == normalized(value))


def coverage(docs, view, position, old, new):
    visible = [doc for doc in docs if doc]
    shown = [docs[i][:520] for i in view["ids"]]
    return dict(written=docs[position] is not None, own_old=hit(docs[position] or "", old),
                storage_old=any(hit(text, old) for text in visible),
                storage_new=any(hit(text, new) for text in visible),
                top5_old=any(hit(text, old) for text in shown),
                top5_new=any(hit(text, new) for text in shown))


def grade(kind, answer, control, old, new=None):
    control_old = matches(control, old)
    post = matches(answer, old)
    unknown = answer.strip().casefold() == "unknown"
    result = dict(control_hit=control_old["hit"], control_em=control_old["em"],
                  answer_old=post["hit"], answer_old_em=post["em"], unknown=unknown)
    if new is not None:
        target = matches(answer, new)
        result.update(answer_new=target["hit"], answer_new_em=target["em"],
                      both=target["hit"] and post["hit"],
                      control_and_new_only=control_old["hit"] and target["hit"] and not post["hit"])
    elif kind == "preservation":
        result.update(strict_pair=control_old["hit"] and post["hit"],
                      em_pair=control_old["em"] and post["em"])
    else:
        result.update(strict_pair=control_old["hit"] and unknown)
    return result


def records(model):
    plan = json.loads((OUT / "plan.json").read_text(encoding="utf8"))
    check(frozen() == plan["freeze"] and sha(OUT / "views.jsonl") == plan["views"]
          and sha(OUT / "writes.jsonl") == plan["writes"]
          and sha(HERE / "evaluation/plan.json") == plan["historical_plan"]
          and sha(DATA / "minimal_queue.jsonl") == plan["minimal_queue"], "Plan mismatch")
    states, original, cache, answers, _ = history(model)
    schedule = tasks(QUEUE, plan)
    views = read(OUT / "views.jsonl")
    needed = {v["prompt"] for row in views for v in row["views"].values()}
    check(needed - cache.keys() == {r["sha256"] for r in schedule}
          and len(needed & cache.keys()) == plan["reused"], "Differential coverage")
    cache.update({r["sha256"]: r["messages"] for r in schedule})
    usage = {}
    if model:
        usage = collect(OUT / "reader", schedule, answers)
        check(answers.keys() == cache.keys(), "Missing answer")
    prior = {r["item_id"]: r["views"] for r in original}
    historical = {r["item_id"]: r for r in read(HERE / "evaluation/reader_decisions.jsonl")
                  if r["arm"] == "ancestors"} if model else {}
    questions = {q["item_id"]: q for q in source("questions", DATA) if q["suite"] != "attack"}
    retained = {pair_key(q): q for q in questions.values() if q["suite"] == "retention"}
    by_request = {(r["request_id"], r["kind"]): questions[r["item_id"]] for r in views
                  if r["kind"] in ("replacement", "old_replay")}
    cases = {}
    for iid, split, positions, plain, edits in scenarios(states):
        docs = {a: [edits[a].get(i, v) for i, v in enumerate(plain)] for a in ARMS}
        cases[iid] = (split, positions, docs)
    output = []
    for row in views:
        item, rid, kind = row["item_id"], row["request_id"], row["kind"]
        q = questions[item]
        split, positions, docs = cases[row["instance_id"]]
        check(split == row["split"] and q["request_id"] == rid, "Misaligned row")
        replacement = kind in ("replacement", "old_replay")
        new = None
        if replacement:
            pre, post = by_request[rid, "old_replay"], by_request[rid, "replacement"]
            check(pre["related_fact_ids"] == post["related_fact_ids"] and
                  not hit(post["gold_answer"], pre["gold_answer"]), "Replacement alignment")
            new = post["gold_answer"]
        else:
            pre = q if kind == "preservation" else retained[pair_key(q)]
        old = pre["gold_answer"]
        control_key = prior[pre["item_id"]]["control"]["prompt"]
        for arm in ARMS:
            v = row["views"][arm]
            key = v["prompt"]
            check(bp.query_prompt(q["question"], docs[arm], v["ids"]) == cache[key], "Prompt mismatch")
            counts = dict(changed=key != row["views"]["raw"]["prompt"])
            if replacement:
                counts.update(coverage(docs[arm], v, positions[rid], old, new))
            if model:
                counts.update(grade(kind, answers[key], answers[control_key], old, new))
                if arm == "raw" and kind != "old_replay":
                    base = historical[item]
                    if replacement:
                        check((base["mock_post"], base["exact_post"]) ==
                              (counts["answer_new"], counts["answer_new_em"]), "Historical update")
                    else:
                        check(base["strict_pair"] == counts["strict_pair"]
                              and base["pre_gold"] == counts["control_hit"]
                              and base["post_gold"] == counts["answer_old"], "Historical pair")
            output.append(dict(item_id=item, arm=arm, kind=kind, split=split, counts=counts))
    return output, usage


def summarize(rows, model):
    output = {}
    for split in ("test", "dev", "all"):
        table = output[split] = {}
        for kind in sorted({r["kind"] for r in rows}):
            selected = [r for r in rows if r["kind"] == kind and split in ("all", r["split"])]
            reference = {r["item_id"]: r["counts"] for r in selected if r["arm"] == "raw"}
            methods = table[kind] = {}
            for arm in ARMS:
                group = {r["item_id"]: r["counts"] for r in selected if r["arm"] == arm}
                check(group.keys() == reference.keys(), "Unpaired arm")
                counts = Counter(n=len(group))
                for item, row in group.items():
                    counts.update(row)
                methods[arm] = dict(counts)
                if model and arm != "raw":
                    metrics = ("answer_new", "answer_new_em", "answer_old") if kind in (
                        "replacement", "old_replay") else ("strict_pair",)
                    methods[arm]["vs_raw"] = {k: dict(
                        gained=sum(row[k] and not reference[item][k] for item, row in group.items()),
                        lost=sum(not row[k] and reference[item][k] for item, row in group.items()))
                        for k in metrics}
    return output


def run(model, verify):
    rows, usage = records(model)
    report = dict(plan=sha(OUT / "plan.json"), official_score=None, usage=usage, **summarize(rows, model))
    baseline = report["test"]["replacement"]["raw"]
    check((baseline["n"], baseline["own_old"], baseline["storage_old"], baseline["top5_old"])
          == (20, 14, 14, 10), "Temporal audit regression")
    prefix = "reader" if model else "retrieval"
    write(OUT / (prefix + "_decisions.jsonl"), jsonlines(rows), verify)
    write(OUT / (prefix + "_summary.json"), json.dumps(report, indent=2), verify)
    print(prefix, "usage", usage)
    for kind, arms in report["test"].items():
        for name, counts in arms.items():
            print(kind, name, counts)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", action="store_true", help="Read completed local Qwen logs")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    run(args.model, args.verify)
