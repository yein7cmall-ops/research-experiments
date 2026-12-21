"""Freeze query/passage cosines with the original BGE batch composition."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from event_protocol import EventLogger, load_events
from retrieval import DATA_SHA, Encoder, load_data, passages, rank


ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs_hash(q, passages_by_session):
    return hashlib.sha256(json.dumps([q, passages_by_session], ensure_ascii=False).encode()).hexdigest()


def run(args):
    data = [q for q in load_data(args.data) if not q["question_id"].endswith("_abs")]
    original = load_events(ROOT/"longmemeval_s/events.jsonl")
    hits = {(p["question_id"], p["strategy"]): p for e in original
            if e["event_type"] == "memory.retrieval" and (p := e["payload"])}
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    encoder = Encoder(args.encoder)
    log.emit("benchmark", "benchmark.started", dict(dataset_sha256=DATA_SHA,
             original=original[0]["run_id"], device=encoder.device,
             model_sha256=digest(args.encoder/"model.safetensors"),
             tokenizer_sha256=digest(args.encoder/"tokenizer.json"), batch=16))
    totals = Counter()
    for start in range(0, len(data), 16):
        batch = data[start:start+16]
        groups = [[passages(s) for s in q["haystack_sessions"]] for q in batch]
        texts = []
        for q, group in zip(batch, groups):
            texts.append("Represent this sentence for searching relevant passages: "+q["question"])
            texts.extend(p for session in group for p in session)
        with log.operation("model", "model.embedding", model="bge-small-en-v1.5", items=len(texts)):
            vectors = encoder.encode(texts)
        offset = 0
        for q, group in zip(batch, groups):
            qid = q["question_id"]
            n = 1+sum(map(len, group))
            v = vectors[offset:offset+n]
            offset += n
            ranking, pair = rank(q["question"], group, v)
            similarity = (v[1:] @ v[0]).tolist()
            flags = {}
            for method in ("bge", "fusion"):
                indices = ranking[method][:5]
                old = hits[qid, method]
                flags[method] = indices == old["indices"][:5] and [pair[i] for i in indices] == old["pair_indices"][:5]
                totals[method] += flags[method]
            totals["questions"] += 1
            totals["pairs"] += n-1
            log.emit("memory", "similarity.frozen", dict(qid=qid, inputs_sha256=inputs_hash(q["question"], group),
                     cosines=similarity, original_exact=flags))
        print(start+len(batch), dict(totals), flush=True)
    log.emit("benchmark", "benchmark.completed", dict(totals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("data", "encoder", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    run(parser.parse_args())
