"""Compare the dependency index with full traversal and a warm input cache."""
import argparse
import csv
import json
from pathlib import Path
import random
from statistics import median
from time import perf_counter_ns

from event_protocol import EventLogger
from semantic_memory import Store


def workload(size):
    store = Store(EventLogger())
    store.write("P/date", "old")
    store.write("P/note", "Due {0}", ["P/date"])
    store.write("P/plan", "Plan by {0}", ["P/date"])
    store.write("P/email", "{0}. {1}.", ["P/note", "P/plan"])
    for i in range(size):
        store.write(f"Q/{i}", str(i))
        store.write(f"Q/doc{i}", "Customer {0}", [f"Q/{i}"])
    return store.export()


def trial(state, arm, repeat):
    log = EventLogger()
    store = Store(log)
    store.restore(state)
    cache = {(n["template"], tuple(state[p]["text"] for p in n["parents"])): n["text"]
             for n in state.values() if n["parents"]}
    misses = 0

    def render(name, template, inputs):
        nonlocal misses
        key = template, tuple(inputs)
        if key in cache:
            return cache[key]
        misses += 1
        return template.format(*inputs)

    start = perf_counter_ns()
    store.correct("P/date", "new", arm, generate=render)
    elapsed = (perf_counter_ns() - start) / 1e6
    event = log.events[-1]["payload"]
    active = store.branches["main"]
    expected = {"P/date": "new", "P/note": "Due new", "P/plan": "Plan by new",
                "P/email": "Due new. Plan by new."}
    if misses != 3 or len(active) != len(state):
        raise ValueError("Unexpected cache misses or node count")
    for name, node in active.items():
        if node.text != expected.get(name, state[name]["text"]):
            raise ValueError(f"Wrong value for {name}")
        if node.provenance != tuple((p, active[p].version) for p in node.parents):
            raise ValueError("Stale parent version")
    return dict(nodes=len(state), arm=arm, repeat=repeat, visited=event["inspected"],
                misses=misses, versions=len(event["writes"]), elapsed_ms=elapsed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    rows = []
    summary = {}
    rng = random.Random(1939)
    for size in (10, 100, 1000, 5000):
        state = workload(size)
        arms = ["full_replay", "scan_reuse", "selective"]
        for repeat in range(11):
            rng.shuffle(arms)
            for arm in arms:
                result = trial(state, arm, repeat)
                if repeat:
                    rows.append(result)
        group = {}
        for arm in arms:
            subset = [r for r in rows if r["nodes"] == len(state) and r["arm"] == arm]
            group[arm] = {k: median(r[k] for r in subset)
                          for k in ("visited", "misses", "versions", "elapsed_ms")}
        summary[len(state)] = group
        print(len(state), group, flush=True)
    with (args.output/"metrics.csv").open("x", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.output/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
