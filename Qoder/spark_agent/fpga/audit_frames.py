"""离线审计原始帧：py -3.12 -B audit_frames.py capture.bin

只核对记录与协议的一致性。不运行智能体，不验证采集来源或上板事实。
报告中的 step 从 1 开始，错误中的 tick 从 0 开始。
"""

import argparse
import json
import stat
import sys
from functools import reduce
from operator import xor
from pathlib import Path
from typing import NamedTuple


FRAME_SIZE = 27
SNAPSHOT = 72
REUNION = 192
END = 384
STARTS = (0, SNAPSHOT, SNAPSHOT)
FRAME_COUNT = sum(END - start for start in STARTS)
SIZE = FRAME_COUNT * FRAME_SIZE
SCOPE = '仅核对离线记录一致性，来源未验证；仿真不是板上实测，通过审计不证明上板。'


class AuditError(ValueError):
    pass


class Record(NamedTuple):
    action: int
    sense: int
    feedback: int
    prediction: int
    budget: int
    motor: tuple[int, int, int]
    dark: int
    light: int
    weight_sum: int  # 54 个带符号权重之和模 65536，不能单独证明全状态相等


def decode(raw, where):
    flags = raw[0]
    if flags & 0xC0:
        raise AuditError(f'{where}: 保留位非零 0x{flags:02x}')
    if flags & 3 == 3:
        raise AuditError(f'{where}: 非法 action=3')
    return Record(flags & 3, (flags >> 2) & 7, flags >> 5, raw[1], raw[2],
                  tuple(raw[3:6]), raw[6], raw[7], int.from_bytes(raw[8:10], 'little'))


def parse_frame(data, index, run, tick):
    offset = index * FRAME_SIZE
    frame = data[offset:offset + FRAME_SIZE]
    where = f'帧 {index + 1} offset={offset} pass={run} tick={tick}'
    if frame[:2] != b'\xa5\x5a':
        raise AuditError(f'{where}: 帧头错误 {frame[:2].hex()}')
    p = frame[2:-1]
    if reduce(xor, p) != frame[-1]:
        raise AuditError(f'{where}: payload XOR 校验错误')
    if p[0] != 0xB4:
        raise AuditError(f'{where}: 协议标记错误 0x{p[0]:02x}')
    actual_tick = int.from_bytes(p[2:4], 'little')
    if (p[1], actual_tick) != (run, tick):
        raise AuditError(f'{where}: 次序错误，实际 pass={p[1]} tick={actual_tick}')
    return decode(p[4:14], where + ' 甲'), decode(p[14:24], where + ' 乙')


# Independent latency values from check_soma.hh_first, not an acceptance list
# learned from the incoming frames. 241 is the explicit no-spike sentinel.
HH = (241, 241, 170, 106, 82, 68, 59, 53, 48, 44, 41, 38, 36, 34, 32, 30,
      29, 28, 27, 26, 25, 24, 23, 23, 22, 22, 21, 20, 20, 20, 19, 19, 18,
      18, 18, 17, 17, 17, 16, 16, 16)


class State(NamedTuple):
    world: int = 0x13579BDF
    noise: int = 0x53AC91E7
    budget: int = 244
    priority: int = 0
    # Only conditional validation of observations. No command or action output.
    ages: tuple = (0, 0, 0)
    loads: tuple = (0, 0, 0)
    traces: tuple = (0, 0, 0)
    biases: tuple = (0, 0, 0)
    weights: tuple = (0,) * 54


def check_readout(dark, light):
    if dark not in HH[2:27] or light not in HH[2:27]:
        raise AuditError('非法首发读数')
    if dark == light:
        return 128
    ratio = 32 * abs(dark - light) // (dark + light)
    thresholds = (2, 4, 6, 9, 13, 18, 24)
    high = (140, 162, 183, 205, 226, 242, 250, 253)[sum(ratio >= k for k in thresholds)]
    return high if dark > light else 255 - high


