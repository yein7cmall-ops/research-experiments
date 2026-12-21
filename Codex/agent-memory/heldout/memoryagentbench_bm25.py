"""Independent MemoryAgentBench FactConsolidation retrieval check.

The ranker never reads answers or serial numbers. The scorer uses the released
answer list only after ranking to test whether answer-bearing evidence landed in
top-k lines. This intentionally reports evidence coverage, not end-to-end QA.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import pyarrow.parquet as pq


DATA_SHA256 = "24d5c3f09ce0ce15625cb9f8a98f44f0d864ca6c94d7b4ad04eb697ca3a5ff45"
DATASET_COMMIT = "7ea066982b140a19337e17e60d45d4076e042faf"
REPO_COMMIT = "538026089d1a8a8eff05121d0db89b388f360eba"


def normalize(text: object) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(text).casefold()))


def terms(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def load_rows(path: Path) -> list[dict]:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != DATA_SHA256:
        raise ValueError(f"unexpected parquet SHA-256 {digest}")
    return pq.read_table(path).to_pylist()


class BM25:
    def __init__(self, documents: list[str]) -> None:
        self.documents = documents
        self.tokens = [Counter(terms(document)) for document in documents]
        self.lengths = [sum(counter.values()) for counter in self.tokens]
        self.average_length = max(1.0, mean(self.lengths))
        self.postings: dict[str, list[int]] = defaultdict(list)
        for index, counter in enumerate(self.tokens):
            for token in counter:
                self.postings[token].append(index)

    def rank(self, query: str, limit: int = 10) -> list[int]:
        query_terms = set(terms(query))
        scores: dict[int, float] = defaultdict(float)
        n_docs = len(self.documents)
        for token in sorted(query_terms):
            posting = self.postings.get(token, [])
            if not posting:
                continue
            idf = math.log((n_docs - len(posting) + 0.5) / (len(posting) + 0.5) + 1.0)
            for index in posting:
                frequency = self.tokens[index][token]
                length_norm = self.lengths[index] / self.average_length
                scores[index] += idf * frequency * 2.5 / (
                    frequency + 1.5 * (0.25 + 0.75 * length_norm)
                )
        # Stable serial order breaks ties without using labels.
        return [
            index
            for index, _ in sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
        ]


def answer_bearing(line: str, answers: list[str]) -> bool:
    normalized_line = normalize(line)
    return any(answer and f" {answer} " in f" {normalized_line} " for answer in answers)


def score_item(question: str, answers: list[str], ranker: BM25) -> dict:
    indices = ranker.rank(question, limit=10)
    metrics = {}
    for k in (1, 5, 10):
        metrics[f"answer_line@{k}"] = int(
            any(answer_bearing(ranker.documents[index], answers) for index in indices[:k])
        )
    return metrics | {
        "question": question,
        "answers": answers,
        "ranked_line_indices": indices,
    }


def summarize(rows: list[dict]) -> dict:
    summary = {"dataset_sha256": DATA_SHA256, "dataset_commit": DATASET_COMMIT,
               "official_repo_commit": REPO_COMMIT, "items": len(rows)}
    for key in ("all", "single-hop", "multi-hop"):
        subset = rows if key == "all" else [row for row in rows if row["difficulty"] == key]
        if not subset:
            continue
        summary[key] = {
            "n": len(subset),
            **{
                f"answer_line@{k}": round(mean(row[f"answer_line@{k}"] for row in subset), 6)
                for k in (1, 5, 10)
            },
        }
    for source in sorted({row["source"] for row in rows}):
        subset = [row for row in rows if row["source"] == source]
        summary[source] = {
            "n": len(subset),
            **{
                f"answer_line@{k}": round(mean(row[f"answer_line@{k}"] for row in subset), 6)
                for k in (1, 5, 10)
            },
        }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    source_rows = load_rows(args.data)
    results: list[dict] = []
    started = time.perf_counter()
    for source_row in source_rows:
        source = source_row["metadata"]["source"]
        difficulty = "multi-hop" if "_mh_" in source else "single-hop"
        documents = [re.sub(r"^\d+\. ", "", line) for line in source_row["context"].splitlines()[1:]]
        ranker = BM25(documents)
        for question, raw_answers, qa_id in zip(
            source_row["questions"], source_row["answers"], source_row["metadata"]["qa_pair_ids"]
        ):
            answers = [normalize(answer) for answer in raw_answers]
            scored = score_item(question, answers, ranker)
            results.append({
                "source": source,
                "difficulty": difficulty,
                "qa_pair_id": qa_id,
                "context_lines": len(documents),
                **scored,
            })
        print(f"{source}: {len(source_row['questions'])}", flush=True)

    summary = summarize(results)
    summary["wall_time_seconds"] = round(time.perf_counter() - started, 3)
    summary["metric_note"] = (
        "Answer-bearing line coverage after BM25 ranking. The ranker did not read released answers. "
        "This is an evidence retrieval metric, not the official LLM QA score."
    )
    (args.output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.output / "per_question.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (args.output / "per_question.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            extrasaction="ignore",
            fieldnames=["source", "difficulty", "qa_pair_id", "context_lines",
                        "answer_line@1", "answer_line@5", "answer_line@10"],
        )
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    main()
