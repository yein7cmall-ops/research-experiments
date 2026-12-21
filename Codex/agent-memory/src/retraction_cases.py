"""Frozen office edit workload. Expected outputs are built independently of Store."""
from datetime import date, timedelta
import json
from pathlib import Path
import random


def make_case(index, operation):
    rng = random.Random(81973 + index)
    project = f"Maple-{index:02d}"
    target = f"{project}/deadline"
    old = date(2028, 2, 1) + timedelta(days=rng.randrange(280))
    new = old + timedelta(days=rng.choice([-17, -8, 3, 21]))
    old, new = old.isoformat(), new.isoformat()
    replacement = new if operation == "correct" else None
    facts = {target: old, f"{project}/owner": f"Team {index+1}"}
    derived = {}
    expected = {}
    for position in range(2 + index % 4):
        key = f"Birch-{index:02d}-{position}/deadline"
        value = old if position == 0 else (date(2029, 1, 1) + timedelta(days=rng.randrange(100))).isoformat()
        facts[key] = value
        derived[key.replace("/deadline", "/draft")] = {
            "parents": [key], "template": "Delivery on {0}", "text": f"Delivery on {value}"}
    owner = facts[f"{project}/owner"]
    derived[f"{project}/contact"] = {
        "parents": [f"{project}/owner"], "template": "Contact {0}", "text": f"Contact {owner}"}
    expected.update(facts)
    expected.update({k: v["text"] for k, v in derived.items()})
    derived[f"{project}/summary"] = {
        "parents": [target], "template": "Due {0}", "text": f"Due {old}"}
    derived[f"{project}/email"] = {
        "parents": [f"{project}/summary", f"{project}/owner"],
        "template": "{0} for {1}", "text": f"Due {old} for {owner}"}
    derived[f"{project}/plan"] = {
        "parents": [target], "template": "Plan by {0}", "text": f"Plan by {old}"}
    if replacement:
        expected.update({target: new, f"{project}/summary": f"Due {new}",
                         f"{project}/email": f"Due {new} for {owner}", f"{project}/plan": f"Plan by {new}"})
    else:
        del expected[target]
    return {"case_id": f"{operation}-{index:02d}", "operation": operation, "target": target,
            "replacement": replacement, "facts": facts, "derived": derived, "expected": expected}


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "retraction"
    folder.mkdir(exist_ok=True)
    cases = [make_case(i, operation) for i in range(12) for operation in ("correct", "forget")]
    (folder / "cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cases), encoding="utf-8")
