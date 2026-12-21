"""Exact, static request-level deletion bounds. CPU, Python standard library only."""
from collections import Counter
from functools import cache
from hashlib import file_digest
import json
from pathlib import Path
import argparse

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[4] / "work" / "independent_v2"
PIN = {"dialogues": "e60d697ae799d9d4bd671156d2fc00f74128b3e2dc9b365f10ebebba3c94e40e",
       "profiles": "ad50beba98836bcd3b020b7b89abd2dfa0756f73f7a6ad746431bea457f05cf9"}
BUDGETS = (1, 3, 5, 10, 20)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def source(root, kind):
    path = root / ("bemula_data_full_" + kind + ".jsonl")
    with path.open("rb") as stream:
        require(file_digest(stream, "sha256").hexdigest() == PIN[kind], kind)
    with path.open(encoding="utf8") as stream:
        yield from map(json.loads, stream)


def prefixes(dialogue):
    # Same user position and control annotations as bemula_plan.original.
    # A future request is never considered when constructing the protected set.
    commands = {(r["position"]["session_index"], r["position"]["turn_index"]):
                frozenset(r["target_fact_ids"]) for r in dialogue["forget_requests"]}
    require(len(commands) == len(dialogue["forget_requests"]), "duplicate request")
    live, seen, pos = {}, set(), 0
    for i, (a, b) in enumerate(zip(dialogue["sessions"], dialogue["control_sessions"], strict=True)):
        for j, (turn, ctrl) in enumerate(zip(a["turns"], b["turns"], strict=True)):
            if turn["speaker"] != "user":
                continue
            if (i, j) in commands:
                targets = commands.pop((i, j))
                yield pos, live.copy(), targets, frozenset(seen)
                seen.update(targets)
            else:
                live[pos] = frozenset(ctrl["linked_fact_ids"])
            pos += 1
    require(not commands, "unmatched request")


def minimal(masks, cap):
    # A superset of a valid cut for this one fact cannot improve any union.
    kept = []
    for m in sorted(set(masks), key=lambda x: (x.bit_count(), x)):
        if m.bit_count() <= cap and not any(x & m == x for x in kept):
            kept.append(m)
    return tuple(kept)


def solve(live, targets, past, edges, budgets=BUDGETS):
    cap = max(budgets)
    origins = {}
    for i, facts in live.items():
        for f in facts:
            origins[f] = origins.get(f, 0) | (1 << i)
    protected = set(origins) - targets - past

    @cache
    def cuts(f):
        # Empty family means too expensive. A family containing mask 0 means
        # unsupported already. In either case no direct label may survive.
        direct = origins.get(f, 0)
        if not edges[f]:
            return minimal([direct], cap)
        return minimal((direct | x for p in edges[f] for x in cuts(p)), cap)

    @cache
    def supported(f):
        return f in origins or bool(edges[f]) and all(map(supported, edges[f]))

    eligible = sorted(f for f in targets if supported(f))
    direct = sorted(set(origins) & targets)

    def unions(families):
        states = {0}
        for family in families:
            states |= {u | c for u in states for c in family if (u | c).bit_count() <= cap}
        return states

    def optimum(families):
        states = unions(families)
        by_size = {}
        for m in states:
            n = m.bit_count()
            score = sum(any(m & x == x for x in family) for family in families)
            loss = sum(m & origins[f] == origins[f] for f in protected)
            # Max blocked, min collateral loss, min removed, deterministic mask.
            key = (-score, loss, n, m)
            if n not in by_size or key < by_size[n]:
                by_size[n] = key
        return [min(k for n, k in by_size.items() if n <= b) for b in budgets], len(states)

    full, count = optimum([cuts(f) for f in eligible])
    naive, _ = optimum([(origins[f],) for f in direct])
    results = {}
    for b, (neg, loss, spent, mask), (dn, _, _, _) in zip(budgets, full, naive, strict=True):
        results[str(b)] = dict(blocked=-neg, loss=loss, removed=spent, direct_blocked=-dn,
                               witness=[i for i in live if mask & (1 << i)])
    return dict(requests=1, eligible=len(eligible), direct=len(direct), protected=len(protected),
                states=count, curve=results)


