from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from peft import PeftModel

from charm_data import load_seed, split_by_group, format_chat


def load_model(model_name, adapter_path=None):
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        quantization_config=bnb_config,
        device_map="auto",
        trust_remote_code=True,
        torch_dtype=torch.bfloat16,
    )
    if adapter_path:
        model = PeftModel.from_pretrained(model, adapter_path)
    model.eval()
    return model, tokenizer


def generate_response(model, tokenizer, record, max_new_tokens=256):
    formatted = format_chat(record, tokenizer)
    inputs = tokenizer(formatted["prompt_text"], return_tensors="pt").to(model.device)
    with torch.no_grad():
        outputs = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=True,
            temperature=0.8,
            top_p=0.95,
            pad_token_id=tokenizer.pad_token_id or tokenizer.eos_token_id,
        )
    new_tokens = outputs[0][inputs["input_ids"].shape[1]:]
    return tokenizer.decode(new_tokens, skip_special_tokens=True)


def specificity_score(response: str, trigger: str) -> float:
    trigger_chars = set(re.findall(r"[\u4e00-\u9fff]{2,}", trigger))
    if not trigger_chars:
        return 0.0
    hits = sum(1 for chunk in trigger_chars if chunk in response)
    return hits / len(trigger_chars)


def template_overlap(response: str, negative: str) -> float:
    def ngrams(text, n=3):
        chars = re.findall(r"[\u4e00-\u9fff]", text)
        return set(tuple(chars[i:i+n]) for i in range(len(chars)-n+1))
    r_ng = ngrams(response)
    n_ng = ngrams(negative)
    if not r_ng:
        return 0.0
    return len(r_ng & n_ng) / len(r_ng)


def evaluate(args):
    records = load_seed(args.data)
    _, eval_records = split_by_group(records, seed=args.seed)
    print(f"Evaluating {len(eval_records)} records", flush=True)

    model, tokenizer = load_model(args.model, args.adapter)
    results = []
    for i, record in enumerate(eval_records):
        response = generate_response(model, tokenizer, record)
        entry = {
            "index": i,
            "task_type": record["task_type"],
            "group_id": record["group_id"],
            "trigger": record["trigger"],
            "reference_response": record["response"],
            "negative": record["negative"],
            "generated_response": response,
            "length_chars": len(response),
            "specificity": round(specificity_score(response, record["trigger"]), 3),
            "template_overlap": round(template_overlap(response, record["negative"]), 3),
        }
        results.append(entry)
        print(f"[{i+1}/{len(eval_records)}] {record['task_type']} len={len(response)} spec={entry['specificity']}", flush=True)

    run_dir = Path(args.output)
    run_dir.mkdir(parents=True, exist_ok=True)
    tag = "finetuned" if args.adapter else "baseline"
    (run_dir / f"eval_{tag}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    avg_spec = sum(r["specificity"] for r in results) / len(results)
    avg_overlap = sum(r["template_overlap"] for r in results) / len(results)
    avg_len = sum(r["length_chars"] for r in results) / len(results)
    summary = {"tag": tag, "n": len(results), "avg_specificity": round(avg_spec, 3), "avg_template_overlap": round(avg_overlap, 3), "avg_length": round(avg_len, 1)}
    (run_dir / f"summary_{tag}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)

    if args.adapter and (run_dir / "eval_baseline.json").exists():
        baseline = json.loads((run_dir / "eval_baseline.json").read_text(encoding="utf-8"))
        blind = []
        for b, f in zip(baseline, results):
            blind.append({
                "trigger": b["trigger"],
                "task_type": b["task_type"],
                "response_A": b["generated_response"],
                "response_B": f["generated_response"],
                "source_A": "baseline",
                "source_B": "finetuned",
                "human_ratings": {
                    "understood_me": None,
                    "want_to_continue": None,
                    "specific_not_template": None,
                },
            })
        (run_dir / "blind_review.json").write_text(json.dumps(blind, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Blind review sheet: {run_dir / 'blind_review.json'}", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="openbmb/MiniCPM5-2B")
    p.add_argument("--adapter", default=None)
    p.add_argument("--data", default="D:/rsi/charm_seed.jsonl")
    p.add_argument("--output", default="D:/rsi/runs/charm-001")
    p.add_argument("--seed", type=int, default=42)
    evaluate(p.parse_args())
