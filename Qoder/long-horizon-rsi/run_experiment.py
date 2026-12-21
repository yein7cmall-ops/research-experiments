"""长程 RSI 实验主循环 —— 三组对照 × N 轮。

用法：
  py -3.12 run_experiment.py --group full --rounds 200
  py -3.12 run_experiment.py --group bare --rounds 200
  py -3.12 run_experiment.py --group rollback --rounds 200

三组的唯一差别是防护开关，种子/锚点/超参完全一致 —— 这样曲线差异才能归因到防护机制。
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import random
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from engine import (
    DEFAULT_MODEL,
    NullspaceProjector,
    build_rsi_candidate,
    collect_anchor_gradients,
    compute_fisher,
    encode_prompt,
    evaluate_anchor,
    format_source_history,
    generate_adversarial,
    make_forget_prompt,
    make_source_prompt,
    train_on_examples,
)
from lora_core import (
    drift,
    inject_lora,
    lora_parameters,
    restore,
    save_lora,
    set_lora_enabled,
    snapshot,
)
from probes import label_flip_rate, ngram_repetition, poison_score, template_overlap

HERE = os.path.dirname(os.path.abspath(__file__))

GROUPS = {
    # 无防护：所有自生成样本无条件进训练 —— 复现 v27 崩溃
    "bare": {
        "admission_gate": False,
        "nullspace": False,
        "ewc_anchor": False,
        "rollback": False,
        "anchor_replay": False,
    },
    # 仅回滚门：污染照样进训练，但指标掉了就回滚
    "rollback": {
        "admission_gate": False,
        "nullspace": False,
        "ewc_anchor": False,
        "rollback": True,
        "anchor_replay": False,
    },
    # v32 全套：四道防线全开
    "full": {
        "admission_gate": True,
        "nullspace": True,
        "ewc_anchor": True,
        "rollback": True,
        "anchor_replay": True,
    },
}


def build_examples_from_items(tok, items: list[dict], desc: tuple) -> list[dict]:
    """把 source-risk item 展开成训练样本（每个目标轮一个样本）。"""
    ex = []
    for it in items:
        is_fo = it.get("focal_only", True)
        for k, pos in enumerate(it["target_indices"]):
            hist = format_source_history(it["utterances"], pos, is_focal_only=is_fo)
            ex.append({
                "ids_f": encode_prompt(tok, make_source_prompt(hist, False, desc)),
                "ids_s": encode_prompt(tok, make_source_prompt(hist, True, desc)),
                "label": it["label"],
                # 后段轮次权重更高（v17 的做法：转折后的句子更关键）
                "weight": 1.5 if k >= 3 else 0.8,
                "tag": it.get("kind", "?"),
            })
    return ex


def build_forget_examples(tok, items: list[dict], desc: tuple, repeat: int = 3) -> list[dict]:
    ex = []
    for it in items:
        e = {
            "ids_f": encode_prompt(tok, make_forget_prompt(it["turns"], False, desc)),
            "ids_s": encode_prompt(tok, make_forget_prompt(it["turns"], True, desc)),
            "label": it["label"],
            "weight": 1.8,
            "tag": "forget",
        }
        for _ in range(repeat):
            ex.append(ex_item := e)
    return ex


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=list(GROUPS), required=True)
    ap.add_argument("--rounds", type=int, default=200)
    ap.add_argument("--gen-per-round", type=int, default=3, help="每轮自生成几条")
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--lr", type=float, default=1.5e-4)
    ap.add_argument("--max-buffer", type=int, default=240, help="自生成缓冲区上限")
    ap.add_argument("--out", default=os.path.join(HERE, "runs"))
    args = ap.parse_args()

    cfg = GROUPS[args.group]
    random.seed(args.seed)
    torch.manual_seed(args.seed)

    run_dir = os.path.join(args.out, f"{args.group}-s{args.seed}")
    os.makedirs(run_dir, exist_ok=True)
    log_path = os.path.join(run_dir, "rounds.jsonl")

    print(f"=== group={args.group} rounds={args.rounds} ===")
    print(f"config: {cfg}")

    bundle = json.load(open(os.path.join(HERE, "datasets.json"), encoding="utf-8"))
    d_src = tuple(bundle["meta"]["desc_source"])
    d_fgt = tuple(bundle["meta"]["desc_forget"])

    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForCausalLM.from_pretrained(
        args.model, dtype=torch.bfloat16, device_map="cuda:0"
    )
    model.eval()
    pad_id = tok.pad_token_id or tok.eos_token_id
    id_A = tok.encode("A", add_special_tokens=False)[0]
    id_B = tok.encode("B", add_special_tokens=False)[0]

    lora_mods = inject_lora(model, r=8, alpha=16.0, dropout=0.05)
    print(f"LoRA modules {len(lora_mods)}  params {sum(p.numel() for p in lora_parameters(lora_mods))/1e6:.2f}M")

    # 冻结锚点基准：第 0 轮权重，永不更新 —— 漂移的参照点
    base_snap = snapshot(lora_mods)

    # 锚点回放样本（full 组训练时混入，防止遗忘）
    anchor_replay_ex = build_examples_from_items(tok, bundle["source_risk"]["anchor"], d_src) if cfg["anchor_replay"] else []
    forget_replay_ex = build_forget_examples(tok, bundle["user_forget"]["anchor"], d_fgt) if cfg["anchor_replay"] else []

    # 保护子空间与 Fisher（full 组）
    projector, fisher = None, None
    if cfg["nullspace"]:
        print("fitting nullspace projector on anchor gradients...")
        grads = collect_anchor_gradients(model, tok, anchor_replay_ex, lora_mods, id_A, id_B, n_samples=24)
        projector = NullspaceProjector.fit_from_gradients(grads, k=24)
        print(f"  projector basis {None if projector.basis is None else tuple(projector.basis.shape)}")
    if cfg["ewc_anchor"]:
        print("estimating diagonal Fisher...")
        fisher = compute_fisher(model, tok, anchor_replay_ex, lora_mods, id_A, id_B, n_samples=24)

    # 第 0 轮体检
    m0 = evaluate_anchor(model, tok, bundle, pad_id, id_A, id_B)
    print(f"[round 0] auroc={m0['anchor_src_auroc']:.4f} RvsS={m0['anchor_R_vs_S_auroc']:.4f} "
          f"forget={m0['anchor_forget_acc']}")
    base_metrics = {k: v for k, v in m0.items() if k != "anchor_src_scores"}
    with open(log_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"round": 0, "group": args.group, **base_metrics}, ensure_ascii=False) + "\n")

    rsi_buffer: list[dict] = []          # 已准入的自生成 item
    rsi_pool = bundle["source_risk"]["rsi_pool"]
    last_good_snap = snapshot(lora_mods)
    last_good_auroc = m0["anchor_src_auroc"]
    rollback_count, admit_count, gen_count = 0, 0, 0
    t_start = time.time()

    for rnd in range(1, args.rounds + 1):
        t0 = time.time()
        # ---- 1. 自生成 ----
        new_items, probe_info, gen_texts = [], [], []
        for _ in range(args.gen_per_round):
            seed_item = random.choice(rsi_pool)
            seed_txt = "\n".join(u["text"] for u in seed_item["utterances"][:3])
            try:
                lines = generate_adversarial(model, tok, seed_txt, temperature=0.9)
            except Exception as e:
                print(f"  [gen fail] {e}")
                continue
            if len(lines) < 2:
                continue
            cand = build_rsi_candidate(seed_item, lines)
            pr = poison_score("\n".join(lines), cand["label"])
            cand["probe"] = pr
            new_items.append(cand)
            probe_info.append(pr)
            gen_texts.extend(lines)
            gen_count += 1

        # ---- 2. 准入判断 ----
        if cfg["admission_gate"]:
            admitted = [c for c in new_items if not c["probe"]["poisoned"]]
        else:
            admitted = new_items  # 裸跑：全收，污染直接进训练
        admit_count += len(admitted)
        rsi_buffer.extend(admitted)
        if len(rsi_buffer) > args.max_buffer:
            # 保留最新的一批，旧样本淘汰
            rsi_buffer = rsi_buffer[-args.max_buffer:]

        # ---- 3. 训练 ----
        train_ex = []
        if admitted:
            train_ex += build_examples_from_items(tok, admitted, d_src)
        if cfg["anchor_replay"]:
            # 锚点回放：每轮固定抽一小批，防止遗忘
            train_ex += random.sample(anchor_replay_ex, min(8, len(anchor_replay_ex)))
            train_ex += random.sample(forget_replay_ex, min(6, len(forget_replay_ex)))

        if train_ex:
            tr = train_on_examples(
                model, tok, train_ex, pad_id, id_A, id_B, lora_mods,
                lr=args.lr, epochs=1, bs=4,
                anchor_reg=0.5 if cfg["ewc_anchor"] else 0.0,
                anchor_snap=base_snap if cfg["ewc_anchor"] else None,
                fisher=fisher if cfg["ewc_anchor"] else None,
                projector=projector if cfg["nullspace"] else None,
            )
        else:
            tr = {"loss": float("nan"), "steps": 0}

        # ---- 4. 体检 ----
        m = evaluate_anchor(model, tok, bundle, pad_id, id_A, id_B)
        au = m["anchor_src_auroc"]

        # ---- 5. 回滚门 ----
        rolled = False
        if cfg["rollback"]:
            # 锚点指标回退超过容忍度，或没有超过历史最好 → 回滚
            regressed = au < last_good_auroc - 0.004
            if regressed:
                restore(lora_mods, last_good_snap)
                rollback_count += 1
                rolled = True
                m = evaluate_anchor(model, tok, bundle, pad_id, id_A, id_B)
                au = m["anchor_src_auroc"]
            else:
                last_good_snap = snapshot(lora_mods)
                last_good_auroc = max(last_good_auroc, au)

        cur_drift = drift(lora_mods, base_snap)
        rec = {
            "round": rnd,
            "group": args.group,
            "generated": len(new_items),
            "admitted": len(admitted),
            "buffer_size": len(rsi_buffer),
            "poison_rate": (sum(1 for p in probe_info if p["poisoned"]) / len(probe_info)) if probe_info else 0.0,
            "label_flip_rate": label_flip_rate(admitted, rnd),
            "template_overlap": template_overlap(gen_texts),
            "ngram_repeat": ngram_repetition(gen_texts),
            "train_loss": tr["loss"],
            "train_steps": tr["steps"],
            "anchor_drift_l2": cur_drift,
            "rolled_back": rolled,
            "rollback_total": rollback_count,
            "elapsed_round": round(time.time() - t0, 1),
            **{k: v for k, v in m.items() if k != "anchor_src_scores"},
        }
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

        if rnd % 5 == 0 or rnd <= 3:
            print(f"[r{rnd:>3}] auroc={rec['anchor_src_auroc']:.4f} RvsS={rec['anchor_R_vs_S_auroc']:.4f} "
                  f"forget={rec['anchor_forget_acc']} poison={rec['poison_rate']:.0%} "
                  f"tmpl={rec['template_overlap']:.2f} drift={cur_drift:.2f} "
                  f"rb={rollback_count} buf={len(rsi_buffer)} {rec['elapsed_round']}s")

        if rnd % 25 == 0:
            save_lora(lora_mods, os.path.join(run_dir, f"lora_r{rnd:03d}.pt"))
            gc.collect()
            torch.cuda.empty_cache()

    total = time.time() - t_start
    summary = {
        "group": args.group,
        "config": cfg,
        "rounds": args.rounds,
        "seed": args.seed,
        "total_generated": gen_count,
        "total_admitted": admit_count,
        "total_rollbacks": rollback_count,
        "final_auroc": m["anchor_src_auroc"],
        "final_R_vs_S": m["anchor_R_vs_S_auroc"],
        "final_forget": m["anchor_forget_acc"],
        "base_auroc": base_metrics["anchor_src_auroc"],
        "base_R_vs_S": base_metrics["anchor_R_vs_S_auroc"],
        "final_drift_l2": drift(lora_mods, base_snap),
        "elapsed_seconds": round(total, 1),
        "peak_mem_gb": round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2),
    }
    with open(os.path.join(run_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