def verify_record(state, r, where):
    """Check the recorded path, including saturation, from the prior accepted prefix.
    Deliberately never choose a site, replace a frame, or feed anything to the board.
    """
    motor = tuple(HH[min(40, max(4, 10 + 2 * age + (trace - load + 8) // 16))]
                  for age, trace, load in zip(state.ages, state.traces, state.loads))
    if r.motor != motor:
        raise AuditError(f'{where}: 三路首发时间错误，{r.motor} != {motor}')
    if r.weight_sum != sum(state.weights) % 65536:
        raise AuditError(f'{where}: 步前权重和不符')
    j = r.action
    a, b, c = r.sense >> 2, r.sense >> 1 & 1, r.sense & 1
    indexes = [18 * j + x for x in (a, 2+b, 4+c, 6+2*a+b, 10+2*a+c, 14+2*b+c)]
    offset = (sum(state.weights[x] for x in indexes) + 128) // 256
    expected = tuple(HH[min(26, max(2, 14 - state.biases[j] + d))] for d in (-offset, offset))
    if (r.dark, r.light) != expected:
        raise AuditError(f'{where}: 读出时间与已记录的突触更新不符')
    if check_readout(r.dark, r.light) != r.prediction:
        raise AuditError(f'{where}: 预测值与两路首发时间不符')
    err = abs(255 * r.feedback - r.prediction)
    ages = tuple(0 if i == j else min(9, x+1) for i, x in enumerate(state.ages))
    loads = tuple((7*x+4)//8 + 48*(i == j) for i, x in enumerate(state.loads))
    traces = [3*x//4 for x in state.traces]
    traces[j] = min(192, traces[j] + 11*max(0, err-122)//16)
    biases = list(state.biases)
    first = min(expected)
    biases[j] = max(-3, min(3, biases[j] + (first < 29) - (first > 29)))
    weights = list(state.weights)
    pair = 2*err + err//2 + err//8 + err//16
    gains = (err + err//2 + err//8, err + err//2 + err//4, 2*err, pair, pair, pair)
    for index, gain in zip(indexes, gains):
        weights[index] = max(-2048, min(2047, weights[index] + (gain if r.feedback else -gain)))
    return ages, loads, tuple(traces), tuple(biases), tuple(weights)


def check_step(state, r, run, tick, alt):
    """用实录 action 核对硬件步前数据和反馈写入时序。"""
    world, noise, budget, priority = state[:4]
    where = f'pass={run} tick={tick} {"乙" if alt else "甲"}'
    if r.budget != budget:
        raise AuditError(f'{where}: budget={r.budget}，应为 {budget}')
    first = min(r.motor)
    if first >= 241:  # hh_latency.v: 241 表示未放电
        raise AuditError(f'{where}: motor={r.motor} 无有效行动脉冲')
    if r.motor[r.action] != first or any(
        r.motor[(priority + i) % 3] == first for i in range((r.action - priority) % 3)
    ):
        raise AuditError(f'{where}: action={r.action} 不符合最早脉冲或轮转，'
                         f'motor={r.motor} 起点={priority}')

    cost = 2 + r.action
    funded = budget >= cost
    cues = (world >> (0, 8, 20)[r.action]) & 7
    sense = cues if funded else 0
    # 预算不足遮蔽输入而不改变隐藏目标。干预只反转已选台的反馈。
    a, b, c = cues >> 2, (cues >> 1) & 1, cues & 1
    target0 = a ^ b if tick >= REUNION else (b if alt and tick >= SNAPSHOT else a)
    feedback = (target0, b ^ c, noise & 1)[r.action]
    if run == 2 and alt and tick == SNAPSHOT:
        feedback ^= 1
    if (r.sense, r.feedback) != (sense, feedback):
        raise AuditError(f'{where}: sense/feedback={r.sense}/{r.feedback}，'
                         f'应为 {sense}/{feedback}')

    remaining = max(0, budget - (cost if funded else 1))
    budget = min(255, remaining + (1 if tick % 8 == 0 else 3))
    world ^= (world << 13) & 0xFFFFFFFF
    world ^= world >> 17
    world ^= (world << 5) & 0xFFFFFFFF
    bit = ((noise >> 30) ^ (noise >> 27)) & 1
    noise = ((noise << 1) & 0x7FFFFFFF) | bit
    return State(world, noise, budget, (r.action + 1) % 3, *verify_record(state, r, where))


def require_equal(expected, actual, where):
    if expected != actual:
        for key, x, y in zip(Record._fields, expected, actual):
            if x != y:
                raise AuditError(f'{where}: {key} 不符，期望 {x}，实际 {y}')


def differences(pairs, start):
    """逐字段列出差异步数和首次发生步；不能将校验值相同等同于权重相同。"""
    report = {}
    for i, key in enumerate(Record._fields):
        steps = [t + 1 for t, (left, right) in enumerate(pairs, start) if left[i] != right[i]]
        report[key] = {'count': len(steps), 'first_step': steps[0] if steps else None}
    return report


def losses(pairs):
    result = {'n': len(pairs)}
    for i, name in enumerate(('A', 'B')):
        errors = [abs(pair[i].prediction - 255 * pair[i].feedback) for pair in pairs]
        result[name] = {
            'mae': sum(errors) / (255 * len(errors)) if errors else None,
            'brier': sum(e * e for e in errors) / (255**2 * len(errors)) if errors else None,
        }
    result['different_predictions'] = sum(a.prediction != b.prediction for a, b in pairs)
    return result


def reunion_report(natural):
    # 只在 pass 0 同一 tick、同台、同输入且同目标的真实配对上计分。
    matched = [(tick, pair) for tick, pair in enumerate(natural) if tick >= REUNION
               and pair[0][:3] == pair[1][:3]]
    middle = (REUNION + END) // 2
    switched = [(tick, pair) for tick, pair in matched if pair[0].action == 0]
    early = losses([pair for tick, pair in switched if tick < middle])
    late = losses([pair for tick, pair in switched if tick >= middle])
    improvement = {}
    for side in ('A', 'B'):
        before, after = early[side]['brier'], late[side]['brier']
        improvement[side] = None if before is None or after is None else after < before
    return {
        'steps': [193, 384], 'candidate_ticks': END - REUNION,
        'same_action_sense_feedback': losses([pair for _, pair in matched]),
        'by_action': {str(j): losses([p for _, p in matched if p[0].action == j])
                      for j in range(3)},
        'action0_steps_193_288': early, 'action0_steps_289_384': late,
        'correction_hint': improvement,
        'interpretation': '取步前预测/255 对反馈的绝对误差均值及平方误差均值。'
                          '仅以变规则台 action=0 后半段 Brier 下降作为修正迹象；'
                          'null 表示缺少样本。访问与输入分布可变，不证明学习或因果。',
    }


def audit(data: bytes | str | Path) -> dict:
    """验证原始 bytes 或本地文件；失败抛出 AuditError，不重同步或跳过坏帧。"""
    if isinstance(data, (str, Path)):
        return audit_file(data)
    if len(data) != SIZE:
        raise AuditError(f'长度错误：必须恰为 {FRAME_COUNT} 帧、{SIZE} 字节，实际 {len(data)} 字节')
    natural = []
    intervention = []
    states = (State(), State())
    index = 0
    for run, start in enumerate(STARTS):
        if run:
            states = snapshot  # 不从前一个 pass 的末态接续
        for tick in range(start, END):
            left, right = parse_frame(data, index, run, tick)
            index += 1
            where = f'pass={run} tick={tick}'
            if run == 0:
                if tick < SNAPSHOT:
                    require_equal(left, right, where + ' 共同前缀')
                natural.append((left, right))
            else:
                base_a, base_b = natural[tick]
                require_equal(base_a, left, where + (' 原样重放甲' if run == 1 else ' 甲支污染'))
                if run == 1:
                    require_equal(base_b, right, where + ' 原样重放乙')
                elif tick == SNAPSHOT:
                    require_equal(base_b._replace(feedback=base_b.feedback ^ 1), right,
                                  where + ' 乙干预步只能改变反馈')
                else:
                    intervention.append((base_b, right))
            states = (check_step(states[0], left, run, tick, False),
                      check_step(states[1], right, run, tick, True))
            if run == 0 and tick + 1 == SNAPSHOT:
                snapshot = states

    effect = differences(intervention, SNAPSHOT + 1)
    if not any(effect[k]['count'] for k in ('action', 'prediction', 'motor', 'dark', 'light', 'weight_sum')):
        raise AuditError('pass=2 乙第 74..384 步未见任何后续可观察改变')
    comparable = [(x, y) for x, y in intervention if x[:3] == y[:3]]
    return {
        'scope': SCOPE, 'frames': index, 'prefix_equal_steps': SNAPSHOT,
        'observations_only': {
            'modified_site_zero_based': natural[SNAPSHOT][1].action,
            'weight_sum_differs': bool(effect['weight_sum']['count']),
            'matched_same_input_site_and_feedback': len(comparable),
            'matched_prediction_changes': sum(x.prediction != y.prediction for x, y in comparable),
            'post_intervention_action_changes': effect['action']['count'],
            'natural_action_changes_after_reunion': sum(x.action != y.action for x, y in natural[REUNION:]),
            'terminal_write_visible': False,
        },
        'exact_replay_steps': END - SNAPSHOT, 'unaffected_A_steps': END - SNAPSHOT,
        'B_feedback_flip_step': SNAPSHOT + 1,
        'B_followup_vs_natural': effect,
        'natural_divergence': differences(natural, 0),
        'history_steps_73_192': differences(natural[SNAPSHOT:REUNION], SNAPSHOT),
        'reunion': reunion_report(natural),
    }


def audit_file(path: str | Path) -> dict:
    path = Path(path)
    if str(path).startswith(('\\\\', '//')) or path.is_reserved() or not stat.S_ISREG(path.stat().st_mode):
        raise AuditError('只接受本地普通二进制文件')
    if (size := path.stat().st_size) != SIZE:
        raise AuditError(f'长度错误：必须恰为 {FRAME_COUNT} 帧、{SIZE} 字节，实际 {size} 字节')
    with path.open('rb') as f:
        return audit(f.read(SIZE + 1))


def main():
    parser = argparse.ArgumentParser(description=SCOPE)
    parser.add_argument('capture', help='本地原始二进制记录（1008 帧）')
    args = parser.parse_args()
    try:
        report = audit_file(args.capture)
    except (OSError, ValueError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
