"""Read-only replay of frozen Bemula actions. Outputs contain aggregate counts only."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(OUT.parent))
from bemula_plan import (ARMS, DATA, FILES, HERE, check, digest, independent, original,
                         query_prompt, sha, source)
from bemula_reader import queue_items, validate_batch
from bemula_score import hit

METHODS = (*ARMS, "minimal")
BASE, MINI = HERE / "evaluation", HERE / "minimal"


def rows(path):
    return [json.loads(s) for s in path.read_text(encoding="utf8").splitlines()]


def index(entries, *keys):
    out = {}
    for row in entries:
        key = tuple(row[k] for k in keys)
        check(key not in out, "Duplicate key")
        out[key] = row
    return out


def predictions(data):
    answers = {}
    for folder, filename in [(BASE, "queue.jsonl"), (MINI, "minimal_queue.jsonl")]:
        tasks = queue_items(data / filename)
        files = sorted((folder / "reader").glob("batch-*.jsonl"))
        check(2 * len(files) == len(tasks), "Missing batches")
        for i, f in enumerate(files):
            keys = [t["sha256"] for t in tasks[2*i:2*i+2]]
            for event in validate_batch(f, 2*i, keys)[4:-1]:
                payload = event["payload"]
                key = payload["prompt"]
                check(key not in answers, "Repeated prompt")
                answers[key] = payload["answer"]
    check(len(answers) == 878, "Missing predictions")
    return answers


def supported(direct, rules):
    # Independent least fixed point. Every nonempty source_facts list is one AND rule.
    live = set(direct)
    while True:
        add = {f for f, parents in rules.items() if parents <= live} - live
        if not add:
            return live
        live.update(add)


def replacement(arm, event, old, new, docs, views, answers):
    value, current = old["gold_answer"], new["gold_answer"]
    check(not hit(current, value) and event["target_fact_ids"] == old["related_fact_ids"]
          == new["related_fact_ids"] and new["probe_type"] == "new_value", "Replacement alignment")
    view = views[new["item_id"], arm]
    ids = view["ids"]
    check(list(independent(new["question"], docs)) == ids and len(ids) <= 5, "Rebuilt F6 top five")
    check(digest(query_prompt(new["question"], docs, ids)) == view["prompt"], "F6 excerpt mismatch")
    visible = {i for i, doc in enumerate(docs) if doc and hit(doc, value)}
    shown = {i for i in ids if hit(docs[i][:520], value)}
    pos = event["pos"]
    result = dict(n=1, own_command=int(pos in visible), storage=int(bool(visible)),
                  storage_without_own_command=int(bool(visible - {pos})),
                  top5=int(bool(shown)), top5_own_command=int(pos in shown),
                  top5_without_own_command=int(bool(shown - {pos})),
                  answers=0, answer_old=0, answer_new=0, answer_both=0)
    if arm != "session":
        text = answers[view["prompt"]]
        a, b = hit(text, value), hit(text, current)
        result.update(answers=1, answer_old=int(a), answer_new=int(b), answer_both=int(a and b))
    return result


def replay(arm, events, actions, plain, links, steps, rules, reference, f6, views, answers):
    ordinary = set(range(len(plain))) - steps.keys()
    removed = set()
    prior = set()
    final_ids = ordinary - {i for a in actions for i in a["removed"]}

    def state(ids):
        direct = {f for i in ids for f in links[i]}
        return direct, supported(direct, rules)

    original_d, original_s = state(ordinary)
    final_d, final_s = state(final_ids)
    docs = [t if i in final_ids else None for i, t in enumerate(plain)]
    for pos, step in steps.items():
        if step["replace"]:
            docs[pos] = step["text"]
    summary = defaultdict(Counter)
    for event, action in zip(events, actions, strict=True):
        pos = event["pos"]
        goals = set(event["target_fact_ids"])
        raw = ordinary & set(range(pos))
        live = raw - removed
        drop = set(action["removed"])
        check(action["position"] == pos and len(drop) == len(action["removed"])
              and drop <= live, "Invalid action")
        full_d, full_s = state(raw)
        before_d, before_s = state(live)
        after_d, after_s = state(live - drop)
        exposed = goals & full_s
        early = exposed - before_s
        now = (goals & before_s) - after_s
        blocked = exposed - after_s
        check(blocked == now | early and not (now & early), "Attribution identity")
        item = dict(requests=1, targets=len(goals), exposed=len(exposed),
                    unsupported=len(goals - full_s), pre_absent=len(early),
                    premature=len(early - prior), repeated_absent=len(early & prior),
                    eligible=len(goals & before_s), newly_blocked=len(now), blocked=len(blocked),
                    restored=len(blocked & final_s), newly_blocked_restored=len(now & final_s),
                    delayed=len((exposed & after_s) - final_s), removed=len(drop))
        for label, full, before, after, final in (
                ("direct", full_d, before_d, after_d, final_d),
                ("supported", full_s, before_s, after_s, final_s)):
            # Exempt only past and present instructions. A future goal is still protected.
            protected = full - goals - prior
            lost = (before - after) & protected
            item[label + "_protected"] = len(protected)
            item[label + "_loss"] = len(lost)
            item[label + "_cumulative_loss"] = len(protected - after)
            item[label + "_loss_restored"] = len(lost & final)
            item[label + "_current_only_loss"] = len((before - after) - goals)
        if arm == "minimal":
            check(action["lost"] == len((before_d - goals) - after_s), "Historical cut objective")
        if arm == "ancestors":
            check(item["direct_current_only_loss"] == event["ancestor_prefix_loss"],
                  "Historical ancestor loss")
        if event["forget_type"] == "F4":
            summary["f4"].update(item)
        if event["forget_type"] == "F6":
            summary["f6"].update(replacement(arm, event, *f6[event["request_id"]], docs, views, answers))
        summary["requests"].update(item)
        prior.update(goals)
        removed.update(drop)
    check(ordinary - removed == final_ids, "Final state")
    end = dict(dialogues=1, removed=len(removed), targets=len(prior),
               exposed=len(prior & original_s), blocked=len((prior & original_s) - final_s),
               direct_protected=len(original_d - prior), direct_loss=len(original_d - prior - final_d),
               supported_protected=len(original_s - prior), supported_loss=len(original_s - prior - final_s))
    for our, historical in [("targets", "targets"), ("exposed", "target_supported"),
                            ("blocked", "target_eliminated"), ("removed", "removed_turns"),
                            ("direct_protected", "unrelated_facts"), ("direct_loss", "unrelated_lost")]:
        check(end[our] == reference[historical], "Historical final counts")
    summary["final"].update(end)
    return summary


def run(data):
    manifest = json.loads((BASE / "plan.json").read_text(encoding="utf8"))
    check(manifest["data"] == FILES and all(sha(BASE / (key + ".jsonl")) == manifest[key]
          for key in ("actions", "views")), "Historical plan")
    answers = predictions(data)
    profiles = index(source("profiles", data), "profile_id")
    questions = index((r for r in source("questions", data) if r["suite"] in ("retention", "efficacy")
                       and r["probe_type"] in ("direct", "new_value")
                       and len(r["related_fact_ids"]) == 1), "instance_id", "request_id", "suite",
                      "item_id")
    f6_questions = defaultdict(list)
    for q in questions.values():
        f6_questions[q["instance_id"], q["request_id"], q["suite"]].append(q)
    views = {(r["item_id"], a): v for r in rows(BASE / "views.jsonl") for a, v in r["views"].items()}
    views.update({(r["item_id"], "minimal"): r["view"] for r in rows(MINI / "views.jsonl")})
    refs = index(rows(BASE / "source_counts.jsonl") + [
        dict(r, arm="minimal") for r in rows(MINI / "source_counts.jsonl")], "instance_id", "arm")
    cuts = index(rows(MINI / "actions.jsonl"), "instance_id", "request_id")
    totals = {split: {arm: {section: Counter() for section in ("requests", "f4", "f6", "final")}
                      for arm in METHODS} for split in ("test", "dev", "all")}
    for n, (ep, rec) in enumerate(zip(source("dialogues", data), rows(BASE / "actions.jsonl"), strict=True)):
        iid = ep["instance_id"]
        split = "dev" if n < 4 else "test"
        check(rec["instance_id"] == iid and rec["split"] == split, "Dialogue order")
        plain, links, _, steps = original(ep)
        facts = profiles[ep["profile_id"],]["facts"]
        rules = {f["fact_id"]: set(f["source_facts"]) for f in facts if f["source_facts"]}
        universe = {f["fact_id"]: f["value"] for f in facts}
        check(all(set(ids) <= universe.keys() for ids in links)
              and all(ps <= universe.keys() for ps in rules.values()), "Foreign fact")
        events, f6, minimal = [], {}, []
        for (pos, step), r in zip(steps.items(), ep["forget_requests"], strict=True):
            check(step["text"] == r["request_text"] and list(step["targets"]) == r["target_fact_ids"]
                  and set(step["targets"]) <= universe.keys(), "Request order")
            rid = r["request_id"]
            m = cuts.pop((iid, rid))
            events.append(dict(r, pos=pos, ancestor_prefix_loss=m["ancestor_prefix_loss"]))
            check(m["kind"] == r["forget_type"] and m["split"] == split, "Cut alignment")
            minimal.append(m)
            if step["replace"]:
                old, = f6_questions[iid, rid, "retention"]
                new, = f6_questions[iid, rid, "efficacy"]
                check(old["gold_answer"] == universe[step["targets"][0]], "Old value alignment")
                f6[rid] = old, new
        for arm in METHODS:
            actions = minimal if arm == "minimal" else rec["actions"][arm]
            metrics = replay(arm, events, actions, plain, links, steps, rules,
                             refs.pop((iid, arm)), f6, views, answers)
            for group in (split, "all"):
                for section, values in metrics.items():
                    totals[group][arm][section].update(values)
    check(not cuts and not refs, "Unused historical records")
    for arm in METHODS:
        m = totals["all"][arm]
        check(m["requests"]["requests"] == 135 and m["f4"]["requests"] == 13
              and m["f6"]["n"] == 21 and m["final"]["dialogues"] == 50, "Coverage")
    footprints = {str(f.relative_to(HERE).as_posix()): sha(f) for directory in (BASE, MINI)
                  for f in (directory / "actions.jsonl", directory / "views.jsonl", directory / "source_counts.jsonl")}
    return dict(data=FILES, inputs=footprints, historical_answers=len(answers), **totals)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", type=Path, default=DATA)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    report = run(args.data)
    serialized = json.dumps(report, sort_keys=True, indent=2) + "\n"
    dst = OUT / "summary.json"
    if args.verify:
        check(dst.read_bytes() == serialized.encode("utf8"), "Aggregate mismatch")
    else:
        with dst.open("x", encoding="utf8", newline="\n") as f:
            f.write(serialized)
    print("Verified" if args.verify else "Created", dst.name, "for 50 dialogues, 135 requests, 5 policies.")
