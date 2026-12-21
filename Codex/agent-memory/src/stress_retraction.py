"""Seeded mixed-operation graphs using an independent forward-construction oracle."""
import argparse
import csv
import json
from pathlib import Path
import random
from collections import Counter

from event_protocol import EventLogger
from semantic_memory import Store


def run(seed):
    rng = random.Random(seed)
    store = Store(EventLogger())
    facts = {f"P/f{i}": f"value-{rng.randrange(4)}" for i in range(rng.randint(5, 12))}
    # Force a collision between the edited source and an unrelated record.
    facts["P/f1"] = facts["P/f0"]
    for k, value in facts.items():
        store.write(k, value)
    specs = {}
    depth = {k: 0 for k in facts}
    for i in range(rng.randint(10, 40)):
        key = f"P/d{i}"
        candidates = [k for k in depth if depth[k] < 6]
        parents = ["P/f0"] if i == 0 else rng.sample(candidates, rng.randint(1, 3))
        depth[key] = 1 + max(depth[p] for p in parents)
        specs[key] = parents
        template = f"item{i}(" + "|".join("{" + str(n) + "}" for n in range(len(parents))) + ")"
        store.write(key, template, parents)
    store.fork("archive")
    original = store.export("archive")
    counts = Counter()
    for step in range(8):
        target = "P/f0" if step == 0 else rng.choice(list(facts))
        remove = (step == 7 or (step > 0 and rng.random() < .25)) and len(facts) > 1
        old = store.export()
        if remove:
            del facts[target]
            store.forget(target)
            counts["withdrawals"] += 1
        else:
            facts[target] = f"revision-{seed}-{step}"
            store.correct(target, facts[target], "selective")
            counts["corrections"] += 1
        # Fresh materialization from source facts, without Store.render or Store._edit.
        expected = facts.copy()
        for key, parents in specs.items():
            if all(p in expected for p in parents):
                expected[key] = "item" + key[3:] + "(" + "|".join(expected[p] for p in parents) + ")"
        current = store.export()
        if store.retrieve("P") != expected or store.export("archive") != original:
            raise RuntimeError(f"State mismatch at seed={seed}, step={step}")
        for key, node in current.items():
            if old[key]["text"] == node["text"] and old[key] != node:
                raise RuntimeError("Unrelated version changed")
            if tuple((p, current[p]["version"]) for p in node["parents"]) != node["provenance"]:
                raise RuntimeError("Stale provenance")
        counts["node_checks"] += len(current)
        counts["states"] += 1
    return {"seed": seed, "depth": max(depth.values()), "nodes": len(depth), **counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    results = [run(seed) for seed in range(445100, 445356)]
    args.output.mkdir(parents=True, exist_ok=False)
    with (args.output/"graphs.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["seed", "depth", "nodes", "withdrawals",
                                                     "corrections", "node_checks", "states"])
        writer.writeheader()
        writer.writerows(results)
    summary = {k: sum(r.get(k, 0) for r in results) for k in ("withdrawals", "corrections", "node_checks", "states")}
    summary.update(graphs=len(results), max_depth=max(r["depth"] for r in results))
    (args.output/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(summary)
