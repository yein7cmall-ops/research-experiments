from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from data import (
    assign_splits,
    build_data_manifest,
    deduplicate_records,
    normalize_text,
    write_json,
    write_token_bin,
)
from experience import iter_synthetic_records
from tokenizer import load_tokenizer, train_tokenizer


def iter_wiki_records(raw_path: Path, config: dict):
    with raw_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            text = normalize_text(row.get("text", ""))
            if not text.strip():
                continue
            yield {
                "record_id": f"wiki-{row.get('id')}",
                "group_id": f"wiki-{row.get('id')}",
                "kind": "public_text",
                "text": text,
                "situation": None,
                "options": None,
                "choice": None,
                "reason": None,
                "outcome": None,
                "revision": None,
                "provenance": {
                    "kind": "public_corpus",
                    "repo": config["dataset"]["repo"],
                    "config": config["dataset"]["config"],
                    "revision": config["dataset"]["revision"],
                    "licenses": config["dataset"]["licenses"],
                    "title": row.get("title"),
                    "url": row.get("url"),
                },
                "split": None,
            }


def prepare(config_path: str) -> dict:
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    root = Path(config["paths"]["root"])
    data_dir = Path(config["paths"]["data"])
    raw_path = data_dir / "raw" / "wiki_zh_sample.jsonl"
    if not raw_path.exists():
        raise FileNotFoundError(f"Missing raw corpus: {raw_path}")

    start = time.time()
    records = list(iter_wiki_records(raw_path, config))
    records.extend(iter_synthetic_records(config))
    records = list(assign_splits(deduplicate_records(records), config))

    splits = {"train": [], "dev": [], "holdout": []}
    for record in records:
        splits[record["split"]].append(record)

    train_texts = [record["text"] for record in splits["train"]]
    tokenizer_char_budget = 20_000_000
    sampled_texts = []
    sampled_chars = 0
    for text in train_texts:
        if sampled_chars >= tokenizer_char_budget:
            break
        sampled_texts.append(text)
        sampled_chars += len(text)
    print(f"Training tokenizer on {len(sampled_texts)} train documents, {sampled_chars} chars", flush=True)
    tokenizer_meta = train_tokenizer(sampled_texts, config, config["paths"]["tokenizer"])
    tokenizer_meta["tokenizer_train_chars"] = sampled_chars
    tokenizer_meta["tokenizer_train_documents"] = len(sampled_texts)
    tokenizer = load_tokenizer(config["paths"]["tokenizer"])
    print("Tokenizer trained; writing token shards", flush=True)

    stats = {"splits": {}, "sources": {}}
    for split, split_records in splits.items():
        wiki_texts = [r["text"] for r in split_records if r["kind"] == "public_text"]
        synth_texts = [r["text"] for r in split_records if r["kind"] == "synthetic_experience"]
        wiki_stat = write_token_bin(data_dir / "processed" / f"wiki_{split}.bin", wiki_texts, tokenizer)
        synth_stat = write_token_bin(data_dir / "processed" / f"synthetic_{split}.bin", synth_texts, tokenizer)
        stats["splits"][split] = {
            "records": len(split_records),
            "wiki": wiki_stat,
            "synthetic": synth_stat,
            "total_tokens": wiki_stat["tokens"] + synth_stat["tokens"],
        }

    train_total = stats["splits"]["train"]["total_tokens"]
    train_synth = stats["splits"]["train"]["synthetic"]["tokens"]
    stats["actual_synthetic_token_fraction"] = train_synth / train_total if train_total else 0.0
    stats["target_synthetic_token_fraction"] = config["dataset"]["synthetic_token_fraction"]
    stats["min_train_tokens_required"] = config["dataset"]["min_train_tokens"]
    stats["train_tokens_sufficient"] = train_total >= config["dataset"]["min_train_tokens"]

    manifest = build_data_manifest(config, stats, tokenizer_meta)
    write_json(data_dir / "manifest.json", manifest)
    write_json(data_dir / "records_index.json", {
        "total_records": len(records),
        "by_split": {split: len(items) for split, items in splits.items()},
        "by_kind": {
            "public_text": sum(1 for r in records if r["kind"] == "public_text"),
            "synthetic_experience": sum(1 for r in records if r["kind"] == "synthetic_experience"),
        },
    })

    report = {
        "elapsed_seconds": round(time.time() - start, 2),
        "train_tokens": train_total,
        "actual_synthetic_fraction": stats["actual_synthetic_token_fraction"],
        "train_tokens_sufficient": stats["train_tokens_sufficient"],
        "manifest_sha256": manifest["sha256"],
    }
    write_json(data_dir / "prepare_report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not stats["train_tokens_sufficient"]:
        raise RuntimeError("Prepared training tokens are below the configured minimum; do not start training.")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="D:/rsi/config.json")
    args = parser.parse_args()
    prepare(args.config)
