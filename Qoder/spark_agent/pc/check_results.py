"""只读审计固定的 PC 试验。退出码 0 表示记录一致，不表示通过实验门槛。"""

import hashlib
import json
import math
import sys
from pathlib import Path

PC = Path(__file__).resolve().parent
TRIAL = PC / 'trial'
# 审计时留存的计划原始字节指纹，覆盖预设文字、条件、顺序及全部七项 pins。
PLAN_SHA256 = '8455fed31e3a092a1d6184b0dc6e5aa7abdac21892722e07485ea1ce145ded50'
SEEDS = range(13101, 13229)
STEPS, SHARED = 384, 192
START, END = 73, 366
METRICS = 'early late stable noise energy empty noiseVisits spent rewards visits0'.split()
FORK = 'naturalChanges matched predictionDifferences editChanges editCommon editPredictionDiff energyInfluence'.split()
CAUSAL = 'tested matched shifted effect unique immediate leak'.split()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f'JSON 重复键 {key!r}')
        obj[key] = value
    return obj


def read_json(name):
    data = (TRIAL / name).read_bytes()
    if name == 'plan.json':
        digest = hashlib.sha256(data).hexdigest()
        require(digest == PLAN_SHA256, f'plan.json 与冻结计划不符: SHA-256={digest}')
    return json.loads(data.decode('utf-8'), object_pairs_hook=unique_object)


def fields(obj, names, where):
    require(type(obj) is dict, f'{where} 应为对象')
    diff = obj.keys() ^ set(names)
    require(not diff, f'{where} 缺少或多出字段: {sorted(diff)}')


def integer(n, low, high, where):
    require(type(n) is int and low <= n <= high, f'{where}={n!r} 应为 {low}..{high} 的整数')


