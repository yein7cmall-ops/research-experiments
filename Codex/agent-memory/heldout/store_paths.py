"""Replay independently sourced dependency paths through the office Store itself."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

from memoryagentbench_bm25 import load_rows
from temporal_paths import decode, predict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from event_protocol import EventLogger
from semantic_memory import Store


def run(context):
    graph = defaultdict(dict)
    for serial, subject, relation, obj in decode(context["context"]):
        graph[subject][relation] = (serial, obj)
    paths = [predict(graph, q)[0]["path"] for q in context["questions"]]
    groups = defaultdict(set)
    records = {}
    for i, path in enumerate(paths):
        for _, serial, obj in path:
            records[serial] = obj
            groups[serial].add(i)
    before = {}
    templates = {}
    for i, path in enumerate(paths):
        if path:
            keys = [f"fact/{s}" for _, s, _ in path]
            template = " -> ".join("{" + str(k) + "}" for k in range(len(path)))
            templates[f"path/{i}"] = template, keys
            before[f"path/{i}"] = " -> ".join(obj for _, _, obj in path)
    rows = []
    for serial, consumers in sorted(groups.items()):
        store = Store(EventLogger())
        for s, value in records.items():
            store.write(f"fact/{s}", value)
        for name, (template, parents) in templates.items():
            store.write(name, template, parents)
        store.forget(f"fact/{serial}")
        visible = store.retrieve("path")
        expected = {name: text for name, text in before.items() if int(name.split("/")[1]) not in consumers}
        surviving = store.retrieve("fact")
        expected_facts = {f"fact/{s}": v for s, v in records.items() if s != serial}
        if visible != expected or surviving != expected_facts:
            raise ValueError(f"Path invalidation mismatch at {serial}")
        rows.append(dict(source=context["metadata"]["source"], fact=serial, removed=len(consumers),
                         retained=len(visible), same_value_preserved=sum(v == records[serial]
                                                                       for v in surviving.values())))
    return rows, len(templates)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    stats = Counter()
    for context in load_rows(args.data):
        checks, coverage = run(context)
        rows.extend(checks)
        stats["indexed_paths"] += coverage
        stats["questions"] += len(context["questions"])
    stats["withdrawals"] = len(rows)
    for k in ("retained", "removed", "same_value_preserved"):
        stats[k] = sum(row[k] for row in rows)
    args.output.mkdir(exist_ok=False, parents=True)
    with (args.output/"cases.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.output/"summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(stats)
