"""Program-synthetic Chinese experience records and a small decision environment.

This module never claims that a synthetic record is a human lived experience.
Every answer is computed by the program in this file; no teacher model is used.
"""

from __future__ import annotations

import copy
import json
import math
import random
import re
from collections.abc import Iterator, Mapping
from typing import Any, Callable

EXPERIENCE_FIELDS = (
    "record_id",
    "group_id",
    "kind",
    "text",
    "situation",
    "options",
    "choice",
    "reason",
    "outcome",
    "revision",
    "provenance",
    "split",
)

TASK_TYPES = ("state_update", "constraint_choice", "consequence_revision")
OPTION_IDS = ("A", "B", "C", "D")

DOMAINS = (
    "仓库库存",
    "实验室样品",
    "图书借阅",
    "车站调度",
    "厨房配方",
    "财务账本",
    "设备开关",
    "任务队列",
    "门禁权限",
    "温度控制",
    "积分账户",
    "文件版本",
    "座位安排",
    "传感器读数",
    "货运箱位",
    "课程表",
)

# Training rules and holdout rules are deliberately disjoint.  The holdout
# families therefore introduce new mechanisms, not merely new numbers.
TRAIN_RULES = {
    "state_update": (
        "counter_add_sub",
        "bounded_counter",
        "modular_counter",
        "toggle_switch",
        "parity_tracker",
        "queue_fifo",
        "stack_lifo",
        "set_membership",
        "grid_walk",
        "inventory_transfer",
        "key_value_store",
        "budget_ledger",
        "event_schedule",
    ),
    "constraint_choice": (
        "capacity_limit",
        "even_parity",
        "prerequisite_tag",
        "mutual_exclusion",
        "budget_cap",
        "time_window",
        "unique_id",
        "threshold_min",
        "divisibility",
        "range_bounds",
        "dependency_chain",
        "ordering_rule",
        "interval_overlap",
    ),
    "consequence_revision": (
        "capacity_overrun",
        "odd_parity_error",
        "missing_prerequisite",
        "excluded_combination",
        "budget_exceeded",
        "time_conflict",
        "duplicate_id",
        "below_threshold",
        "not_divisible",
        "out_of_range",
        "broken_dependency",
        "order_violation",
        "interval_overlap_error",
        "non_coprime",
    ),
}

HOLDOUT_RULES = (
    ("state_update", "priority_min"),
    ("constraint_choice", "modulo_residue"),
    ("consequence_revision", "wrong_residue"),
    ("state_update", "saturating_multiply"),
    ("constraint_choice", "xor_flag"),
    ("consequence_revision", "xor_flag_error"),
    ("state_update", "bitmask_flags"),
    ("constraint_choice", "gcd_coprime"),
)

REPAIR_TO_CONSTRAINT = {
    "capacity_overrun": "capacity_limit",
    "odd_parity_error": "even_parity",
    "missing_prerequisite": "prerequisite_tag",
    "excluded_combination": "mutual_exclusion",
    "budget_exceeded": "budget_cap",
    "time_conflict": "time_window",
    "duplicate_id": "unique_id",
    "below_threshold": "threshold_min",
    "not_divisible": "divisibility",
    "out_of_range": "range_bounds",
    "broken_dependency": "dependency_chain",
    "order_violation": "ordering_rule",
    "interval_overlap_error": "interval_overlap",
    "non_coprime": "gcd_coprime",
    "wrong_residue": "modulo_residue",
    "xor_flag_error": "xor_flag",
}

STATE_DESCRIPTIONS = {
    "counter_add_sub": "对数值依次执行加减操作",
    "bounded_counter": "对数值执行加减操作，并把结果限制在0到容量之间",
    "modular_counter": "对数值执行加减操作，每步都按模数取余",
    "toggle_switch": "反复切换开关，并记录切换次数",
    "parity_tracker": "对数值执行加减操作，跟踪最终数值",
    "queue_fifo": "按先进先出规则入队和出队",
    "stack_lifo": "按后进先出规则压栈和弹栈",
    "set_membership": "向集合加入或移除元素",
    "grid_walk": "在有限网格中上下左右移动，越界时停在边界",
    "inventory_transfer": "在甲箱和乙箱之间转移物品，不能转出超过现有数量",
    "key_value_store": "写入或删除键值映射",
    "budget_ledger": "记录收支，余额为负时标记欠债",
    "event_schedule": "向日程追加或移除事件",
    "priority_min": "维护最小优先队列，插入元素或弹出最小值",
    "saturating_multiply": "执行乘法和加法，并把结果限制在0到容量之间",
    "bitmask_flags": "对位掩码执行异或、或、与操作",
}

TAGS = ("甲", "乙", "丙", "丁", "戊", "己")
DEPS = ("电源", "网络", "钥匙", "许可", "工具", "记录")
EVENTS = ("晨检", "校准", "补货", "复核", "封箱", "交接")
KEYS = ("甲", "乙", "丙", "丁")


