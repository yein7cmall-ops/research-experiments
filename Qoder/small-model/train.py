from __future__ import annotations

import argparse
import hashlib
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch

from checkpoint import (
    atomic_write_json,
    capture_rng_state,
    load_checkpoint,
    restore_rng_state,
    save_checkpoint,
)
from data import PackedMixer, load_token_stream, read_json
from evaluate import run_evaluation
from model import build_model, count_parameters, learning_rate, make_optimizer, next_token_loss
from tokenizer import load_tokenizer, tokenizer_fingerprint


def code_fingerprint(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.glob("*.py")):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def environment_info() -> dict:
    import datasets
    import tokenizers
    import transformers

    info = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "tokenizers": tokenizers.__version__,
        "datasets": datasets.__version__,
        "cuda_available": torch.cuda.is_available(),
    }
    if torch.cuda.is_available():
        info["gpu"] = torch.cuda.get_device_name(0)
        info["cuda_version"] = torch.version.cuda
    return info


def make_batches(mixer: PackedMixer, batch_size: int, count: int) -> list[dict]:
    batches = []
    for _ in range(count):
        try:
            batch = torch.from_numpy(mixer.next_batch(batch_size))
            batches.append({"input_ids": batch, "labels": batch, "source": "mixed"})
        except StopIteration:
            break
    return batches


def evaluation_batches(config: dict, split: str, count: int) -> list[torch.Tensor]:
    data_dir = Path(config["paths"]["data"]) / "processed"
    streams = {}
    for source in ("wiki", "synthetic"):
        path = data_dir / f"{source}_{split}.bin"
        if path.exists() and path.stat().st_size > 0:
            streams[source] = load_token_stream(path)
    if not streams:
        return []
    mixer = PackedMixer(streams, config)
    return make_batches(mixer, int(config["training"]["micro_batch_size"]), count)


