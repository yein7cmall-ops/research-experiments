"""Exploratory cross-encoder reranking of previously frozen top-10 candidates."""
import argparse
import json
from pathlib import Path
from statistics import mean

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from event_protocol import EventLogger, load_events
from retrieval import load_data, paired_ci, passages, scale


def main():
    parser = argparse.ArgumentParser()
    for flag in ("data", "trace", "model", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args()
    source = load_events(args.trace)
    if source[-1]["event_type"] != "benchmark.completed":
        raise ValueError("Incomplete retrieval trace")
    hits = {e["payload"]["question_id"]: e["payload"] for e in source
            if e["event_type"] == "memory.retrieval" and e["payload"]["strategy"] == "fusion"}
    questions = [q for q in load_data(args.data) if not q["question_id"].endswith("_abs")]
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output / "events.jsonl")
    log.context = {"strategy": "rerank", "retrieval_run_id": source[0]["run_id"]}
    tokenizer = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model, local_files_only=True).eval().cuda().half()
    results = []
    differences = []
    for start in range(0, len(questions), 8):
        batch = questions[start:start+8]
        pairs = []
        for q in batch:
            candidate = hits[q["question_id"]]
            for i, j in zip(candidate["indices"], candidate["pair_indices"], strict=True):
                pairs.append((q["question"], passages(q["haystack_sessions"][i])[j]))
        with log.operation("model", "model.rerank", model="ms-marco-MiniLM-L-6-v2", items=len(pairs)):
            inputs = tokenizer(pairs, padding=True, truncation=True, max_length=256, return_tensors="pt")
            with torch.inference_mode():
                scores = model(**inputs.to("cuda")).logits.float().view(len(batch), 10).tolist()
        for q, scores_for_query in zip(batch, scores, strict=True):
            candidate = hits[q["question_id"]]
            combined = [0.65 * (1 - rank/9) + 0.35 * relevance
                        for rank, relevance in enumerate(scale(scores_for_query))]
            order = sorted(range(10), key=combined.__getitem__, reverse=True)
            indices = [candidate["indices"][i] for i in order]
            ids = [q["haystack_session_ids"][i] for i in indices]
            gold = set(q["answer_session_ids"])
            result = {}
            for k in (1, 5, 10):
                found = gold.intersection(ids[:k])
                result[f"any@{k}"] = int(bool(found))
                result[f"all@{k}"] = int(found == gold)
                result[f"recall@{k}"] = len(found)/len(gold)
            results.append(result)
            differences.append(result["all@5"] - candidate["metrics"]["all@5"])
            log.emit("memory", "memory.retrieval", {"question_id": q["question_id"], "indices": indices,
                     "pair_indices": [candidate["pair_indices"][i] for i in order], "metrics": result})
    summary = {key: mean(r[key] for r in results) for key in results[0]}
    summary.update(n=len(results), delta_all5_vs_fusion=mean(differences), paired_95ci=paired_ci(differences))
    log.emit("benchmark", "benchmark.completed", summary)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()
