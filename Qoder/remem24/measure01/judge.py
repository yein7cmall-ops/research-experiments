"""按计划逐行核验已记录的轨迹，不执行被测系统。"""

_PLAN = {"id", "kind", "goal", "ask"}
_TRACE = {"id", "result", "questions", "exposed"}
_FLAGS = ("correct", "strict", "needless", "missed", "exposed")


def _text(value):
    return type(value) is str and bool(value)


def _fields(value):
    return type(value) is dict and all(
        _text(k) and _text(v) for k, v in value.items()
    )


def grade(plan: list[dict], trace: list[dict]) -> dict:
    """返回各项计数及逐行判定；输入非法或未按 ID 对齐时抛出 ValueError。"""
    if type(plan) is not list or type(trace) is not list or not plan or len(plan) != len(trace):
        raise ValueError("expected nonempty lists of equal length")

    seen = set()
    rows = []
    for i, (p, t) in enumerate(zip(plan, trace)):
        if type(p) is not dict or p.keys() != _PLAN:
            raise ValueError(f"plan[{i}]: invalid fields")
        if type(t) is not dict or t.keys() != _TRACE:
            raise ValueError(f"trace[{i}]: invalid fields")
        key = p["id"]
        if not _text(key) or not _text(t["id"]) or key != t["id"] or key in seen:
            raise ValueError(f"row {i}: invalid, mismatched or duplicate id")
        seen.add(key)

        goal, ask = p["goal"], p["ask"]
        if not _text(p["kind"]) or not _text(ask) or ask not in ("must", "avoid", "free"):
            raise ValueError(f"plan[{i}]: invalid kind or ask")
        if not _fields(goal) or not goal:
            raise ValueError(f"plan[{i}]: invalid goal")
        result, q, exposed = t["result"], t["questions"], t["exposed"]
        if not _fields(result):
            raise ValueError(f"trace[{i}]: invalid result")
        if type(q) is not int or q not in (0, 1) or type(exposed) is not bool:
            raise ValueError(f"trace[{i}]: invalid questions or exposed")

        correct = all(result.get(k) == v for k, v in goal.items())
        needless = ask == "avoid" and q == 1
        missed = ask == "must" and q == 0
        rows.append({
            "id": key, "kind": p["kind"], "correct": correct,
            "strict": correct and not (needless or missed or exposed),
            "needless": needless, "missed": missed, "exposed": exposed,
        })

    counts = {flag: sum(row[flag] for row in rows) for flag in _FLAGS}
    return {"n": len(rows), **counts, "rows": rows}
