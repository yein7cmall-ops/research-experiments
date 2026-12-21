from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from checkpoint import load_checkpoint
from data import read_json
from model import build_model, count_parameters
from tokenizer import load_tokenizer, tokenizer_fingerprint


def audit(run_dir: str, config_path: str) -> dict:
    run = Path(run_dir)
    config = read_json(Path(config_path))
    summary = read_json(run / "summary.json")
    fingerprints = read_json(run / "fingerprints.json")
    state, metadata = load_checkpoint(run, fingerprints, prefer="last")

    device = torch.device("cpu")
    model = build_model(config, device=device, seed=int(config["seed"]))
    model.load_state_dict(state["model"])
    parameters = count_parameters(model)

    initial = read_json(run / "evaluation_initial.json")
    final = read_json(run / "evaluation_final.json")
    log_path = run / "train_log.jsonl"
    logs = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    checks = {
        "summary_exists": (run / "summary.json").exists(),
        "checkpoint_loads": metadata.get("file") is not None,
        "parameter_count_matches": parameters == summary.get("unique_parameters"),
        "budget_3600": summary.get("budget_seconds") == 3600.0,
        "elapsed_at_least_budget": summary.get("elapsed_seconds", 0) >= 3600.0,
        "stop_reason_budget": summary.get("stop_reason") == "budget_exhausted",
        "optimizer_steps_positive": summary.get("optimizer_steps", 0) > 0,
        "initial_eval_exists": (run / "evaluation_initial.json").exists(),
        "final_eval_exists": (run / "evaluation_final.json").exists(),
        "human_fields_null": all(
            item.get("author_identification") is None
            and item.get("reader_preference_distribution") is None
            and item.get("expression_quality") is None
            for item in final.get("review_sheet", {}).get("probes", [])
        ),
        "loss_logs_present": len(logs) > 0,
        "final_loss_not_nan": all(torch.isfinite(torch.tensor(entry["loss"])) for entry in logs),
    }
    report = {
        "run_dir": str(run),
        "summary": summary,
        "checkpoint_metadata": metadata,
        "unique_parameters": parameters,
        "initial_overall_loss": (initial.get("loss") or {}).get("loss"),
        "final_overall_loss": (final.get("loss") or {}).get("loss"),
        "log_entries": len(logs),
        "checks": checks,
        "all_checks_passed": all(checks.values()),
    }
    out = run / "audit_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--config", default="D:/rsi/config.json")
    args = parser.parse_args()
    audit(args.run_dir, args.config)
