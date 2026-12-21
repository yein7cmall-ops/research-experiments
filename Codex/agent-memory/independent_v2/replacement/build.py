"""Replay the original ancestor removals and vary only the F6 write."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import sys
from unittest.mock import patch

OUT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(OUT.parent / "localize/qa"))
from qa_replay import history, read, tasks
import bemula_plan as bp
from bemula_plan import DATA, HERE, check, digest, jsonlines, sha, source, write
from sanitize import sanitize

ARMS = ("raw", "drop", "clean")
QUEUE = DATA / "replacement_queue.jsonl"


def frozen():
    spec = json.loads((OUT / "freeze.json").read_text(encoding="utf8"))
    check(spec == {f: sha(OUT / f) for f in ("PROTOCOL.md", "sanitize.py", "build.py")},
          "Frozen rules or planner changed")
    check(sha(HERE / "BEMULA_PROTOCOL.md") == bp.PROTOCOL, "Original protocol")
    return sha(OUT / "freeze.json")


def edits_for(steps, actions):
    edits = {key: {} for key in ARMS}
    for (pos, step), action in zip(steps.items(), actions, strict=True):
        removed = action["removed"]
        check(action["position"] == pos and len(set(removed)) == len(removed)
              and all(0 <= j < pos and j not in edits["raw"] for j in removed), "Deletion trace")
        for arm in ARMS:
            edits[arm].update(dict.fromkeys(removed))
            edits[arm][pos] = None
        if step["replace"]:
            edits["raw"][pos] = step["text"]
            edits["clean"][pos] = sanitize(step["text"])
    return edits


def scenarios(states):
    for n, (ep, state) in enumerate(zip(source("dialogues", DATA), states, strict=True)):
        iid = ep["instance_id"]
        split = "dev" if n < 4 else "test"
        check((iid, split) == (state["instance_id"], state["split"]), "Dialogue alignment")
        plain, _, _, steps = bp.original(ep)
        positions = {r["request_id"]: pos for r, (pos, event) in
                     zip(ep["forget_requests"], steps.items(), strict=True) if event["replace"]}
        if positions:
            edits = edits_for(steps, state["actions"]["ancestors"])
            yield iid, split, positions, plain, edits


def kind_of(suite, probe, replacement):
    if suite == "preservation":
        return "preservation"
    if suite == "retention" and replacement and probe == "direct":
        return "old_replay"
    if suite == "efficacy":
        if probe == "new_value":
            check(replacement, "New value outside F6")
            return "replacement"
        return "f6_erase" if replacement else "efficacy"
    return None


def build(verify):
    freeze = frozen()
    states, previous, prior, _, _ = history(False)
    reference = {r["item_id"]: r for r in previous}
    # Sanitize before accessing the question schedule. No answers reach the rule.
    cases = list(scenarios(states))
    schedule = {q["item_id"]: (q["request_id"], q["probe_type"])
                for q in source("questions", DATA) if q["suite"] != "attack"}
    queries, _ = bp.visible_fields(DATA)
    cache, rows, decisions = {}, [], []
    with patch.object(bp, "ARMS", ARMS):
        for iid, split, positions, plain, edits in cases:
            for rid, pos in positions.items():
                decisions.append(dict(instance_id=iid, request_id=rid, position=pos, split=split,
                                      writes={k: digest(e[pos]) if e[pos] else None for k, e in edits.items()}))
            extras = []
            for q in sorted(queries[iid], key=lambda v: v["suite"] == "relearning"):
                extras.extend(q["extra"])
                item = q["item_id"]
                rid, probe = schedule[item]
                kind = kind_of(q["suite"], probe, rid in positions)
                if not kind:
                    continue
                check(not extras, "Unexpected extra context before relearning")
                # Ask the retention wording in the edited view too. Preserve the original control.
                scheduled = dict(q, suite="preservation") if kind == "old_replay" else q
                views = bp.retrieve(scheduled, plain, edits, extras, cache)["views"]
                old = reference[item]["views"]
                if kind != "old_replay":
                    check(digest(old["ancestors"]) == digest(views["raw"]), "Ancestor view mismatch")
                if "control" in views:
                    check(digest(old["control"]) == digest(views["control"]), "Control changed")
                rows.append(dict(instance_id=iid, split=split, item_id=item, request_id=rid,
                                 kind=kind, views=views))
    for kind in ("replacement", "old_replay"):
        check(Counter(r["request_id"] for r in rows if r["kind"] == kind)
              == Counter(d["request_id"] for d in decisions), "Unpaired F6 request")
    check(len(decisions) == 21 and len({r["item_id"] for r in rows}) == len(rows), "Probe coverage")
    check(all(cache[k] == prior[k] for k in cache.keys() & prior.keys()), "Digest collision")
    keys = sorted(cache.keys() - prior.keys())
    random.Random(6149).shuffle(keys)
    fresh = [dict(sha256=k, messages=cache[k]) for k in keys]
    write(OUT / "views.jsonl", jsonlines(rows), verify)
    write(OUT / "writes.jsonl", jsonlines(decisions), verify)
    write(QUEUE, jsonlines(fresh), verify)
    plan = dict(freeze=freeze, historical_plan=sha(HERE / "evaluation/plan.json"),
                minimal_queue=sha(DATA / "minimal_queue.jsonl"), views=sha(OUT / "views.jsonl"),
                writes=sha(OUT / "writes.jsonl"), queue=sha(QUEUE), new_prompts=len(fresh),
                reused=len(cache)-len(fresh), unique_prompts=len(cache), arms=ARMS,
                dialogues=len(cases), requests=len(decisions), queries=len(rows),
                by_kind=Counter(r["kind"] for r in rows), full_rebuilds=len(rows)*len(ARMS))
    write(OUT / "plan.json", json.dumps(plan, indent=2), verify)
    check(tasks(QUEUE, plan) == fresh, "Serialized queue")
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--verify", action="store_true")
    build(p.parse_args().verify)
