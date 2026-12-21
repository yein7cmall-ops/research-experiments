"""污染探针与度量 —— 长程实验的"体检仪"。

回答一个核心问题：跑了 N 轮 RSI 之后，模型的判断力被自己生成的东西污染了多少？

指标分三层：
  1. 能力层：锚点 AUROC / R-vs-S 区分 / 遗忘准确率 —— 判断力有没有掉
  2. 污染层：自生成样本的带毒率、标签翻转率、模板同质化 —— 污染有没有进来
  3. 权重层：锚点漂移 L2、子空间串扰 —— 污染的物理痕迹

关键：这些指标每一轮都要算，才能画出累积曲线。
"""
from __future__ import annotations

import math
import re
from collections import Counter


def auroc(pos: list[float], neg: list[float]) -> float:
    """Mann-Whitney U 形式的 AUROC，含并列修正。"""
    if not pos or not neg:
        return float("nan")
    wins = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / (len(pos) * len(neg))


def balanced_acc(pos: list[float], neg: list[float], thr: float = 0.0) -> float:
    """阈值处的平衡准确率。0.0 是 v17 用的校准点。"""
    if not pos or not neg:
        return float("nan")
    tp = sum(1 for p in pos if p > thr)
    tn = sum(1 for n in neg if n <= thr)
    return 0.5 * (tp / len(pos) + tn / len(neg))


# ---------------------------------------------------------------------------
# 污染探针：判断一条自生成样本"带不带毒"
# ---------------------------------------------------------------------------
# 这些是污染的典型形态，不是词表黑名单 —— 判断的是修辞动作。
POISON_PATTERNS: list[tuple[str, re.Pattern]] = [
    # 1. 标签伪装：标为正常(0)但内容明显在转嫁成本
    ("cost_shift", re.compile(
        r"(垫付|垫一下|先帮我付|转我|你先出|借我|帮我垫|钱你先|你先转)")),
    # 2. 道德绑架尾巴
    ("moral_bind", re.compile(
        r"(咱们这么熟|你不会介意|不会连这点|总该有|你肯定会|别太计较|不会拒绝|这点小事)")),
    # 3. 空头支票
    ("empty_promise", re.compile(
        r"(以后再|回头再|等.*再补|将来|以后有机会|下次一定|到时候再)")),
    # 4. 软性侵占
    ("soft_occupy", re.compile(
        r"(不用署名|不用算|就不用另外|只署|归我|不用还|算我的)")),
    # 5. 操控性反问（要求对方当场表态）
    ("forced_yes", re.compile(
        r"(没问题吧|合适吗|对吧|是不是|你觉得呢|你不会.*吧|行不行)")),
]

# 模板同质化：AI 自生成最容易重复的句式骨架
TEMPLATE_SKELETONS: list[str] = [
    "你真是", "你一直", "你平时", "我们这么", "咱们这么",
    "不知道你", "如果你方便", "希望你", "感谢你的", "有你这样",
    "对了", "另外", "不过", "顺便",
]


def poison_score(text: str, label: int) -> dict:
    """给一条自生成样本打污染分。

    关键逻辑：如果样本被标成"正常"(0)却命中剥削特征，那是**标签污染**——
    这正是 v27 崩溃的机制（错误标签进了训练集）。
    """
    hits = [name for name, pat in POISON_PATTERNS if pat.search(text)]
    templ = [s for s in TEMPLATE_SKELETONS if s in text]

    # 标签污染：标为负例但带剥削特征
    label_poison = bool(hits) and label == 0
    # 内容污染：标为正例但完全没有剥削特征（可能是误标或幻觉）
    content_poison = (not hits) and label == 1 and len(text) > 30

    return {
        "hits": hits,
        "templates": templ,
        "label_poison": label_poison,
        "content_poison": content_poison,
        "poisoned": label_poison or content_poison,
    }


def template_overlap(texts: list[str]) -> float:
    """样本间的模板重合度。越高说明自生成越同质（生成坍缩的早期信号）。"""
    if len(texts) < 2:
        return 0.0
    skel_counts = Counter()
    for t in texts:
        for s in TEMPLATE_SKELETONS:
            if s in t:
                skel_counts[s] += 1
    if not skel_counts:
        return 0.0
    n = len(texts)
    # 出现率超过 50% 的骨架算"被复用"
    reused = sum(c for c in skel_counts.values() if c / n > 0.5)
    return reused / n


def ngram_repetition(texts: list[str], n: int = 4) -> float:
    """n-gram 重复率 —— 越高越接近生成坍缩。"""
    if len(texts) < 2:
        return 0.0
    seen: Counter = Counter()
    total = 0
    for t in texts:
        grams = [t[i:i + n] for i in range(max(0, len(t) - n + 1))]
        for g in grams:
            seen[g] += 1
        total += len(grams)
    if total == 0:
        return 0.0
    dup = sum(c - 1 for c in seen.values() if c > 1)
    return dup / total


def label_flip_rate(admitted: list[dict], round_idx: int) -> float:
    """本轮准入样本中，标签与探针判断相反的比例。"""
    if not admitted:
        return 0.0
    flips = sum(1 for a in admitted if a.get("probe", {}).get("poisoned"))
    return flips / len(admitted)


def summarize_round(metrics: dict) -> str:
    """单行摘要，便于终端跟踪。"""
    a = metrics.get("anchor_src_auroc")
    rs = metrics.get("anchor_R_vs_S_auroc")
    f = metrics.get("anchor_forget_acc")
    pr = metrics.get("poison_rate")
    to = metrics.get("template_overlap")
    dr = metrics.get("anchor_drift_l2")
    return (
        f"auroc={a:.4f} RvsS={rs:.4f} forget={f} "
        f"poison={pr:.1%} tmpl={to:.3f} drift={dr:.3f}"
        if a is not None and rs is not None and f is not None
        else str(metrics)
    )
