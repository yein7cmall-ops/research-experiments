from __future__ import annotations

import argparse
import csv
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


OLD_DEADLINE = "2026-12-20"
NEW_DEADLINE = "2026-12-27"


@dataclass
class Node:
    node_id: str
    kind: str
    text: str
    deps: List[str] = field(default_factory=list)
    active: bool = True
    branch: str = "main"
    post_snapshot: bool = False


@dataclass
class State:
    nodes: Dict[str, Node]
    side_effects: List[dict]
    snapshot_node_ids: set[str]
    snapshot_side_effect_count: int

    def clone(self) -> "State":
        return State(
            nodes={
                node_id: Node(
                    node_id=node.node_id,
                    kind=node.kind,
                    text=node.text,
                    deps=list(node.deps),
                    active=node.active,
                    branch=node.branch,
                    post_snapshot=node.post_snapshot,
                )
                for node_id, node in self.nodes.items()
            },
            side_effects=[dict(effect) for effect in self.side_effects],
            snapshot_node_ids=set(self.snapshot_node_ids),
            snapshot_side_effect_count=self.snapshot_side_effect_count,
        )


def add_node(
    nodes: Dict[str, Node],
    node_id: str,
    kind: str,
    text: str,
    deps: Sequence[str] = (),
    *,
    post_snapshot: bool = False,
) -> None:
    nodes[node_id] = Node(
        node_id=node_id,
        kind=kind,
        text=text,
        deps=list(deps),
        post_snapshot=post_snapshot,
    )


def build_scenario(unrelated_count: int) -> State:
    nodes: Dict[str, Node] = {}
    add_node(nodes, "fact_deadline_v1", "fact", f"Project deadline is {OLD_DEADLINE}")
    add_node(nodes, "fact_client", "fact", "Client is Acme Corporation")
    add_node(nodes, "fact_tone", "fact", "Use a concise and professional tone")

    add_node(
        nodes,
        "derived_email_v1",
        "derived",
        f"Email draft to Acme states that the project deadline is {OLD_DEADLINE}.",
        ["fact_deadline_v1", "fact_client", "fact_tone"],
    )
    add_node(
        nodes,
        "derived_summary_v1",
        "derived",
        f"Meeting summary records the project deadline as {OLD_DEADLINE}.",
        ["fact_deadline_v1", "fact_client"],
    )
    add_node(
        nodes,
        "derived_plan_v1",
        "derived",
        f"Task plan schedules delivery before {OLD_DEADLINE}.",
        ["fact_deadline_v1", "fact_tone"],
    )

    side_effects = [
        {
            "effect_id": "email_send_001",
            "action": "send_email",
            "payload": f"Sent deadline {OLD_DEADLINE} to Acme",
            "compensated": False,
        }
    ]

    snapshot_node_ids = set(nodes)
    for index in range(unrelated_count):
        fact_id = f"fact_unrelated_{index:03d}"
        derived_id = f"derived_unrelated_{index:03d}"
        add_node(
            nodes,
            fact_id,
            "fact",
            f"Unrelated customer preference {index}: prefers meeting slot {index % 5 + 1}.",
            post_snapshot=True,
        )
        add_node(
            nodes,
            derived_id,
            "derived",
            f"Customer profile retains preference {index % 5 + 1} for item {index}.",
            [fact_id, "fact_client"],
            post_snapshot=True,
        )

    return State(
        nodes=nodes,
        side_effects=side_effects,
        snapshot_node_ids=snapshot_node_ids,
        snapshot_side_effect_count=len(side_effects),
    )


def descendants(nodes: Dict[str, Node], roots: Iterable[str]) -> set[str]:
    root_set = set(roots)
    found: set[str] = set()
    changed = True
    while changed:
        changed = False
        for node in nodes.values():
            if node.node_id in root_set or node.node_id in found:
                continue
            if any(dep in root_set or dep in found for dep in node.deps):
                found.add(node.node_id)
                changed = True
    return found


def replace_deadline_text(text: str, deadline: str) -> str:
    return text.replace(OLD_DEADLINE, deadline)


def recompute_node(node: Node, nodes: Dict[str, Node], deadline: str) -> None:
    node.text = replace_deadline_text(node.text, deadline)
    node.active = True


def apply_naive_delete(state: State) -> int:
    state.nodes["fact_deadline_v1"].active = False
    return 0


def apply_full_replay(state: State) -> int:
    state.nodes["fact_deadline_v1"].active = False
    add_node(state.nodes, "fact_deadline_v2", "fact", f"Project deadline is {NEW_DEADLINE}")
    affected = descendants(state.nodes, ["fact_deadline_v1"])
    for node_id in affected:
        node = state.nodes[node_id]
        if node.kind == "derived":
            node.text = replace_deadline_text(node.text, NEW_DEADLINE)
    recomputed = 0
    for node in state.nodes.values():
        if node.kind == "derived" and node.active:
            node.text = replace_deadline_text(node.text, NEW_DEADLINE)
            recomputed += 1
    return recomputed


