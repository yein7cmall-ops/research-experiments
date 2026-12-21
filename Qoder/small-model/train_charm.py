from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import torch
from torch.utils.data import Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from peft import LoraConfig, get_peft_model, TaskType

from charm_data import load_seed, validate_record, split_by_group, format_chat, data_fingerprint


class CharmDataset(Dataset):
    def __init__(self, records, tokenizer, max_len=1024):
        self.items = []
        for record in records:
            formatted = format_chat(record, tokenizer)
            full_ids = tokenizer(formatted["text"], return_tensors="pt", truncation=True, max_length=max_len).input_ids[0]
            prompt_ids = tokenizer(formatted["prompt_text"], return_tensors="pt", truncation=True, max_length=max_len).input_ids[0]
            labels = full_ids.clone()
            labels[:len(prompt_ids)] = -100
            self.items.append({"input_ids": full_ids, "labels": labels})

    def __len__(self):
        return len(self.items)

    def __getitem__(self, idx):
        return self.items[idx]


def collate(batch):
    max_len = max(item["input_ids"].size(0) for item in batch)
    input_ids = torch.full((len(batch), max_len), 0, dtype=torch.long)
    labels = torch.full((len(batch), max_len), -100, dtype=torch.long)
    attention_mask = torch.zeros((len(batch), max_len), dtype=torch.long)
    for i, item in enumerate(batch):
        n = item["input_ids"].size(0)
        input_ids[i, :n] = item["input_ids"]
        labels[i, :n] = item["labels"]
        attention_mask[i, :n] = 1
    return {"input_ids": input_ids, "labels": labels, "attention_mask": attention_mask}


def train(args):
    records = load_seed(args.data)
    errors = []
    for r in records:
        errs = validate_record(r)
        if errs:
            errors.append({"group_id": r.get("group_id"), "errors": errs})
    if errors:
        raise ValueError(f"Invalid records: {errors}")

    train_records, eval_records = split_by_group(records, seed=args.seed)
    print(f"Train: {len(train_records)}, Eval: {len(eval_records)}", flush=True)

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        quantization_config=bnb_config,
        device_map="auto",
        trust_remote_code=True,
        torch_dtype=torch.bfloat16,
    )
    model.config.use_cache = False

    lora_config = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=args.rank,
        lora_alpha=args.rank * 2,
        lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    dataset = CharmDataset(train_records, tokenizer, max_len=args.max_len)
    dataloader = torch.utils.data.DataLoader(dataset, batch_size=1, shuffle=True, collate_fn=collate)

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr)
    total_steps = len(dataset) * args.epochs // args.grad_accum
    warmup_steps = max(1, int(total_steps * 0.1))

    run_dir = Path(args.output)
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.json").write_text(json.dumps(vars(args), ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "data_fingerprint.txt").write_text(data_fingerprint(records), encoding="utf-8")

    model.train()
    step = 0
    start = time.monotonic()
    log_path = run_dir / "train_log.jsonl"

    for epoch in range(args.epochs):
        for batch in dataloader:
            batch = {k: v.to(model.device) for k, v in batch.items()}
            with torch.autocast("cuda", dtype=torch.bfloat16):
                outputs = model(**batch)
                loss = outputs.loss / args.grad_accum
            loss.backward()

            if (step + 1) % args.grad_accum == 0:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                lr = args.lr * min(1.0, (step // args.grad_accum + 1) / warmup_steps)
                for g in optimizer.param_groups:
                    g["lr"] = lr
                optimizer.step()
                optimizer.zero_grad()

                opt_step = step // args.grad_accum + 1
                if opt_step % 5 == 0 or opt_step == total_steps:
                    elapsed = time.monotonic() - start
                    entry = {"step": opt_step, "epoch": epoch, "loss": float(loss * args.grad_accum), "lr": lr, "elapsed_s": round(elapsed, 1)}
                    with log_path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(entry) + "\n")
                    print(json.dumps(entry), flush=True)
            step += 1

    model.save_pretrained(str(run_dir / "adapter"))
    tokenizer.save_pretrained(str(run_dir / "adapter"))
    elapsed = time.monotonic() - start
    summary = {"total_seconds": round(elapsed, 1), "optimizer_steps": step // args.grad_accum, "train_records": len(train_records), "eval_records": len(eval_records)}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="openbmb/MiniCPM5-2B")
    p.add_argument("--data", default="D:/rsi/charm_seed.jsonl")
    p.add_argument("--output", default="D:/rsi/runs/charm-001")
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--grad-accum", type=int, default=8)
    p.add_argument("--max-len", type=int, default=1024)
    p.add_argument("--seed", type=int, default=42)
    train(p.parse_args())
