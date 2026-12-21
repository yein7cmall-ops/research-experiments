"""Apply evidence updates in serial order to a cached query workload.

The first occurrence of each subject/relation seeds the initial graph. Later
versions are delivered one at a time. A query registers all subjects inspected
by the planner, including entities on paths that did not win the ranking.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

from memoryagentbench_bm25 import load_rows, DATA_SHA256
from temporal_paths import decode, predict, normalize


def validate(row):
    facts = decode(row["context"])
    graph = defaultdict(dict)
    changes = []
    for serial, subject, relation, value in facts:
        if relation in graph[subject]:
            changes.append((serial, subject, relation, value))
        else:
            graph[subject][relation] = (serial, value)
    questions = row["questions"]
    watchers = defaultdict(set)
    dependencies = defaultdict(set)
    answers = {}

    def refresh(i):
        updated, reads = predict(graph, questions[i])
        for subject in dependencies[i] - reads:
            watchers[subject].discard(i)
        for subject in reads - dependencies[i]:
            watchers[subject].add(i)
        dependencies[i] = reads
        answers[i] = updated

    for i in range(len(questions)):
        refresh(i)
    initial = answers.copy()
    recomputed = 0
    changed_answers = 0
    audits = 0
    for step, (serial, subject, relation, value) in enumerate(changes, 1):
        graph[subject][relation] = (serial, value)
        affected = sorted(watchers[subject])
        for i in affected:
            prior = answers[i]
            refresh(i)
            changed_answers += prior["answer"] != answers[i]["answer"]
        recomputed += len(affected)
        if step % 100 == 0 or step == len(changes):
            for i, question in enumerate(questions):
                full, reads = predict(graph, question)
                if answers[i] != full or dependencies[i] != reads:
                    raise RuntimeError(f"Stale query {i} at edit {step}")
                audits += 1
    # Rebuild the final reference independently using the latest fact per key.
    survivors = {}
    for serial, subject, relation, value in facts:
        survivors[subject, relation] = (serial, value)
    clean = defaultdict(dict)
    for (subject, relation), record in survivors.items():
        clean[subject][relation] = record
    if clean != graph:
        raise RuntimeError("Final graph differs from the surviving facts")
    reference = [predict(clean, q)[0] for q in questions]
    if reference != [answers[i] for i in range(len(questions))]:
        raise RuntimeError("Final clean replay mismatch")
    by_id = {serial: (subject, relation) for serial, subject, relation, _ in facts}
    # Withdraw each distinct relation on a selected path once, then reinstate it.
    # Keep empty subjects as indexed identities to preserve entity resolution.
    targets = sorted({by_id[serial] for item in reference for _, serial, _ in item["path"]})
    withdrawal_checks = 0
    refresh_count = 0
    for subject, relation in targets:
        saved = graph[subject].pop(relation)
        affected = sorted(watchers[subject])
        refresh_count += len(affected)
        for i in affected:
            refresh(i)
        for i, question in enumerate(questions):
            full, reads = predict(graph, question)
            if answers[i] != full or reads != dependencies[i]:
                raise RuntimeError(f"Withdrawal mismatch for query {i}")
            if any(serial == saved[0] for _, serial, _ in answers[i]["path"]):
                raise RuntimeError("Withdrawn fact found on an active path")
            withdrawal_checks += 1
        graph[subject][relation] = saved
        for i in sorted(watchers[subject]):
            refresh(i)
        if any(answers[i] != ref for i, ref in enumerate(reference)):
            raise RuntimeError("Reinstatement mismatch")
    counts = dict(updates=len(changes), questions=len(questions), refreshes=recomputed,
                  withdrawals=len(targets), withdrawal_checks=withdrawal_checks,
                  withdrawal_refreshes=refresh_count,
                  changed_answers=changed_answers, periodic_comparisons=audits,
                  exhaustive_refresh_budget=len(changes)*len(questions),
                  final_matches=sum(normalize(ref["answer"]) in {normalize(a) for a in gold}
                                    and bool(normalize(ref["answer"]))
                                    for ref, gold in zip(reference, row["answers"], strict=True)),
                  final_path_changes=sum(a != initial[i] for i, a in enumerate(reference)))
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_rows(args.data)
    results = {row["metadata"]["source"]: validate(row) for row in data}
    stats = {key: sum(r[key] for r in results.values()) for key in next(iter(results.values()))}
    report = {"dataset_sha256": DATA_SHA256, "planner_sha256": hashlib.sha256(
              Path(__file__).with_name("temporal_paths.py").read_bytes()).hexdigest(),
              "contexts": results, "total": stats}
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2)
    print(stats)
