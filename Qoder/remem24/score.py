"""按完整 split 评分。total 是标签位数，questions 是题数，delta 为预测减基线。

混淆矩阵行是真值，列是预测。宏 F1 固定平均 A/B/C，零分母按 0 处理。
缺题或长度错误时仍输出全分母诊断，但 ok=false，退出码为 2。
"""

import argparse
import json
import random
from collections import Counter, defaultdict
from itertools import product
from statistics import quantiles


LABELS = "ABC"
CHOICES = LABELS + "?"
COLUMNS = tuple(product(LABELS, CHOICES)) + (
    "questions", "invalid_questions", "multi_questions", "multi_correct",
)
RATES = ("accuracy", "macro_f1", "multi_exact_match")
REPETITIONS = 2000
SEED = 42


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def load_gold(path):
    with open(path, encoding="utf-8-sig") as stream:
        gold = json.load(stream, object_pairs_hook=unique_object)
    if not isinstance(gold, dict) or not gold:
        raise ValueError("gold must be a nonempty object")
    for qid, item in gold.items():
        if not qid.strip() or not isinstance(item, dict):
            raise ValueError(f"invalid gold entry: {qid!r}")
        for key in ("split", "labels", "cluster"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f"invalid gold {key}: {qid!r}")
        if any(c not in LABELS for c in item["labels"]):
            raise ValueError(f"invalid gold labels: {qid!r}")
    return gold


def load_predictions(path, gold):
    predictions = {}
    with open(path, encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line, object_pairs_hook=unique_object)
                if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                    raise ValueError("expected an object with a string id")
                qid = row["id"]
                if qid not in gold:
                    raise ValueError(f"unknown id: {qid!r}")
                if qid in predictions:
                    raise ValueError(f"duplicate id: {qid!r}")
                predictions[qid] = row.get("pred")
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc
    return predictions


def align(gold, ids, predictions, source, errors):
    """不截断或补齐错位字符串，避免误把错位前缀判为正确。"""
    answers = {}
    for qid in ids:
        size = len(gold[qid]["labels"])
        text = predictions.get(qid)
        if isinstance(text, str) and len(text) == size:
            answers[qid] = "".join(c if c in LABELS else "?" for c in text)
            continue
        if qid not in predictions:
            kind = "missing_id"
        elif not isinstance(text, str):
            kind = "invalid_pred"
        else:
            kind = "length_mismatch"
        errors.append({"source": source, "id": qid, "error": kind,
                       "expected": size, "actual": len(text) if isinstance(text, str) else None})
        answers[qid] = "?" * size
    return answers


def cluster_row(gold, ids, answers):
    """每个问题 cluster 一行可相加的计数，保留同一问题的所有题和标签位。"""
    counts = Counter(questions=len(ids))
    for qid in ids:
        truth, pred = gold[qid]["labels"], answers[qid]
        counts.update(zip(truth, pred))
        counts["invalid_questions"] += "?" in pred
        if len(truth) > 1:
            counts["multi_questions"] += 1
            counts["multi_correct"] += truth == pred
    return tuple(counts[key] for key in COLUMNS)


def summarize(rows):
    counts = dict(zip(COLUMNS, map(sum, zip(*rows))))
    matrix = {a: {b: counts[a, b] for b in CHOICES} for a in LABELS}
    support = {a: sum(matrix[a].values()) for a in LABELS}
    total = sum(support.values())
    correct = sum(matrix[a][a] for a in LABELS)
    recall = {}
    f1 = []
    for a in LABELS:
        tp = matrix[a][a]
        predicted = sum(matrix[b][a] for b in LABELS)
        recall[a] = tp / support[a] if support[a] else 0.0
        denominator = support[a] + predicted
        f1.append(2 * tp / denominator if denominator else 0.0)
    multi = counts["multi_questions"]
    return {
        "questions": counts["questions"], "total": total, "correct": correct,
        "invalid": sum(matrix[a]["?"] for a in LABELS),
        "invalid_questions": counts["invalid_questions"],
        "accuracy": correct / total, "confusion": matrix, "recall": recall,
        "macro_f1": sum(f1) / len(LABELS),
        "multi_questions": multi, "multi_correct": counts["multi_correct"],
        "multi_exact_match": counts["multi_correct"] / multi if multi else None,
    }


def interval(values):
    if not values:
        return None
    if len(values) == 1:
        return values * 2
    cuts = quantiles(values, n=40, method="inclusive")
    return [cuts[0], cuts[-1]]


def score_group(gold, ids, systems):
    groups = defaultdict(list)
    for qid in ids:
        groups[gold[qid]["cluster"]].append(qid)
    clusters = [groups[key] for key in sorted(groups)]
    runs = [[cluster_row(gold, group, answers) for group in clusters] for answers in systems]

    def measure(indices):
        # 两套预测使用同一串有放回抽取的 cluster 下标，先算差再取分位数。
        stats = [summarize(run[i] for i in indices) for run in runs]
        if len(stats) == 2:
            candidate, baseline = stats
            stats.append({key: candidate[key] - baseline[key] if candidate[key] is not None else None
                          for key in RATES})
        return stats

    population = range(len(clusters))
    results = measure(population)
    samples = [defaultdict(list) for _ in results]
    rng = random.Random(SEED)
    for _ in range(REPETITIONS):
        draw = rng.choices(population, k=len(clusters))
        for bucket, stats in zip(samples, measure(draw)):
            for key in RATES:
                # 全为单偏好题的重采样没有多偏好分母。
                if stats[key] is not None:
                    bucket[key].append(stats[key])
    for stats, bucket in zip(results, samples):
        for key in RATES:
            stats[key + "_ci95"] = interval(bucket[key])
    result = results[0]
    result["clusters"] = len(clusters)
    if len(results) == 3:
        result["baseline"], result["delta"] = results[1:]
    return result


def evaluate(gold, predictions, baseline=None, splits=None):
    available = {item["split"] for item in gold.values()}
    # 自动识别只看主预测；空文件无法推断范围，按全部缺失报告。
    selected = set(splits or ()) or {gold[qid]["split"] for qid in predictions} or available
    if selected - available:
        raise ValueError(f"unknown split: {sorted(selected - available)}")
    by_split = {name: [] for name in sorted(selected)}
    for qid, item in gold.items():
        if item["split"] in by_split:
            by_split[item["split"]].append(qid)
    ids = [qid for group in by_split.values() for qid in group]
    errors = []
    systems = [align(gold, ids, predictions, "pred", errors)]
    if baseline is not None:
        systems.append(align(gold, ids, baseline, "baseline", errors))
    overall = score_group(gold, ids, systems)
    return {
        "ok": not errors, "errors": errors, "splits": list(by_split),
        "bootstrap": {"unit": "cluster", "repetitions": REPETITIONS, "seed": SEED},
        "overall": overall,
        "by_split": {name: overall if len(by_split) == 1 else score_group(gold, group, systems)
                     for name, group in by_split.items()},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold")
    parser.add_argument("pred")
    parser.add_argument("--baseline")
    parser.add_argument("--split", nargs="+", action="extend", help="只评指定的一个或多个 split")
    args = parser.parse_args(argv)
    try:
        gold = load_gold(args.gold)
        predictions = load_predictions(args.pred, gold)
        baseline = load_predictions(args.baseline, gold) if args.baseline is not None else None
        report = evaluate(gold, predictions, baseline, args.split)
    except (OSError, ValueError) as exc:
        report = {"ok": False, "errors": [{"error": str(exc)}]}
    print(json.dumps(report, allow_nan=False))
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