def _experience_config(config: Mapping[str, Any]) -> dict[str, int]:
    raw = config.get("experience", {}) if isinstance(config, Mapping) else {}
    families = int(raw.get("families", 64))
    examples = int(raw.get("examples_per_family", 256))
    holdout = int(raw.get("holdout_families", 8))
    max_steps = int(raw.get("max_steps", 8))
    if families <= 0 or examples <= 0:
        raise ValueError("experience.families and examples_per_family must be positive")
    if not 0 <= holdout < families:
        raise ValueError("experience.holdout_families must be in [0, families)")
    if max_steps <= 0:
        raise ValueError("experience.max_steps must be positive")
    return {
        "families": families,
        "examples_per_family": examples,
        "holdout_families": holdout,
        "max_steps": max_steps,
        "seed": int(config.get("seed", 0)) if isinstance(config, Mapping) else 0,
    }


def _family_specs(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    cfg = _experience_config(config)
    specs: list[dict[str, Any]] = []
    train_count = cfg["families"] - cfg["holdout_families"]
    for i in range(train_count):
        task_type = TASK_TYPES[i % len(TASK_TYPES)]
        pool = TRAIN_RULES[task_type]
        rule = pool[(i // len(TASK_TYPES)) % len(pool)]
        specs.append(
            {
                "family_index": i,
                "group_id": f"family-{i:04d}",
                "task_type": task_type,
                "rule": rule,
                "domain": DOMAINS[(i * 7 + len(specs)) % len(DOMAINS)],
                "split": "train",
            }
        )
    for j in range(cfg["holdout_families"]):
        task_type, rule = HOLDOUT_RULES[j % len(HOLDOUT_RULES)]
        index = train_count + j
        specs.append(
            {
                "family_index": index,
                "group_id": f"family-{index:04d}",
                "task_type": task_type,
                "rule": rule,
                "domain": DOMAINS[(index * 7 + len(specs)) % len(DOMAINS)],
                "split": "holdout",
            }
        )
    return specs


def _rng_for(seed: int, family: int, example: int) -> random.Random:
    return random.Random(f"{seed}:{family}:{example}")


def _json_key(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def article_record(
    record_id: str,
    text: str,
    split: str = "train",
    group_id: str | None = None,
    provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Schema-compatible record for an ordinary article.

    Experience-specific fields stay None; the caller supplies real provenance.
    """
    return {
        "record_id": record_id,
        "group_id": group_id,
        "kind": "article",
        "text": text,
        "situation": None,
        "options": None,
        "choice": None,
        "reason": None,
        "outcome": None,
        "revision": None,
        "provenance": provenance,
        "split": split,
    }


# ---------------------------------------------------------------------------
# State-update mechanism
# ---------------------------------------------------------------------------


def _state_params(rule: str, rng: random.Random) -> dict[str, Any]:
    if rule == "bounded_counter":
        return {"capacity": rng.randint(10, 30)}
    if rule == "modular_counter":
        return {"modulus": rng.randint(5, 12)}
    if rule == "grid_walk":
        return {"bound": rng.randint(3, 6)}
    if rule == "saturating_multiply":
        return {"capacity": rng.randint(30, 80)}
    if rule == "bitmask_flags":
        return {"mask_bits": 8}
    return {}


def _state_init(rule: str, rng: random.Random, params: dict[str, Any]) -> dict[str, Any]:
    if rule in {"counter_add_sub", "bounded_counter", "modular_counter", "parity_tracker", "saturating_multiply"}:
        return {"value": rng.randint(0, 20)}
    if rule == "toggle_switch":
        return {"on": bool(rng.randint(0, 1)), "toggles": 0}
    if rule in {"queue_fifo", "stack_lifo"}:
        return {"items": [rng.randint(0, 9) for _ in range(rng.randint(0, 3))]}
    if rule == "priority_min":
        return {"items": sorted(rng.randint(0, 9) for _ in range(rng.randint(0, 3)))}
    if rule == "set_membership":
        return {"items": sorted(rng.sample(range(10), rng.randint(0, 4)))}
    if rule == "grid_walk":
        bound = params["bound"]
        return {"x": rng.randint(0, bound), "y": rng.randint(0, bound)}
    if rule == "inventory_transfer":
        return {"a": rng.randint(0, 15), "b": rng.randint(0, 15)}
    if rule == "key_value_store":
        return {"map": {k: rng.randint(0, 9) for k in rng.sample(KEYS, rng.randint(0, 3))}}
    if rule == "budget_ledger":
        return {"balance": rng.randint(-5, 20), "debt": False}
    if rule == "event_schedule":
        return {"events": rng.sample(EVENTS, rng.randint(0, 3))}
    if rule == "bitmask_flags":
        return {"mask": rng.randint(0, 255)}
    raise ValueError(f"unknown state rule: {rule}")


def _state_ops(rule: str, rng: random.Random, max_steps: int, params: dict[str, Any]) -> list[dict[str, Any]]:
    op_names = {
        "counter_add_sub": ("add", "sub"),
        "bounded_counter": ("add", "sub"),
        "modular_counter": ("add", "sub"),
        "parity_tracker": ("add", "sub"),
        "toggle_switch": ("toggle",),
        "queue_fifo": ("enqueue", "dequeue"),
        "stack_lifo": ("push", "pop"),
        "set_membership": ("add_item", "remove_item"),
        "grid_walk": ("north", "south", "east", "west"),
        "inventory_transfer": ("a_to_b", "b_to_a"),
        "key_value_store": ("set_key", "delete_key"),
        "budget_ledger": ("earn", "spend"),
        "event_schedule": ("append_event", "remove_event"),
        "priority_min": ("insert", "pop_min"),
        "saturating_multiply": ("multiply", "add"),
        "bitmask_flags": ("xor", "or", "and"),
    }[rule]
    ops: list[dict[str, Any]] = []
    for _ in range(rng.randint(1, max_steps)):
        op = rng.choice(op_names)
        item: dict[str, Any] = {"op": op}
        if op in {"add", "sub", "enqueue", "push", "add_item", "remove_item", "a_to_b", "b_to_a", "earn", "spend", "insert", "xor", "or", "and"}:
            item["value"] = rng.randint(1, 9)
        elif op == "multiply":
            item["value"] = rng.randint(2, 3)
        elif op == "set_key":
            item["key"] = rng.choice(KEYS)
            item["value"] = rng.randint(0, 9)
        elif op == "delete_key":
            item["key"] = rng.choice(KEYS)
        elif op in {"append_event", "remove_event"}:
            item["event"] = rng.choice(EVENTS)
        ops.append(item)
    return ops


def _apply_op(state: dict[str, Any], op: dict[str, Any], rule: str, params: dict[str, Any]) -> dict[str, Any]:
    s = copy.deepcopy(state)
    name = op["op"]
    value = op.get("value", 0)
    if name == "add":
        s["value"] += value
    elif name == "sub":
        s["value"] -= value
    elif name == "multiply":
        s["value"] *= value
    elif name == "toggle":
        s["on"] = not s["on"]
        s["toggles"] += 1
    elif name == "enqueue":
        s["items"].append(value)
    elif name == "dequeue":
        if s["items"]:
            s["items"].pop(0)
    elif name == "push":
        s["items"].append(value)
    elif name == "pop":
        if s["items"]:
            s["items"].pop()
    elif name == "add_item":
        if value not in s["items"]:
            s["items"].append(value)
            s["items"].sort()
    elif name == "remove_item":
        if value in s["items"]:
            s["items"].remove(value)
    elif name in {"north", "south", "east", "west"}:
        bound = params["bound"]
        if name == "north":
            s["y"] = min(bound, s["y"] + 1)
        elif name == "south":
            s["y"] = max(0, s["y"] - 1)
        elif name == "east":
            s["x"] = min(bound, s["x"] + 1)
        else:
            s["x"] = max(0, s["x"] - 1)
    elif name == "a_to_b":
        amount = min(value, s["a"])
        s["a"] -= amount
        s["b"] += amount
    elif name == "b_to_a":
        amount = min(value, s["b"])
        s["b"] -= amount
        s["a"] += amount
    elif name == "set_key":
        s["map"][op["key"]] = value
    elif name == "delete_key":
        s["map"].pop(op["key"], None)
    elif name == "earn":
        s["balance"] += value
        s["debt"] = s["balance"] < 0
    elif name == "spend":
        s["balance"] -= value
        s["debt"] = s["balance"] < 0
    elif name == "append_event":
        if op["event"] not in s["events"]:
            s["events"].append(op["event"])
    elif name == "remove_event":
        if op["event"] in s["events"]:
            s["events"].remove(op["event"])
    elif name == "insert":
        s["items"].append(value)
        s["items"].sort()
    elif name == "pop_min":
        if s["items"]:
            s["items"].pop(0)
    elif name == "xor":
        s["mask"] ^= value
    elif name == "or":
        s["mask"] |= value
    elif name == "and":
        s["mask"] &= value
    else:
        raise ValueError(f"unknown op: {name}")

    if rule == "bounded_counter":
        s["value"] = max(0, min(params["capacity"], s["value"]))
    elif rule == "modular_counter":
        s["value"] %= params["modulus"]
    elif rule == "saturating_multiply":
        s["value"] = max(0, min(params["capacity"], s["value"]))
    elif rule == "bitmask_flags":
        s["mask"] &= 255
    return s


def _run_state(initial: dict[str, Any], ops: list[dict[str, Any]], rule: str, params: dict[str, Any]) -> dict[str, Any]:
    state = copy.deepcopy(initial)
    for op in ops:
        state = _apply_op(state, op, rule, params)
    return state


def _render_state(state: dict[str, Any]) -> str:
    if "value" in state:
        return f"数值={state['value']}"
    if "on" in state:
        return f"开关={'开' if state['on'] else '关'}，切换次数={state['toggles']}"
    if "items" in state:
        return f"序列=[{', '.join(str(x) for x in state['items'])}]"
    if "x" in state:
        return f"坐标=({state['x']},{state['y']})"
    if "a" in state:
        return f"甲箱={state['a']}，乙箱={state['b']}"
    if "map" in state:
        inner = "，".join(f"{k}:{v}" for k, v in sorted(state["map"].items()))
        return f"映射={{{inner}}}"
    if "balance" in state:
        return f"余额={state['balance']}，欠债={'是' if state['debt'] else '否'}"
    if "events" in state:
        return f"日程=[{'、'.join(state['events'])}]"
    if "mask" in state:
        return f"位掩码={state['mask']}"
    return _json_key(state)


def _perturb_state(state: dict[str, Any], rule: str, rng: random.Random, params: dict[str, Any]) -> dict[str, Any]:
    ops = _state_ops(rule, rng, 2, params)
    return _run_state(state, ops, rule, params)


def _op_text(op: dict[str, Any]) -> str:
    name = op["op"]
    labels = {
        "add": "加",
        "sub": "减",
        "multiply": "乘",
        "toggle": "切换开关",
        "enqueue": "入队",
        "dequeue": "出队",
        "push": "压栈",
        "pop": "弹栈",
        "add_item": "加入元素",
        "remove_item": "移除元素",
        "north": "向北移动",
        "south": "向南移动",
        "east": "向东移动",
        "west": "向西移动",
        "a_to_b": "甲箱转乙箱",
        "b_to_a": "乙箱转甲箱",
        "set_key": "写入键",
        "delete_key": "删除键",
        "earn": "收入",
        "spend": "支出",
        "append_event": "追加事件",
        "remove_event": "移除事件",
        "insert": "插入",
        "pop_min": "弹出最小值",
        "xor": "异或",
        "or": "按位或",
        "and": "按位与",
    }
    label = labels.get(name, name)
    if "key" in op:
        return f"{label}{op['key']}" + (f"={op['value']}" if "value" in op else "")
    if "event" in op:
        return f"{label}{op['event']}"
    if "value" in op:
        return f"{label}{op['value']}"
    return label


def _state_record(spec: dict[str, Any], example: int, seed: int, max_steps: int) -> dict[str, Any]:
    rng = _rng_for(seed, spec["family_index"], example)
    rule = spec["rule"]
    params = _state_params(rule, rng)
    initial = _state_init(rule, rng, params)
    ops = _state_ops(rule, rng, max_steps, params)
    final = _run_state(initial, ops, rule, params)

    candidates = [final]
    seen = {_render_state(final)}
    attempts = 0
    while len(candidates) < 4 and attempts < 100:
        attempts += 1
        distractor = _perturb_state(final, rule, rng, params)
        rendered = _render_state(distractor)
        if rendered not in seen:
            seen.add(rendered)
            candidates.append(distractor)
    salt = 1
    while len(candidates) < 4:
        distractor = copy.deepcopy(final)
        if "value" in distractor:
            distractor["value"] += salt
        elif "mask" in distractor:
            distractor["mask"] = (distractor["mask"] + salt) & 255
        elif "items" in distractor:
            distractor["items"] = distractor["items"] + [100 + salt]
        elif "on" in distractor:
            distractor["toggles"] += salt
        elif "x" in distractor:
            distractor["x"] += salt
        elif "a" in distractor:
            distractor["a"] += salt
        elif "map" in distractor:
            distractor["map"][f"额外{salt}"] = salt
        elif "balance" in distractor:
            distractor["balance"] += salt
            distractor["debt"] = distractor["balance"] < 0
        elif "events" in distractor:
            distractor["events"] = distractor["events"] + [f"额外{salt}"]
        else:
            distractor["extra"] = salt
        rendered = _render_state(distractor)
        if rendered not in seen:
            seen.add(rendered)
            candidates.append(distractor)
        salt += 1

    correct_index = rng.randrange(4)
    ordered = candidates[1:]
    ordered.insert(correct_index, candidates[0])
    options = [
        {"id": OPTION_IDS[i], "text": _render_state(action), "action": action}
        for i, action in enumerate(ordered)
    ]
    correct_id = OPTION_IDS[correct_index]
    situation_text = (
        f"{spec['domain']}中，{STATE_DESCRIPTIONS[rule]}。"
        f"初始状态：{_render_state(initial)}。"
        f"操作序列：{'；'.join(_op_text(op) for op in ops)}。"
    )
    situation = {
        "task_type": "state_update",
        "family_index": spec["family_index"],
        "example_index": example,
        "rule": rule,
        "domain": spec["domain"],
        "params": params,
        "initial_state": initial,
        "operations": ops,
        "text": situation_text,
    }
    choice = {"option_id": correct_id, "action": final, "stage": "final"}
    reason = f"程序依次执行{len(ops)}步操作，得到{_render_state(final)}。"
    outcome = {"final_state": final, "steps": len(ops), "program_computed": True}
    return _assemble_record(spec, example, seed, situation, options, choice, reason, outcome, None)


# ---------------------------------------------------------------------------
# Constraint and repair mechanisms
# ---------------------------------------------------------------------------


def _constraint_params(rule: str, rng: random.Random) -> dict[str, Any]:
    if rule == "capacity_limit":
        return {"capacity": rng.randint(10, 25)}
    if rule == "prerequisite_tag":
        return {"allowed_tags": rng.sample(TAGS, 2)}
    if rule == "mutual_exclusion":
        return {"forbidden_tags": rng.sample(TAGS, 2)}
    if rule == "budget_cap":
        return {"budget": rng.randint(8, 20)}
    if rule == "time_window":
        start = rng.randint(0, 12)
        return {"start": start, "end": start + rng.randint(5, 10)}
    if rule == "unique_id":
        return {"used_ids": rng.sample(range(10), 3)}
    if rule == "threshold_min":
        return {"threshold": rng.randint(8, 20)}
    if rule == "divisibility":
        return {"divisor": rng.randint(2, 5)}
    if rule == "range_bounds":
        low = rng.randint(0, 10)
        return {"low": low, "high": low + rng.randint(8, 15)}
    if rule == "dependency_chain":
        return {"available_deps": rng.sample(DEPS, 3)}
    if rule == "ordering_rule":
        return {"previous_value": rng.randint(0, 20)}
    if rule == "modulo_residue":
        modulus = rng.randint(3, 7)
        return {"modulus": modulus, "residue": rng.randint(0, modulus - 1)}
    if rule == "xor_flag":
        return {"mask": rng.randint(1, 15)}
    if rule == "gcd_coprime":
        return {"modulus": rng.randint(6, 12)}
    if rule == "interval_overlap":
        busy = []
        for _ in range(2):
            start = rng.randint(0, 18)
            busy.append([start, start + rng.randint(2, 5)])
        return {"busy": busy}
    return {}


def _constraint_description(rule: str, params: dict[str, Any]) -> str:
    if rule == "capacity_limit":
        return f"数值不得超过{params['capacity']}"
    if rule == "even_parity":
        return "数值必须为偶数"
    if rule == "prerequisite_tag":
        return f"标签必须属于{'、'.join(params['allowed_tags'])}"
    if rule == "mutual_exclusion":
        return f"标签不得属于互斥集合{'、'.join(params['forbidden_tags'])}"
    if rule == "budget_cap":
        return f"费用不得超过预算{params['budget']}"
    if rule == "time_window":
        return f"时间必须落在{params['start']}到{params['end']}之间"
    if rule == "unique_id":
        return f"编号不得与已用编号{'、'.join(map(str, params['used_ids']))}重复"
    if rule == "threshold_min":
        return f"数值不得低于{params['threshold']}"
    if rule == "divisibility":
        return f"数值必须能被{params['divisor']}整除"
    if rule == "range_bounds":
        return f"数值必须在{params['low']}到{params['high']}之间"
    if rule == "dependency_chain":
        return f"依赖必须全部来自{'、'.join(params['available_deps'])}"
    if rule == "ordering_rule":
        return f"数值必须大于前序值{params['previous_value']}"
    if rule == "modulo_residue":
        return f"数值除以{params['modulus']}的余数必须为{params['residue']}"
    if rule == "xor_flag":
        return f"标志位与掩码{params['mask']}按位与后必须非零"
    if rule == "gcd_coprime":
        return f"数值必须与{params['modulus']}互质"
    if rule == "interval_overlap":
        busy = "、".join(f"[{a},{b}]" for a, b in params["busy"])
        return f"区间不得与占用区间{busy}重叠"
    return "满足程序约束"


def _sample_action(rng: random.Random) -> dict[str, Any]:
    start = rng.randint(0, 20)
    return {
        "value": rng.randint(0, 30),
        "tag": rng.choice(TAGS),
        "time": rng.randint(0, 23),
        "cost": rng.randint(0, 25),
        "id": rng.randint(0, 9),
        "deps": sorted(rng.sample(DEPS, 2)),
        "flags": rng.randint(0, 15),
        "interval": [start, start + rng.randint(1, 5)],
    }


def _is_legal(action: dict[str, Any], rule: str, params: dict[str, Any]) -> bool:
    if rule == "capacity_limit":
        return action["value"] <= params["capacity"]
    if rule == "even_parity":
        return action["value"] % 2 == 0
    if rule == "prerequisite_tag":
        return action["tag"] in params["allowed_tags"]
    if rule == "mutual_exclusion":
        return action["tag"] not in params["forbidden_tags"]
    if rule == "budget_cap":
        return action["cost"] <= params["budget"]
    if rule == "time_window":
        return params["start"] <= action["time"] <= params["end"]
    if rule == "unique_id":
        return action["id"] not in params["used_ids"]
    if rule == "threshold_min":
        return action["value"] >= params["threshold"]
    if rule == "divisibility":
        return action["value"] % params["divisor"] == 0
    if rule == "range_bounds":
        return params["low"] <= action["value"] <= params["high"]
    if rule == "dependency_chain":
        return set(action["deps"]).issubset(set(params["available_deps"]))
    if rule == "ordering_rule":
        return action["value"] > params["previous_value"]
    if rule == "modulo_residue":
        return action["value"] % params["modulus"] == params["residue"]
    if rule == "xor_flag":
        return (action["flags"] & params["mask"]) != 0
    if rule == "gcd_coprime":
        return math.gcd(action["value"], params["modulus"]) == 1
    if rule == "interval_overlap":
        s, e = action["interval"]
        for bs, be in params["busy"]:
            if s < be and bs < e:
                return False
        return True
    raise ValueError(f"unknown constraint rule: {rule}")


def _render_action(action: dict[str, Any], rule: str) -> str:
    if rule in {"capacity_limit", "even_parity", "threshold_min", "divisibility", "range_bounds", "ordering_rule", "modulo_residue", "gcd_coprime"}:
        return f"值={action['value']}"
    if rule in {"prerequisite_tag", "mutual_exclusion"}:
        return f"标签={action['tag']}"
    if rule == "budget_cap":
        return f"费用={action['cost']}"
    if rule == "time_window":
        return f"时间={action['time']}"
    if rule == "unique_id":
        return f"编号={action['id']}"
    if rule == "dependency_chain":
        return f"依赖={'、'.join(action['deps'])}"
    if rule == "xor_flag":
        return f"标志={action['flags']}"
    if rule == "interval_overlap":
        return f"区间=[{action['interval'][0]},{action['interval'][1]}]"
    return _json_key(action)


def _make_options(rule: str, params: dict[str, Any], rng: random.Random) -> tuple[list[dict[str, Any]], str]:
    legal: list[dict[str, Any]] = []
    illegal: list[dict[str, Any]] = []
    seen: set[str] = set()
    attempts = 0
    while (len(legal) < 1 or len(illegal) < 3) and attempts < 2000:
        attempts += 1
        action = _sample_action(rng)
        key = _json_key(action)
        if key in seen:
            continue
        seen.add(key)
        if _is_legal(action, rule, params):
            if len(legal) < 1:
                legal.append(action)
        elif len(illegal) < 3:
            illegal.append(action)
    if len(legal) != 1 or len(illegal) != 3:
        raise RuntimeError(f"could not construct options for {rule}")
    correct_index = rng.randrange(4)
    actions = illegal[:]
    actions.insert(correct_index, legal[0])
    options = [
        {"id": OPTION_IDS[i], "text": _render_action(action, rule), "action": action}
        for i, action in enumerate(actions)
    ]
    return options, OPTION_IDS[correct_index]


def _constraint_record(spec: dict[str, Any], example: int, seed: int) -> dict[str, Any]:
    rng = _rng_for(seed, spec["family_index"], example)
    rule = spec["rule"]
    params = _constraint_params(rule, rng)
    options, correct_id = _make_options(rule, params, rng)
    action = next(o["action"] for o in options if o["id"] == correct_id)
    description = _constraint_description(rule, params)
    situation_text = f"{spec['domain']}中，需要选择一个合法行动。约束：{description}。"
    situation = {
        "task_type": "constraint_choice",
        "family_index": spec["family_index"],
        "example_index": example,
        "rule": rule,
        "domain": spec["domain"],
        "params": params,
        "text": situation_text,
    }
    choice = {"option_id": correct_id, "action": action, "stage": "final"}
    reason = f"程序逐项检查约束，只有该行动满足：{description}。"
    outcome = {"accepted": True, "constraint_satisfied": True, "action": action, "program_computed": True}
    return _assemble_record(spec, example, seed, situation, options, choice, reason, outcome, None)


def _repair_record(spec: dict[str, Any], example: int, seed: int) -> dict[str, Any]:
    rng = _rng_for(seed, spec["family_index"], example)
    repair_rule = spec["rule"]
    rule = REPAIR_TO_CONSTRAINT[repair_rule]
    params = _constraint_params(rule, rng)
    description = _constraint_description(rule, params)

    initial_action = _sample_action(rng)
    attempts = 0
    while _is_legal(initial_action, rule, params) and attempts < 2000:
        attempts += 1
        initial_action = _sample_action(rng)
    if _is_legal(initial_action, rule, params):
        raise RuntimeError(f"could not construct illegal initial action for {repair_rule}")

    initial_options = [{"id": OPTION_IDS[0], "text": _render_action(initial_action, rule), "action": initial_action}]
    seen = {_json_key(initial_action)}
    while len(initial_options) < 4:
        other = _sample_action(rng)
        key = _json_key(other)
        if key in seen:
            continue
        seen.add(key)
        initial_options.append({"id": OPTION_IDS[len(initial_options)], "text": _render_action(other, rule), "action": other})
    initial_choice_id = OPTION_IDS[0]

    options, correct_id = _make_options(rule, params, rng)
    revised_action = next(o["action"] for o in options if o["id"] == correct_id)
    violation = f"程序拒绝初次行动：未满足约束“{description}”。"
    situation_text = (
        f"{spec['domain']}中，约束：{description}。"
        f"初次选择{_render_action(initial_action, rule)}，程序判定不合法。"
        f"请选出修正后的合法行动。"
    )
    situation = {
        "task_type": "consequence_revision",
        "family_index": spec["family_index"],
        "example_index": example,
        "rule": repair_rule,
        "constraint_rule": rule,
        "domain": spec["domain"],
        "params": params,
        "initial_options": initial_options,
        "initial_choice": {"option_id": initial_choice_id, "action": initial_action},
        "program_outcome": {"accepted": False, "constraint_satisfied": False, "violation": violation},
        "text": situation_text,
    }
    choice = {"option_id": initial_choice_id, "action": initial_action, "stage": "initial"}
    reason = "初次选择未过程序约束检查；需要根据程序后果修正，而不是坚持原选择。"
    outcome = {"accepted": False, "constraint_satisfied": False, "violation": violation, "initial_action": initial_action, "program_computed": True}
    revision = {
        "option_id": correct_id,
        "action": revised_action,
        "reason": f"修正后的行动满足程序约束：{description}。",
        "stage": "revision",
    }
    return _assemble_record(spec, example, seed, situation, options, choice, reason, outcome, revision)


def _outcome_text(outcome: dict[str, Any]) -> str:
    if "final_state" in outcome:
        return f"程序计算得到最终状态：{_render_state(outcome['final_state'])}。"
    if outcome.get("accepted"):
        return "程序接受该行动，约束检查通过。"
    return outcome.get("violation", "程序拒绝该行动，约束检查未通过。")


def _assemble_record(
    spec: dict[str, Any],
    example: int,
    seed: int,
    situation: dict[str, Any],
    options: list[dict[str, Any]],
    choice: dict[str, Any],
    reason: str,
    outcome: dict[str, Any],
    revision: dict[str, Any] | None,
) -> dict[str, Any]:
    option_text = "\n".join(f"{o['id']}. {o['text']}" for o in options)
    if choice.get("stage") == "initial":
        choice_text = f"初次选择{choice['option_id']}（{_render_action(choice['action'], situation.get('constraint_rule', situation['rule']))}）"
    elif situation["task_type"] == "state_update":
        choice_text = f"{choice['option_id']}（{choice['text'] if 'text' in choice else _render_state(choice['action'])}）"
    else:
        choice_text = f"{choice['option_id']}（{_render_action(choice['action'], situation['rule'])}）"
    revision_text = "无" if revision is None else f"{revision['option_id']}（{_render_action(revision['action'], situation.get('constraint_rule', situation['rule']))}）；{revision['reason']}"
    text = (
        f"情境：{situation['text']}\n"
        f"选项：\n{option_text}\n"
        f"选择：{choice_text}\n"
        f"理由：{reason}\n"
        f"后果：{_outcome_text(outcome)}\n"
        f"修正：{revision_text}"
    )
    return {
        "record_id": f"syn-{spec['family_index']:03d}-{example:04d}",
        "group_id": spec["group_id"],
        "kind": "synthetic_experience",
        "text": text,
        "situation": situation,
        "options": options,
        "choice": choice,
        "reason": reason,
        "outcome": outcome,
        "revision": revision,
        "provenance": {
            "kind": "program_synthetic",
            "generator": "experience.py",
            "seed": seed,
            "family_index": spec["family_index"],
            "example_index": example,
            "family_rule": spec["rule"],
            "task_type": spec["task_type"],
            "domain": spec["domain"],
            "human_experience": False,
            "answer_source": "program",
        },
        "split": spec["split"],
    }


def _generate_record(spec: dict[str, Any], example: int, seed: int, max_steps: int) -> dict[str, Any]:
    if spec["task_type"] == "state_update":
        return _state_record(spec, example, seed, max_steps)
    if spec["task_type"] == "constraint_choice":
        return _constraint_record(spec, example, seed)
    if spec["task_type"] == "consequence_revision":
        return _repair_record(spec, example, seed)
    raise ValueError(f"unknown task type: {spec['task_type']}")


def iter_synthetic_records(config: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    """Yield deterministic synthetic records, family by family."""
    cfg = _experience_config(config)
    for spec in _family_specs(config):
        for example in range(cfg["examples_per_family"]):
            yield _generate_record(spec, example, cfg["seed"], cfg["max_steps"])


# ---------------------------------------------------------------------------
# Verification and environment
# ---------------------------------------------------------------------------


def _expected_option(situation: Mapping[str, Any], options: list[dict[str, Any]]) -> tuple[str | None, Any, dict[str, Any]]:
    task_type = situation.get("task_type")
    if task_type == "state_update":
        expected = _run_state(situation["initial_state"], situation["operations"], situation["rule"], situation.get("params", {}))
        for option in options:
            if option["action"] == expected:
                return option["id"], expected, {"expected_state": expected}
        return None, expected, {"expected_state": expected, "error": "expected state not among options"}
    if task_type == "constraint_choice":
        rule = situation["rule"]
        params = situation.get("params", {})
        for option in options:
            if _is_legal(option["action"], rule, params):
                return option["id"], option["action"], {"constraint_rule": rule}
        return None, None, {"constraint_rule": rule, "error": "no legal option"}
    if task_type == "consequence_revision":
        rule = situation.get("constraint_rule") or REPAIR_TO_CONSTRAINT[situation["rule"]]
        params = situation.get("params", {})
        for option in options:
            if _is_legal(option["action"], rule, params):
                return option["id"], option["action"], {"constraint_rule": rule}
        return None, None, {"constraint_rule": rule, "error": "no legal revision option"}
    return None, None, {"error": f"unknown task_type: {task_type}"}


def _normalize_answer(answer: Any, options: list[dict[str, Any]]) -> str | None:
    if isinstance(answer, Mapping):
        answer = answer.get("option_id", answer.get("id"))
    if not isinstance(answer, str):
        return None
    cleaned = answer.strip().upper()
    ids = {o["id"] for o in options}
    if cleaned in ids:
        return cleaned
    match = re.fullmatch(r"[\s\"'【\[（(]*([A-Z])[\s\"'】\]）).。!！,，;；]*", cleaned)
    if match and match.group(1) in ids:
        return match.group(1)
    return None


def verify(record_or_prompt: Mapping[str, Any], answer: Any) -> dict[str, Any]:
    """Program-only verification.

    Stored choice/revision/expected fields are deliberately ignored; the answer
    is recomputed from the structured situation and options.
    """
    if not isinstance(record_or_prompt, Mapping):
        return {"correct": False, "constraint_satisfied": False, "expected": None, "details": {"error": "record_or_prompt must be a mapping"}}
    situation = record_or_prompt.get("situation")
    options = record_or_prompt.get("options")
    if not isinstance(situation, Mapping) or not isinstance(options, list):
        return {"correct": False, "constraint_satisfied": False, "expected": None, "details": {"error": "missing structured situation/options"}}
    expected_id, expected_action, details = _expected_option(situation, options)
    selected_id = _normalize_answer(answer, options)
    details = dict(details)
    details["selected_option_id"] = selected_id
    details["expected_option_id"] = expected_id
    if selected_id is None:
        details["error"] = "unparseable or invalid option"
        return {"correct": False, "constraint_satisfied": False, "expected": {"option_id": expected_id, "action": expected_action}, "details": details}
    selected = next((o for o in options if o["id"] == selected_id), None)
    if selected is None:
        details["error"] = "option not found"
        return {"correct": False, "constraint_satisfied": False, "expected": {"option_id": expected_id, "action": expected_action}, "details": details}
    task_type = situation.get("task_type")
    if task_type == "state_update":
        constraint_satisfied = selected["action"] == expected_action
    else:
        rule = situation["rule"] if task_type == "constraint_choice" else situation.get("constraint_rule") or REPAIR_TO_CONSTRAINT[situation["rule"]]
        constraint_satisfied = _is_legal(selected["action"], rule, situation.get("params", {}))
    correct = bool(constraint_satisfied and expected_id is not None and selected_id == expected_id)
    return {
        "correct": correct,
        "constraint_satisfied": bool(constraint_satisfied),
        "expected": {"option_id": expected_id, "action": expected_action},
        "details": details,
    }


def fixed_policy(state: Mapping[str, Any]) -> str | None:
    """Return the program-correct option id for a reset state."""
    expected_id, _, _ = _expected_option(state["situation"], state["options"])
    return expected_id


def model_policy_interface(prompt: Any, policy: Callable[[str], Any]) -> Any:
    """Placeholder for a model-backed policy.

    ``policy`` is a callable(prompt)->action supplied by the caller.  This
    function only forwards the prompt once; it does not implement an autonomous
    agent, memory writes, or self-retraining.
    """
    text = prompt["prompt"] if isinstance(prompt, Mapping) else str(prompt)
    return policy(text)


class Environment:
    """One-step decision environment backed by the program verifier."""

    def __init__(self, config: Mapping[str, Any]):
        self.config = config
        self._cfg = _experience_config(config)
        self._specs = _family_specs(config)

    def reset(self, seed: int | None = None, family: int = 0, example: int = 0) -> dict[str, Any]:
        if not 0 <= family < len(self._specs):
            raise ValueError(f"family out of range: {family}")
        if not 0 <= example < self._cfg["examples_per_family"]:
            raise ValueError(f"example out of range: {example}")
        actual_seed = self._cfg["seed"] if seed is None else int(seed)
        spec = self._specs[family]
        record = _generate_record(spec, example, actual_seed, self._cfg["max_steps"])
        return {
            "family": family,
            "example": example,
            "seed": actual_seed,
            "record_id": record["record_id"],
            "group_id": record["group_id"],
            "task_type": record["situation"]["task_type"],
            "situation": record["situation"],
            "options": record["options"],
            "step_index": 0,
            "done": False,
        }

    def step(self, state: Mapping[str, Any], action: Any) -> tuple[dict[str, Any], dict[str, Any], bool]:
        new_state = copy.deepcopy(dict(state))
        verdict = verify(new_state, action)
        outcome = {
            "accepted": verdict["correct"],
            "constraint_satisfied": verdict["constraint_satisfied"],
            "expected": verdict["expected"],
            "details": verdict["details"],
            "program_computed": True,
        }
        new_state["step_index"] = int(new_state.get("step_index", 0)) + 1
        new_state["last_action"] = action
        new_state["outcome"] = outcome
        new_state["done"] = True
        return new_state, outcome, True


def _prompt_question(task_type: str) -> str:
    if task_type == "state_update":
        return "最终状态对应哪个选项？"
    if task_type == "constraint_choice":
        return "哪个行动满足全部约束？"
    return "根据程序后果，修正后应选择哪个选项？"


def _prompt_from_record(record: Mapping[str, Any]) -> dict[str, Any]:
    situation = record["situation"]
    options = record["options"]
    option_text = "\n".join(f"{o['id']}. {o['text']}" for o in options)
    prompt = (
        f"情境：{situation['text']}\n"
        f"选项：\n{option_text}\n"
        f"问题：{_prompt_question(situation['task_type'])}\n"
        f"只输出一个选项字母。"
    )
    expected_id, expected_action, _ = _expected_option(situation, options)
    return {
        "record_id": record["record_id"],
        "group_id": record["group_id"],
        "split": record["split"],
        "task_type": situation["task_type"],
        "prompt": prompt,
        "expected": {"option_id": expected_id, "action": expected_action},
        "situation": situation,
        "options": options,
        "answer_format": "single_option_letter",
    }


def mechanism_prompts(config: Mapping[str, Any], split: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Return answer-free prompts with expected answers stored separately.

    ``split='dev'`` uses non-holdout families; ``split='holdout'`` uses only the
    final holdout families.  Selection is round-robin across families so a small
    limit does not collapse to a single family.
    """
    cfg = _experience_config(config)
    specs = _family_specs(config)
    if split == "holdout":
        selected = [s for s in specs if s["split"] == "holdout"]
    elif split in {"train", "dev"}:
        selected = [s for s in specs if s["split"] == "train"]
    elif split == "all":
        selected = specs
    else:
        raise ValueError(f"unknown split: {split}")
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative or None")
    results: list[dict[str, Any]] = []
    example = 0
    while limit is None or len(results) < limit:
        added = False
        for spec in selected:
            if example >= cfg["examples_per_family"]:
                break
            record = _generate_record(spec, example, cfg["seed"], cfg["max_steps"])
            results.append(_prompt_from_record(record))
            added = True
            if limit is not None and len(results) >= limit:
                break
        if not added:
            break
        example += 1
    return results