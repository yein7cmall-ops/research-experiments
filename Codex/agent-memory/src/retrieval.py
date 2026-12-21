"""LongMemEval-S session ranking. Only the scorer sees evidence labels and IDs."""
import argparse
import hashlib
import json
import math
import random
import re
import time
from collections import Counter
from pathlib import Path
from statistics import mean

from event_protocol import EventLogger


DATA_SHA = "d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"
METHODS = ("bm25", "bge", "fusion")


def load_data(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != DATA_SHA:
            raise ValueError("Expected the pinned LongMemEval-S cleaned release")
    return json.loads(path.read_text(encoding="utf-8"))


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower())


def bm25(query, documents):
    terms = set(words(query))
    counts = [Counter(words(doc)) for doc in documents]
    lengths = [sum(doc.values()) for doc in counts]
    avg = max(1, mean(lengths))
    freq = Counter(term for doc in counts for term in terms if term in doc)
    weights = {t: math.log((len(counts) + 1) / (n + .5)) for t, n in freq.items()}
    return [sum(idf * doc[t] * 2.5 / (doc[t] + 1.5 * (.25 + .75 * size / avg))
                for t, idf in weights.items() if t in doc)
            for doc, size in zip(counts, lengths)]


class Encoder:
    def __init__(self, path):
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModel.from_pretrained(path, local_files_only=True).eval().to(self.device)
        if self.device == "cuda":
            self.model.half()

    def encode(self, texts):
        torch = self.torch
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        vectors = torch.empty((len(texts), self.model.config.hidden_size))
        with torch.inference_mode():
            for start in range(0, len(order), 128):
                ids = order[start:start + 128]
                batch = self.tokenizer([texts[i] for i in ids], padding=True, truncation=True,
                                       max_length=256, return_tensors="pt").to(self.device)
                cls = self.model(**batch).last_hidden_state[:, 0].float()
                vectors[ids] = torch.nn.functional.normalize(cls).cpu()
        return vectors


def scale(values):
    low, high = min(values), max(values)
    return [(v - low) / max(1e-8, high - low) for v in values]


def passages(session):
    pairs = []
    for turn in session:
        if turn["role"] == "user" or not pairs:
            pairs.append([turn["content"]])
        else:
            pairs[-1].append(turn["content"])
    return ["\n".join(pair) for pair in pairs]


def rank(query, sessions, vectors):
    # The first vector is the query. Each following vector represents a turn pair.
    similarities = (vectors[1:] @ vectors[0]).tolist()
    flat = bm25(query, ["\n".join(s) for s in sessions])
    lexical = bm25(query, [p for s in sessions for p in s])
    dense, local, best = [], [], []
    offset = 0
    for group in sessions:
        end = offset + len(group)
        dense.append(max(similarities[offset:end]))
        local.append(max(lexical[offset:end]))
        best.append(max(range(len(group)), key=lambda i: similarities[offset+i]))
        offset = end
    fusion = [0.55*d + 0.25*t + 0.20*s for d, t, s in zip(scale(dense), scale(local), scale(flat))]
    return {name: sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:10]
            for name, scores in zip(METHODS, (flat, dense, fusion))}, best


def paired_ci(values):
    rng = random.Random(7)
    estimates = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(3000))
    return [round(estimates[i], 5) for i in (75, 2924)]


def summarize(rows):
    summary = {}
    for category in ["all"] + sorted({row["category"] for row in rows}):
        subset = [r for r in rows if category == "all" or r["category"] == category]
        result = {"n": len(subset)}
        for method in METHODS:
            result[method] = {key: round(mean(r[method][key] for r in subset), 5)
                              for key in subset[0][method]}
        for base in METHODS[:-1]:
            differences = [r["fusion"]["all@5"] - r[base]["all@5"] for r in subset]
            result["fusion_minus_" + base] = {"delta_all@5": mean(differences),
                                                "paired_95ci": paired_ci(differences)}
        summary[category] = result
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--encoder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_data(args.data)
    questions = [q for q in data if not q["question_id"].endswith("_abs")]
    args.output.mkdir(parents=True, exist_ok=False)
    logger = EventLogger(args.output / "events.jsonl")
    encoder = Encoder(args.encoder)
    logger.emit("benchmark", "benchmark.started", {"dataset_sha256": DATA_SHA,
                "questions": len(questions), "excluded_abstentions": len(data)-len(questions),
                "encoder": "BAAI/bge-small-en-v1.5", "device": encoder.device})
    rows = []
    for start in range(0, len(questions), 16):
        batch = questions[start:start+16]
        histories = [[passages(s) for s in q["haystack_sessions"]] for q in batch]
        texts = []
        for q, sessions in zip(batch, histories):
            texts.append("Represent this sentence for searching relevant passages: " + q["question"])
            texts.extend(p for s in sessions for p in s)
        begin = time.perf_counter()
        vectors = encoder.encode(texts)
        logger.emit("model", "model.embedding.completed", {"model": "bge-small-en-v1.5",
                    "items": len(texts), "latency_ms": round((time.perf_counter()-begin)*1000, 2)})
        offset = 0
        for q, sessions in zip(batch, histories):
            end = offset + 1 + sum(map(len, sessions))
            ranked, best = rank(q["question"], sessions, vectors[offset:end])
            offset = end
            gold = set(q["answer_session_ids"])
            row = {"question_id": q["question_id"], "category": q["question_type"]}
            for method, indices in ranked.items():
                ids = [q["haystack_session_ids"][i] for i in indices]
                metrics = {}
                for k in (1, 5, 10):
                    hits = gold.intersection(ids[:k])
                    metrics[f"any@{k}"] = int(bool(hits))
                    metrics[f"all@{k}"] = int(hits == gold)
                    metrics[f"recall@{k}"] = len(hits) / len(gold)
                row[method] = metrics
                logger.emit("memory", "memory.retrieval", {"question_id": q["question_id"],
                            "strategy": method, "indices": indices, "pair_indices": [best[i] for i in indices],
                            "metrics": metrics, "category": q["question_type"]})
            rows.append(row)
        print(f"{len(rows)}/{len(questions)}", flush=True)
    summary = summarize(rows)
    logger.emit("benchmark", "benchmark.completed", summary["all"])
    for name, obj in [("summary", summary), ("per_question", rows)]:
        (args.output / f"{name}.json").write_text(json.dumps(obj, indent=2), encoding="utf-8")
    print(summary["all"])


if __name__ == "__main__":
    main()
