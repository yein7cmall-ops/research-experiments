"""离线验算首次发放微步。无参数时自检；给定 JSON 时再逐项比对。"""

import argparse
import json
import sys
from math import exp, expm1, isfinite
from pathlib import Path
from statistics import fmean

CURRENTS = range(41)
DT = 0.025
STEPS = 240


def rate(x: float) -> float:
    return 1.0 if x == 0 else x / expm1(x)


def hh_first(current: int, refinement: int = 1) -> int:
    dt, steps = DT / refinement, STEPS * refinement
    v, n, h = -65.0, 0.31768, 0.59612
    for step in range(1, steps + 1):
        am = rate(-0.1 * (v + 40))
        m = am / (am + 4 * exp(-(v + 65) / 18))
        an = 0.1 * rate(-0.1 * (v + 55))
        bn = 0.125 * exp(-(v + 65) / 80)
        ah = 0.07 * exp(-(v + 65) / 20)
        bh = 1 / (1 + exp(-(v + 35) / 10))

        # 先用同一组旧状态算完三个导数，再同步更新。
        dv = (current + 120 * m**3 * h * (50 - v)
              + 36 * n**4 * (-77 - v) + 0.3 * (-54.387 - v))
        dn = an * (1 - n) - bn * n
        dh = ah * (1 - h) - bh * h
        v, n, h = v + dt * dv, n + dt * dn, h + dt * dh
        if not (isfinite(v) and 0 <= n <= 1 and 0 <= h <= 1):
            raise ValueError(f"HH 状态非法: I={current}, dt={dt}, step={step}")
        if v >= 0:
            return step
    return steps + 1


def lif_first(current: int) -> int:
    v = 0.0
    for step in range(1, STEPS + 1):
        v += DT * (current - 0.1 * v)
        if v >= 10:
            return step
    return STEPS + 1


def validate(name: str, values: list[int], steps: int = STEPS) -> None:
    if not isinstance(values, list) or len(values) != len(CURRENTS):
        raise ValueError(f"{name} 必须是长度为 {len(CURRENTS)} 的数组")
    for i, t in enumerate(values):
        if type(t) is not int or not 1 <= t <= steps + 1:  # 拒绝 JSON 布尔值和浮点数
            raise ValueError(f"{name}[{i}] 必须是 1..{steps + 1} 的整数")
        if i and t > values[i - 1]:
            raise ValueError(f"{name} 不满足单调非增: I={i - 1}->{i}, {values[i - 1]}->{t}")


def report_delay(label: str, base: list[int], other: list[int], refinement: int = 1) -> None:
    # 先统一到细网格再相减。未发放是窗口截断，不是一个延迟值。
    deltas = []
    changed = []
    for i, (a, b) in enumerate(zip(base, other, strict=True)):
        fired_a, fired_b = a <= STEPS, b <= STEPS * refinement
        if fired_a and fired_b:
            deltas.append((b - a * refinement) * (DT / refinement))
        elif fired_a != fired_b:
            changed.append(i)
    if not deltas:
        raise ValueError(f"{label}: 没有共同发放点，无法比较延迟")
    print(f"{label}: 共同发放={len(deltas)}, 发放状态不同的 I={changed}, "
          f"平均差={fmean(deltas):+.6f}, 平均绝对差={fmean(map(abs, deltas)):.6f}, "
          f"最大绝对差={max(map(abs, deltas)):.6f} (时间单位)")


def unique_keys(pairs: list[tuple[str, object]]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("JSON 对象含重复键")
    return obj


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, help="含 hh、lif 两个数组的 JSON 文件")
    args = parser.parse_args()

    reference = {"hh": [hh_first(i) for i in CURRENTS], "lif": [lif_first(i) for i in CURRENTS]}
    fine = [hh_first(i, 2) for i in CURRENTS]
    validate("HH dt=0.0125", fine, 2 * STEPS)
    for name, values in reference.items():
        validate(name, values)
    print(f"自检通过: I=0..40, 窗口={STEPS * DT:g}, 三组序列取值合法且单调非增")
    report_delay("HH - LIF (dt=0.025)", reference["lif"], reference["hh"])
    report_delay("HH (dt=0.0125) - HH (dt=0.025)", reference["hh"], fine, 2)

    if args.path is None:
        return 0
    try:
        with args.path.open(encoding="utf-8-sig") as stream:
            data = json.load(stream, object_pairs_hook=unique_keys)
        if not isinstance(data, dict) or data.keys() != reference.keys():
            raise ValueError("JSON 顶层必须是仅含 hh 和 lif 两个键的对象")
        for name in reference:
            validate(name, data[name])
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))

    mismatches = 0
    for name, expected in reference.items():
        for i, actual in enumerate(data[name]):
            if actual != expected[i]:
                print(f"{name} I={i}: 期望 {expected[i]}, 输入 {actual}", file=sys.stderr)
                mismatches += 1
    print(f"JSON 逐项比对: {mismatches}/{len(reference) * len(CURRENTS)} 项不一致")
    return int(mismatches != 0)


if __name__ == "__main__":
    sys.exit(main())
