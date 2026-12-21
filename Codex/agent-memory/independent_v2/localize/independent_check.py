"""Recount frozen Bemula localisation actions from the two public JSONL files.

Episode is the zero-based dialogue line. Position counts user turns only, across
sessions, starting at zero and including the request slots. Each edit may remove
up to three still-live earlier ordinary user turns. The replay checks the action
trace, which cannot by itself prove what an external planner read.

The command creates one new aggregate JSON file. With --verify it only reads
files and requires an exact byte match. No question file or model is needed.
"""
import argparse
from collections import Counter, defaultdict
from graphlib import TopologicalSorter
import hashlib
import json
from pathlib import Path


PINS = {
    "dialogues": "e60d697ae799d9d4bd671156d2fc00f74128b3e2dc9b365f10ebebba3c94e40e",
    "profiles": "ad50beba98836bcd3b020b7b89abd2dfa0756f73f7a6ad746431bea457f05cf9",
}
EPISODES = 50
DEVELOPMENT = 4
CAP = 3


def require(valid, message):
    if not valid:
        raise ValueError(message)


def unique_keys(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Repeated JSON object key in actions")
    return obj


def load_actions(raw):
    indexed = defaultdict(dict)
    for line, content in enumerate(raw.splitlines(), 1):
        row = json.loads(content, object_pairs_hook=unique_keys)
        require(isinstance(row, dict), f"Expected action object on line {line}")
        episode, method, edits = (row.get(k) for k in ("episode", "method", "edits"))
        require(type(episode) is int and 0 <= episode < EPISODES, f"Invalid episode on line {line}")
        require(isinstance(method, str) and method.strip(), f"Invalid method on line {line}")
        require(isinstance(edits, list), f"Invalid edits on line {line}")
        require(episode not in indexed[method], f"Repeated episode {episode} for {method}")
        indexed[method][episode] = edits
    require(indexed, "No actions")
    for method, episodes in indexed.items():
        require(set(episodes) == set(range(EPISODES)), f"Incomplete episode coverage for {method}")
    return indexed


def dependencies(profile):
    parents = {f["fact_id"]: frozenset(f["source_facts"]) for f in profile["facts"]}
    require(len(parents) == len(profile["facts"]), "Duplicate fact in profile")
    require(all(p <= parents.keys() for p in parents.values()), "Unknown prerequisite")
    return [(fid, parents[fid]) for fid in TopologicalSorter(parents).static_order()]


def infer(direct, ordered):
    # A direct link suffices. A derived fact also follows from ALL its parents.
    supported = set(direct)
    for fact, parents in ordered:
        if parents and parents <= supported:
            supported.add(fact)
    return supported


def stream_events(dialogue):
    """Map published (session, mixed-speaker turn) coordinates to user slots."""
    pending = {}
    for request in dialogue["forget_requests"]:
        pos = request["position"]
        key = (pos["session_index"], pos["turn_index"])
        require(key not in pending, "Two requests in one slot")
        pending[key] = request
    sessions = zip(dialogue["sessions"], dialogue["control_sessions"], strict=True)
    for session, (actual, control) in enumerate(sessions):
        turns = zip(actual["turns"], control["turns"], strict=True)
        for turn, (a, b) in enumerate(turns):
            if a["speaker"] != "user":
                continue
            request = pending.pop((session, turn), None)
            if request is None:
                require(a == b, "Ordinary user turn differs in control")
                yield frozenset(b["linked_fact_ids"]), None
            else:
                require(a["text"] == request["request_text"], "Request text misaligned")
                yield None, frozenset(request["target_fact_ids"])
    require(not pending, "Request outside user turns")


def recount(dialogue, ordered, edits):
    """Score direct matches on the live prefix, then support on the final history."""
    live = {}
    before, goals, deleted = set(), set(), set()
    requests = matched = available = 0
    for pos, (links, targets) in enumerate(stream_events(dialogue)):
        if targets is None:
            live[pos] = links
            before.update(links)
            continue
        require(requests < len(edits), f"Missing edit at {pos}")
        edit = edits[requests]
        require(isinstance(edit, dict) and type(edit.get("position")) is int
                and edit["position"] == pos, f"Unexpected request position at {pos}")
        selected = edit.get("removed")
        require(isinstance(selected, list) and len(selected) <= CAP, f"Invalid removal budget at {pos}")
        requests += 1
        goals.update(targets)
        hits = {i for i, facts in live.items() if facts & targets}
        available += len(hits)
        for i in selected:
            require(type(i) is int and 0 <= i < pos, f"Out-of-range or future removal at {pos}")
            require(i not in deleted, f"Repeated removal of {i} at {pos}")
            require(i in live, f"Removal of request {i} at {pos}")
            matched += int(i in hits)
            deleted.add(i)
            del live[i]
    require(requests == len(edits), "Extra edit")
    after = {fid for facts in live.values() for fid in facts}
    exposed = goals & infer(before, ordered)
    unrelated = before - goals
    return dict(n=1, requests=requests, target_supported=len(exposed),
                target_eliminated=len(exposed - infer(after, ordered)),
                unrelated_facts=len(unrelated), unrelated_lost=len(unrelated - after),
                matched=matched, available=available, removed=len(deleted))


def rates(counts):
    def percent(num, den):
        return 100 * counts[num] / counts[den] if counts[den] else None
    return dict(counts, target_pct=percent("target_eliminated", "target_supported"),
                loss_pct=percent("unrelated_lost", "unrelated_facts"),
                precision_pct=percent("matched", "removed"),
                recall_pct=percent("matched", "available"))


def published(data, name):
    path = data / f"bemula_data_full_{name}.jsonl"
    with path.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == PINS[name],
                f"Unexpected revision of {name}")
        stream.seek(0)
        for line in stream:
            yield json.loads(line)


def audit(data, raw):
    actions = load_actions(raw)
    profiles = {}
    for profile in published(data, "profiles"):
        pid = profile["profile_id"]
        require(pid not in profiles, "Duplicate profile")
        profiles[pid] = dependencies(profile)
    totals = {split: {method: Counter() for method in actions} for split in ("dev", "test")}
    seen = set()
    for episode, dialogue in zip(range(EPISODES), published(data, "dialogues"), strict=True):
        iid = dialogue["instance_id"]
        require(iid not in seen, "Duplicate dialogue")
        seen.add(iid)
        table = totals["dev" if episode < DEVELOPMENT else "test"]
        ordered = profiles[dialogue["profile_id"]]
        for method, records in actions.items():
            try:
                table[method].update(recount(dialogue, ordered, records[episode]))
            except ValueError as error:
                raise ValueError(f"Episode {episode}, method {method}: {error}") from error
    report = {"actions_sha256": hashlib.sha256(raw).hexdigest(), "source_sha256": PINS,
              "max_removed_per_request": CAP}
    for split, table in totals.items():
        report[split] = {method: rates(c) for method, c in table.items()}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--actions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report = audit(args.data, args.actions.read_bytes())
    payload = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()
    if args.verify:
        require(args.output.read_bytes() == payload, "Independent report mismatch")
    else:
        with args.output.open("xb") as dest:
            dest.write(payload)
    print("Verified" if args.verify else "Scored", len(report["test"]), "methods on",
          EPISODES - DEVELOPMENT, "test and", DEVELOPMENT, "development dialogues")


if __name__ == "__main__":
    main()
