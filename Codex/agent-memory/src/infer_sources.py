"""Score only the five excerpts actually shown to the frozen Qwen reader."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from event_protocol import EventLogger, load_events
from retrieval import load_data, DATA_SHA, passages, words

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"official"))
from generate_full import make_prompt


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs(data):
    source = load_events(ROOT/"official/full_qwen/events.jsonl")
    if source[-1]["event_type"] != "benchmark.completed":
        raise ValueError("Unfinished reader")
    hits, answers = {}, {}
    for e in source:
        p = e["payload"]
        if p["dataset_sha256"] != DATA_SHA:
            raise ValueError("Mismatched dataset")
        if e["event_type"] == "memory.retrieval":
            hits[p["question_id"]] = p
        if e["event_type"] == "agent.run.completed":
            answers[p["question_id"]] = p["hypothesis"]
    if len(hits) != 500 or hits.keys() != answers.keys():
        raise ValueError("Incomplete reader trace")
    for q in data:
        qid = q["question_id"]
        h = hits[qid]
        prompt = make_prompt(q, h)[1]["content"]
        if len(set(h["indices"])) != 5:
            raise ValueError("Incomplete read set")
        for rank, (idx, turn) in enumerate(zip(h["indices"], h["pair_indices"], strict=True), 1):
            session = q["haystack_sessions"][idx]
            history = "\n".join(t["content"] for t in session if t["role"] == "user")[:950]
            snippet = passages(session)[turn][:550]
            if history not in prompt or snippet not in prompt:
                raise ValueError("Excerpts not supplied to the reader")
            yield dict(qid=qid, rank=rank, idx=idx, history=history, snippet=snippet,
                       question=q["question"], answer=answers[qid])


def overlap(query, doc):
    vocab = set(words(query))
    return len(vocab & set(words(doc))) / max(1, len(vocab))


def features(row, logits):
    result = {k: row[k] for k in ("qid", "rank", "idx")}
    txt = row["history"]+"\n"+row["snippet"]
    result["excerpt_sha256"] = hashlib.sha256(txt.encode()).hexdigest()
    result["scores"] = [round(float(x), 6) for x in logits]
    result["lexical"] = [overlap(row[k], txt) for k in ("question", "answer")]
    return result


def run(args):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    data = load_data(args.data)
    # Avoid filtering even abstentions before prediction. No source IDs or labels
    # are tokenized. Input order affects only the fixed positions in the log.
    rows = list(inputs(data))
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    log.emit("benchmark", "benchmark.started", dict(dataset_sha256=DATA_SHA,
             reader_sha256=digest(ROOT/"official/full_qwen/events.jsonl"),
             model_sha256=digest(args.model/"model.safetensors"),
             tokenizer_sha256=digest(args.model/"tokenizer.json"), batch=args.batch,
             max_tokens=384, fields=["question_history", "question_exchange",
                                      "answer_history", "answer_exchange"]))
    tok = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model, local_files_only=True).eval().cuda().half()
    for start in range(0, len(rows), args.batch):
        batch = rows[start:start+args.batch]
        pairs = [(row[x], row[y]) for row in batch for x in ("question", "answer")
                 for y in ("history", "snippet")]
        with log.operation("model", "model.rerank", items=len(pairs)) as op:
            enc = tok(pairs, padding=True, truncation=True, max_length=384, return_tensors="pt")
            op["input_tokens"] = int(enc.attention_mask.sum())
            with torch.inference_mode():
                vals = model(**enc.to("cuda")).logits.float().reshape(len(batch), 4).tolist()
        for row, scores in zip(batch, vals, strict=True):
            log.emit("memory", "evidence.scored", features(row, scores))
        if start % (args.batch*20) == 0:
            print(start+len(batch), "/", len(rows), flush=True)
    log.emit("benchmark", "benchmark.completed", {"items": len(rows)})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("data", "model", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    p.add_argument("--batch", type=int, default=16)
    run(p.parse_args())