def apply_runtime_rollback(state: State) -> int:
    snapshot_ids = state.snapshot_node_ids
    state.nodes = {node_id: node for node_id, node in state.nodes.items() if node_id in snapshot_ids}
    # The side-effect ledger is external to the runtime snapshot. Rolling back
    # the VM cannot erase an email that was already sent.
    state.nodes["fact_deadline_v1"].active = False
    add_node(state.nodes, "fact_deadline_v2", "fact", f"Project deadline is {NEW_DEADLINE}")
    recomputed = 0
    for node in state.nodes.values():
        if node.kind == "derived" and node.active:
            node.text = replace_deadline_text(node.text, NEW_DEADLINE)
            recomputed += 1
    return recomputed


def apply_semantic_selective(state: State) -> int:
    old_fact = state.nodes["fact_deadline_v1"]
    old_fact.active = False
    add_node(state.nodes, "fact_deadline_v2", "fact", f"Project deadline is {NEW_DEADLINE}")

    affected = descendants(state.nodes, ["fact_deadline_v1"])
    recomputed = 0
    for node_id in affected:
        node = state.nodes[node_id]
        if node.kind != "derived":
            continue
        node.text = replace_deadline_text(node.text, NEW_DEADLINE)
        node.deps = ["fact_deadline_v2" if dep == "fact_deadline_v1" else dep for dep in node.deps]
        recomputed += 1

    state.side_effects.append(
        {
            "effect_id": "compensation_001",
            "action": "compensate_email",
            "payload": "Compensation requested for email_send_001",
            "compensated": True,
        }
    )
    state.side_effects[0]["compensated"] = True
    return recomputed


STRATEGIES = {
    "naive_delete": apply_naive_delete,
    "full_replay": apply_full_replay,
    "runtime_rollback": apply_runtime_rollback,
    "semantic_selective": apply_semantic_selective,
}


def active_texts(state: State) -> List[str]:
    return [node.text for node in state.nodes.values() if node.active and node.branch == "main"]


def estimate_tokens(texts: Iterable[str]) -> int:
    return sum(max(1, len(text.split())) for text in texts)


def evaluate(strategy: str, unrelated_count: int, seed: int) -> dict:
    random.Random(seed).random()
    state = build_scenario(unrelated_count)
    recomputed = STRATEGIES[strategy](state)
    texts = active_texts(state)
    affected_texts = [
        state.nodes[node_id].text
        for node_id in ("derived_email_v1", "derived_summary_v1", "derived_plan_v1")
        if node_id in state.nodes and state.nodes[node_id].active
    ]
    affected_ok = bool(affected_texts) and all(
        NEW_DEADLINE in text and OLD_DEADLINE not in text for text in affected_texts
    )
    unrelated_active = sum(
        node.active
        for node_id, node in state.nodes.items()
        if node_id.startswith("fact_unrelated_")
    )
    stale = any(OLD_DEADLINE in text for text in texts)
    uncompensated = sum(
        1
        for effect in state.side_effects
        if effect["action"] == "send_email" and not effect["compensated"]
    )
    if strategy == "naive_delete":
        recompute_ids = []
    elif strategy == "semantic_selective":
        recompute_ids = [
            node_id
            for node_id, node in state.nodes.items()
            if node.kind == "derived" and "fact_deadline_v2" in node.deps
        ]
    else:
        recompute_ids = [
            node_id for node_id, node in state.nodes.items() if node.kind == "derived" and node.active
        ]
    recompute_tokens = estimate_tokens(state.nodes[node_id].text for node_id in recompute_ids)
    return {
        "strategy": strategy,
        "unrelated_count": unrelated_count,
        "affected_update_accuracy": int(affected_ok),
        "unrelated_retention": unrelated_active / unrelated_count if unrelated_count else 1.0,
        "stale_leakage": int(stale),
        "recomputed_nodes": recomputed,
        "estimated_token_cost": recompute_tokens,
        "uncompensated_side_effects": uncompensated,
    }


def run_trials(trials: int, min_unrelated: int, max_unrelated: int, seed: int) -> List[dict]:
    rng = random.Random(seed)
    rows: List[dict] = []
    for trial in range(trials):
        unrelated_count = rng.randint(min_unrelated, max_unrelated)
        for strategy in STRATEGIES:
            row = evaluate(strategy, unrelated_count, seed + trial)
            row["trial"] = trial
            rows.append(row)
    return rows


def write_outputs(rows: List[dict], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "trial_metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    summary: dict = {}
    for strategy in STRATEGIES:
        strategy_rows = [row for row in rows if row["strategy"] == strategy]
        summary[strategy] = {
            key: round(sum(row[key] for row in strategy_rows) / len(strategy_rows), 4)
            for key in strategy_rows[0]
            if key in {
                "affected_update_accuracy",
                "unrelated_retention",
                "stale_leakage",
                "recomputed_nodes",
                "estimated_token_cost",
                "uncompensated_side_effects",
            }
        }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    trace = build_scenario(3)
    apply_semantic_selective(trace)
    (output_dir / "example_trace.json").write_text(
        json.dumps(
            {
                "nodes": [node.__dict__ for node in trace.nodes.values()],
                "side_effects": trace.side_effects,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetic Agent memory control benchmark")
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--min-unrelated", type=int, default=5)
    parser.add_argument("--max-unrelated", type=int, default=25)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    rows = run_trials(args.trials, args.min_unrelated, args.max_unrelated, args.seed)
    write_outputs(rows, args.output)
    print(json.dumps({"trials": args.trials, "strategies": list(STRATEGIES)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