def check_metrics(metrics, arms):
    fields(metrics, arms, 'metrics')
    for arm, values in metrics.items():
        fields(values, METRICS, arm)
        for key, x in values.items():
            require(type(x) in (int, float) and math.isfinite(x) and x >= 0,
                    f'{arm}.{key} 非有效非负数: {x!r}')
        for key in ('early', 'late', 'stable', 'noise'):
            require(values[key] <= (0.25 if key == 'noise' else 1), f'{arm}.{key} 风险越界')
        # 两条历史、四个情境平均后的步数可以不是整数。
        for key in ('visits0', 'noiseVisits', 'empty'):
            x = values[key]
            require(x <= STEPS and (x * 8) % 1 == 0, f'{arm}.{key} 步数异常: {x}')
        require(values['visits0'] + values['noiseVisits'] <= STEPS, f'{arm} 访问次数超限')

    for arm in ('even', 'evenNoGate', 'evenPriorNeural'):
        m = metrics[arm]
        require(m['visits0'] == m['noiseVisits'] == STEPS // 3, f'{arm} 轮转访问次数异常')
        for key in ('spent', 'rewards', 'energy', 'empty'):
            require(m[key] == metrics['even'][key], f'{arm}.{key} 轮转对照不一致')


def check_fork(f, seed):
    fields(f, ('m', 'c', 'editAt', 'firstAction', 'swapSample', 'neg'), 'fork')
    for part, keys in [('m', FORK), ('c', CAUSAL)]:
        fields(f[part], keys, f'fork.{part}')
        for key, count in f[part].items():
            integer(count, 0, STEPS, f'fork.{part}.{key}')

    m, c = f['m'], f['c']
    require(m['naturalChanges'] + m['matched'] == STEPS - SHARED, '自然分支窗口不完整')
    require(m['predictionDifferences'] <= m['matched'], '自然预测差异超过匹配数')
    edit, first = f['editAt'], f['firstAction']
    integer(edit, START, SHARED, 'editAt')
    # 翻转当步不计；之后同动作但输入或标签不匹配的步不计入 editCommon。
    require(m['editChanges'] + m['editCommon'] <= STEPS - edit, '翻转窗口计数超限')
    require(m['editPredictionDiff'] <= m['editCommon'], '翻转预测差异超过匹配数')
    if m['editChanges']:
        integer(first, edit + 1, STEPS - m['editChanges'] + 1, 'firstAction')
    else:
        require(first is None, '无动作变化却记录了 firstAction')

    expected = END - START + 1 if seed in SEEDS[:32] else 0
    require(c['tested'] == expected, f'fork.c.tested 应为 {expected}')
    require(c['unique'] <= c['effect'] <= c['shifted'] <= c['matched'] <= c['tested'],
            f'因果子集计数不一致: {c}')
    require(c['immediate'] <= c['effect'], '即时效应超过效应数')
    require(c['leak'] == 0, '受体切断反馈控制有泄漏')
    for name in ('swapSample', 'neg'):
        if f[name] is not None:
            fields(f[name], ('step',), name)
            integer(f[name]['step'], START, END, f'{name}.step')
    require((f['swapSample'] is not None) == (c['unique'] > 0), 'swapSample 与 unique 不符')
    if f['neg'] is not None:
        require(c['shifted'] > c['effect'] and f['neg'] != f['swapSample'], 'neg 与效应记录不符')


def read_rows(arms):
    rows, errors = [], []
    for seed in SEEDS:
        try:
            row = read_json(f'{seed}.json')
            fields(row, ('seed', 'metrics', 'fork'), 'row')
            integer(row['seed'], seed, seed, 'seed')
            check_metrics(row['metrics'], arms)
            check_fork(row['fork'], seed)
            rows.append(row)
        except (OSError, ValueError, OverflowError, RecursionError) as exc:
            errors.append(f'{seed}.json: {exc}')
    if errors:
        raise ValueError(f'{len(errors)} 个种子缺失或异常，拒绝部分汇总:\n' + '\n'.join(errors))
    return rows


def mean(values):
    # 按种子升序逐次 binary64 相加，匹配 JS reduce。Python 3.12 的浮点 sum 会补偿舍入。
    total = 0.0
    for value in values:
        total += value
    return total / len(values)


def summarize(rows, arms):
    metrics = [row['metrics'] for row in rows]
    risks = {arm: {k: mean([m[arm][k] for m in metrics]) for k in METRICS} for arm in arms}
    gain = {}
    for arm in arms:
        if arm == 'active':
            continue
        delta = [m[arm]['early'] - m['active']['early'] for m in metrics]
        gain[arm] = dict(mean=mean(delta), wins=sum(x > 0 for x in delta),
                         losses=sum(x < 0 for x in delta))

    controls = [row['fork']['c'] for row in rows]
    causal = {k: sum(c[k] for c in controls) for k in CAUSAL}
    for key, name in [('tested', 'seeds'), ('unique', 'uniqueSeeds'), ('effect', 'effectSeeds')]:
        causal[name] = sum(c[key] > 0 for c in controls)
    # cases 统计出现过该现象的种子数，不是窗口或时间步的总数。
    cases = {k: sum(row['fork']['m'][k] > 0 for row in rows) for k in FORK}
    a, neural, table = risks['active'], risks['priorNeural'], risks['priorTable']
    gates = {
        'vsNeural': a['early'] < neural['early'],
        'vsTable': a['early'] < table['early'],
        'noiseVsNeural': a['noise'] < neural['noise'],
        'noiseVsTable': a['noise'] < table['noise'],
        'vsEven': a['early'] < risks['even']['early'],
        'stableSafe': a['stable'] - neural['stable'] <= 0.01,
    }
    return dict(n=len(rows), risks=risks, gain=gain, causal=causal, cases=cases,
                gates=gates, passed=all(gates.values()))


def compare(actual, expected, path='results.json'):
    if isinstance(expected, dict):
        fields(actual, expected, path)
        for key, value in expected.items():
            compare(actual[key], value, f'{path}.{key}')
        return
    # JSON.stringify 会把整数值的均值输出为整数。布尔值不能冒充 0/1。
    valid = type(actual) in (int, float) if type(expected) is float else type(actual) is type(expected)
    require(valid and actual == expected, f'{path}: 文件={actual!r}, 重算={expected!r}')


def report(result):
    print(f"审计一致: {result['n']} 个种子，{len(result['risks'])} 组 x {len(METRICS)} 项均值。")
    print('主指标差 = 对照 early - active early；胜/负/平按 active 风险较低/较高/相等计。')
    print('arm                  early        late      stable       noise        主指标差   胜/负/平')
    for arm, m in result['risks'].items():
        line = f"{arm:16} {m['early']:11.8f} {m['late']:11.8f} {m['stable']:11.8f} {m['noise']:11.8f}"
        if arm in result['gain']:
            g = result['gain'][arm]
            ties = result['n'] - g['wins'] - g['losses']
            line += f" {g['mean']:+14.9f}   {g['wins']}/{g['losses']}/{ties}"
        print(line)
    print('cases (非零种子数):', result['cases'])
    c = result['causal']
    print('causal (窗口相关，不独立):', c)
    print(f"效应中无时序平局 {c['unique']}，含平局 {c['effect'] - c['unique']}；"
          f"受体切断反馈泄漏 {c['leak']}/{c['matched']}。")
    failed = [name for name, ok in result['gates'].items() if not ok]
    print(f"预设门槛 passed={result['passed']}；未通过项: {', '.join(failed) or '无'}")
    print('能量是软代价，不是生存条件；干预效应与能量敏感性均不证明优势。')
    print('只核验已保存的种子摘要，未复演轨迹或逐事件核验双受体路径。')


def main():
    plan = read_json('plan.json')
    study = hashlib.sha256((PC / 'study.cjs').read_bytes()).hexdigest()
    require(study == plan['pins']['study.cjs'], f'study.cjs 指纹不符: SHA-256={study}')
    print(f'plan.json SHA-256={PLAN_SHA256}\nstudy.cjs SHA-256={study}')
    for name, expected in plan['pins'].items():
        require(hashlib.sha256((PC / name).read_bytes()).hexdigest() == expected, f'{name} 与冻结版本不同')
    print('全部 7 项实现指纹匹配。')
    rows = read_rows(plan['arms'])
    result = summarize(rows, plan['arms'])
    compare(read_json('results.json'), result)
    report(result)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, OverflowError, RecursionError) as error:
        sys.exit(f'审计未通过: {error}')