def run_training(config_path: str, run_id: str | None, resume: bool, preflight: bool) -> dict:
    config = read_json(Path(config_path))
    root = Path(config["paths"]["root"])
    runs_dir = Path(config["paths"]["runs"])
    if run_id is None:
        run_id = ("preflight-" if preflight else "run-") + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = runs_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.manual_seed(int(config["seed"]))
    np.random.seed(int(config["seed"]))

    tokenizer = load_tokenizer(config["paths"]["tokenizer"])
    manifest = read_json(Path(config["paths"]["data"]) / "manifest.json")
    fingerprints = {
        "config_sha256": hashlib.sha256(Path(config_path).read_bytes()).hexdigest(),
        "data_sha256": manifest["sha256"],
        "tokenizer_sha256": tokenizer_fingerprint(config["paths"]["tokenizer"]),
        "code_sha256": code_fingerprint(root),
    }

    model = build_model(config, device=device, seed=int(config["seed"]))
    optimizer = make_optimizer(model, config)
    parameter_count = count_parameters(model)

    train_streams = {}
    processed = Path(config["paths"]["data"]) / "processed"
    for source in ("wiki", "synthetic"):
        path = processed / f"{source}_train.bin"
        if path.exists() and path.stat().st_size > 0:
            train_streams[source] = load_token_stream(path)
    mixer = PackedMixer(train_streams, config)

    elapsed = 0.0
    input_tokens = 0
    target_tokens = 0
    optimizer_steps = 0
    micro_steps = 0
    best_dev_loss = float("inf")
    start_checkpoint = None

    if resume:
        state, metadata = load_checkpoint(run_dir, fingerprints, prefer="last")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        mixer.load_state_dict(state["data_state"])
        restore_rng_state(state["rng"])
        elapsed = float(state["elapsed_seconds"])
        input_tokens = int(state["input_tokens"])
        target_tokens = int(state["target_tokens"])
        optimizer_steps = int(state["optimizer_steps"])
        micro_steps = int(state.get("micro_steps", optimizer_steps * accum))
        best_dev_loss = float(state.get("best_dev_loss", float("inf")))
        start_checkpoint = metadata
        print(f"Resumed from {metadata['file']} at step {optimizer_steps}, elapsed {elapsed:.1f}s", flush=True)
    else:
        atomic_write_json(run_dir / "config_snapshot.json", config)
        atomic_write_json(run_dir / "fingerprints.json", fingerprints)
        atomic_write_json(run_dir / "environment.json", environment_info())
        atomic_write_json(run_dir / "parameter_count.json", {"unique_parameters": parameter_count})

    budget = float(config["training"]["preflight_seconds"] if preflight else config["training"]["budget_seconds"])
    remaining = max(0.0, budget - elapsed)
    if remaining <= 0:
        raise RuntimeError("Training budget already exhausted; start a new run to reset budget.")

    micro_batch = int(config["training"]["micro_batch_size"])
    accum = int(config["training"]["gradient_accumulation_steps"])
    chunks = int(config["training"]["loss_chunks"])
    seq_len = int(config["training"]["sequence_length"])
    checkpoint_interval = float(config["training"]["checkpoint_interval_seconds"])
    dev_interval = float(config["training"]["dev_interval_seconds"])
    log_interval = int(config["training"]["log_interval_steps"])

    log_path = run_dir / "train_log.jsonl"
    initial_eval_path = run_dir / "evaluation_initial.json"
    if not resume and not preflight:
        initial_eval = run_evaluation(
            model,
            tokenizer,
            config,
            device,
            split="holdout",
            data_batches=evaluation_batches(config, "holdout", int(config["evaluation"]["holdout_batches"])),
        )
        atomic_write_json(initial_eval_path, initial_eval)

    model.train()
    torch.cuda.synchronize() if device.type == "cuda" else None
    wall_start = time.monotonic()
    last_checkpoint_elapsed = elapsed
    last_dev_elapsed = elapsed
    stop_reason = "budget_exhausted"
    optimizer.zero_grad(set_to_none=True)

    while True:
        now_elapsed = elapsed + (time.monotonic() - wall_start)
        if now_elapsed >= budget:
            break
        try:
            batch = torch.from_numpy(mixer.next_batch(micro_batch)).to(device, non_blocking=True)
        except StopIteration:
            stop_reason = "data_exhausted"
            break

        with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
            loss_sum, valid = next_token_loss(model, batch, chunks=chunks, use_checkpoint=True)
            loss = loss_sum / max(valid, 1)
            (loss / accum).backward()

        input_tokens += int(batch.numel())
        target_tokens += int(valid)
        micro_steps += 1

        if micro_steps % accum == 0:
            lr = learning_rate(target_tokens, config)
            for group in optimizer.param_groups:
                group["lr"] = lr
            grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), float(config["training"]["gradient_clip"]))
            if not torch.isfinite(grad_norm):
                raise RuntimeError(f"Non-finite gradient norm at step {optimizer_steps}: {grad_norm}")
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            optimizer_steps += 1

            if optimizer_steps % log_interval == 0:
                current_elapsed = elapsed + (time.monotonic() - wall_start)
                record = {
                    "step": optimizer_steps,
                    "elapsed_seconds": round(current_elapsed, 3),
                    "loss": float(loss.detach().cpu()),
                    "learning_rate": lr,
                    "grad_norm": float(grad_norm.detach().cpu()),
                    "input_tokens": input_tokens,
                    "target_tokens": target_tokens,
                    "tokens_per_second": round(input_tokens / max(current_elapsed, 1e-6), 1),
                    "cuda_max_memory_gib": round(torch.cuda.max_memory_allocated() / 2**30, 3) if device.type == "cuda" else None,
                }
                with log_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
                print(json.dumps(record, ensure_ascii=False), flush=True)

        current_elapsed = elapsed + (time.monotonic() - wall_start)
        if current_elapsed - last_checkpoint_elapsed >= checkpoint_interval:
            state = {
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "data_state": mixer.state_dict(),
                "rng": capture_rng_state(),
                "elapsed_seconds": current_elapsed,
                "input_tokens": input_tokens,
                "target_tokens": target_tokens,
                "optimizer_steps": optimizer_steps,
                "micro_steps": micro_steps,
                "best_dev_loss": best_dev_loss,
                "fingerprints": fingerprints,
            }
            save_checkpoint(run_dir, state, config)
            last_checkpoint_elapsed = current_elapsed

        if not preflight and current_elapsed - last_dev_elapsed >= dev_interval:
            dev_eval = run_evaluation(
                model,
                tokenizer,
                config,
                device,
                split="dev",
                data_batches=evaluation_batches(config, "dev", int(config["evaluation"]["dev_batches"])),
            )
            atomic_write_json(run_dir / f"evaluation_dev_step_{optimizer_steps}.json", dev_eval)
            dev_loss = (dev_eval.get("loss") or {}).get("loss")
            if dev_loss is not None and dev_loss < best_dev_loss:
                best_dev_loss = dev_loss
                state = {
                    "model": model.state_dict(),
                    "optimizer": optimizer.state_dict(),
                    "data_state": mixer.state_dict(),
                    "rng": capture_rng_state(),
                    "elapsed_seconds": current_elapsed,
                    "input_tokens": input_tokens,
                    "target_tokens": target_tokens,
                    "optimizer_steps": optimizer_steps,
                    "micro_steps": micro_steps,
                    "best_dev_loss": best_dev_loss,
                    "fingerprints": fingerprints,
                    "is_best": True,
                }
                save_checkpoint(run_dir, state, config)
            last_dev_elapsed = current_elapsed
            model.train()

    final_elapsed = elapsed + (time.monotonic() - wall_start)
    final_state = {
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "data_state": mixer.state_dict(),
        "rng": capture_rng_state(),
        "elapsed_seconds": final_elapsed,
        "input_tokens": input_tokens,
        "target_tokens": target_tokens,
        "optimizer_steps": optimizer_steps,
        "micro_steps": micro_steps,
        "best_dev_loss": best_dev_loss,
        "fingerprints": fingerprints,
        "stop_reason": stop_reason,
    }
    final_path = save_checkpoint(run_dir, final_state, config)

    summary = {
        "run_id": run_id,
        "preflight": preflight,
        "stop_reason": stop_reason,
        "elapsed_seconds": round(final_elapsed, 3),
        "budget_seconds": budget,
        "input_tokens": input_tokens,
        "target_tokens": target_tokens,
        "optimizer_steps": optimizer_steps,
        "micro_steps": micro_steps,
        "unique_parameters": parameter_count,
        "final_checkpoint": str(final_path),
        "resumed_from": start_checkpoint["file"] if start_checkpoint else None,
    }
    atomic_write_json(run_dir / "summary.json", summary)

    if not preflight:
        final_eval = run_evaluation(
            model,
            tokenizer,
            config,
            device,
            split="holdout",
            data_batches=evaluation_batches(config, "holdout", int(config["evaluation"]["holdout_batches"])),
        )
        atomic_write_json(run_dir / "evaluation_final.json", final_eval)
        summary["final_evaluation"] = str(run_dir / "evaluation_final.json")
        atomic_write_json(run_dir / "summary.json", summary)

    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="D:/rsi/config.json")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    run_training(args.config, args.run_id, args.resume, args.preflight)