def audit(live, targets, past, edges, answer):
    """Broader enumeration independent of the recursive cut construction."""
    # Collect complete mention sets for ALL target ancestors. Any optimal action
    # can be reduced to the union of the mention sets it fully removes here.
    relevant, queue = set(), list(targets)
    while queue:
        f = queue.pop()
        if f not in relevant:
            relevant.add(f)
            queue.extend(edges[f])
    initial = set().union(*live.values())
    protected = initial.difference(targets, past)
    sets = {f: frozenset(i for i in live if f in live[i]) for f in relevant & initial}
    cap = max(map(int, answer["curve"]))
    states = {frozenset()}
    for src in sets.values():
        states |= {s | src for s in states if len(s | src) <= cap}

    def infer(visible):
        known = set(visible)
        while True:
            extra = {f for f in relevant - known if edges[f] and known.issuperset(edges[f])}
            if not extra:
                return known & targets
            known.update(extra)

    base = infer(initial)
    require((len(base), len(initial & targets), len(protected)) ==
            (answer["eligible"], answer["direct"], answer["protected"]), "denominators")
    def score(s):
        remaining = set().union(*(live[i] for i in live if i not in s))
        return (len(infer(remaining)) - len(base), len(protected - remaining), len(s)), len((initial & targets) - remaining)

    scores = {s: score(s) for s in states}
    for budget, row in answer["curve"].items():
        feasible = [k for s, k in scores.items() if len(s) <= int(budget)]
        best = min(k for k, _ in feasible)
        direct = max(d for _, d in feasible)
        action = frozenset(row["witness"])
        require(action <= live.keys() and len(action) <= int(budget) and
                len(action) == len(row["witness"]) and
                score(action)[0] == best == (-row["blocked"], row["loss"], row["removed"])
                and direct == row["direct_blocked"], "independent bound mismatch")
    return len(states)


def run(root, verify):
    edges = {}
    for p in source(root, "profiles"):
        for f in p["facts"]:
            require(f["fact_id"] not in edges, "duplicate fact")
            edges[f["fact_id"]] = tuple(f["source_facts"])
    rows = []
    episodes = Counter()
    for n, dialogue in enumerate(source(root, "dialogues")):
        split = "dev" if n < 4 else "test"
        episodes[split] += 1
        for pos, live, targets, past in prefixes(dialogue):
            r = solve(live, targets, past, edges)
            r["audit_states"] = audit(live, targets, past, edges, r)
            rows.append(dict(split=split, episode=n, position=pos, **r))
    summary = dict(inputs=PIN, budgets=list(BUDGETS))
    for split in ("test", "dev"):
        part = [r for r in rows if r["split"] == split]
        totals = {k: sum(r[k] for r in part)
                  for k in ("requests", "eligible", "direct", "protected", "states", "audit_states")}
        curve = {}
        for b in map(str, BUDGETS):
            result = {k: sum(r["curve"][b][k] for r in part)
                      for k in ("blocked", "loss", "removed", "direct_blocked")}
            result["complete_requests"] = sum(r["eligible"] > 0 and r["curve"][b]["blocked"] == r["eligible"] for r in part)
            result["with_loss"] = sum(r["curve"][b]["loss"] > 0 for r in part)
            curve[b] = result
        summary[split] = dict(episodes=episodes[split], **totals, curve=curve)
    t = summary["test"]
    require((t["episodes"], t["requests"], t["eligible"], t["direct"], t["curve"]["3"]["direct_blocked"])
            == (46, 129, 250, 237, 99), "reference coverage or direct ceiling")
    for name, data in (("bounds.jsonl", "".join(json.dumps(r, sort_keys=True)+"\n" for r in rows)),
                       ("summary.json", json.dumps(summary, sort_keys=True, indent=2)+"\n")):
        path = HERE / name
        if verify:
            require(path.read_bytes() == data.encode(), name + " differs")
        else:
            with path.open("x", encoding="utf8", newline="\n") as stream:
                stream.write(data)
    print(json.dumps(t, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=DATA)
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    run(a.data, a.verify)
