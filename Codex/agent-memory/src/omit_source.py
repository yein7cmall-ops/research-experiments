"""Within-batch controlled deletion of each read excerpt for natural-language QA."""
import argparse
import hashlib
import json
from pathlib import Path
import random

from event_protocol import EventLogger, load_events
from infer_sources import ROOT, make_prompt, digest
from model_client import Qwen
from retrieval import DATA_SHA, load_data


def trials(data):
    hits = {e["payload"]["question_id"]: e["payload"] for e in
            load_events(ROOT/"official/full_qwen/events.jsonl") if e["event_type"] == "memory.retrieval"}
    rng = random.Random(41697)
    for q in data:
        qid = q["question_id"]
        if q["question_type"] != "knowledge-update" or qid.endswith("_abs"):
            continue
        h = hits[qid]
        # -1 is a duplicate, 0 is unchanged. Do not promote any unseen session.
        order = list(range(-1, 6))
        rng.shuffle(order)
        batch, records = [], []
        for omit in order:
            reduced = {k: [v for i, v in enumerate(h[k], 1) if i != omit]
                       for k in ("indices", "pair_indices")}
            prompt = make_prompt(q, reduced)
            batch.append(prompt)
            records.append(dict(omit=omit, indices=reduced["indices"],
                           prompt_sha256=hashlib.sha256(json.dumps(prompt).encode()).hexdigest()))
        yield qid, batch, records


def run(args):
    data = load_data(args.data)
    previous = 0
    resume_info = {}
    if args.resume:
        prior = load_events(args.resume)
        previous = sum(e["event_type"] == "model.call.completed" for e in prior)
        if (prior[-1]["event_type"] != "model.call.started" or
                sum(e["event_type"] == "omission.answered" for e in prior) != previous*7 or
                prior[0]["payload"]["reader_sha256"] != digest(ROOT/"official/full_qwen/events.jsonl")):
            raise ValueError("Expected a complete prefix with one interrupted batch")
        resume_info = dict(previous=previous, prior_sha256=digest(args.resume), prior_run=prior[0]["run_id"])
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    log.emit("benchmark", "benchmark.started", {"dataset_sha256": DATA_SHA, "seed": 41697,
             "reader_sha256": digest(ROOT/"official/full_qwen/events.jsonl"), "backfill": False, **resume_info})
    model = Qwen(args.model, log)
    n = previous
    for pos, (qid, batch, records) in enumerate(trials(data)):
        if pos < previous:
            continue
        if previous and pos == previous and qid != prior[-1]["payload"]["qid"]:
            raise ValueError("Unexpected continuation")
        model.torch.cuda.empty_cache()
        log.context = {"qid": qid}
        outputs = model.batch(batch, limit=48)
        for rec, answer in zip(records, outputs, strict=True):
            log.emit("agent", "omission.answered", {**rec, "answer": answer.strip()})
        n += 1
        print(n, qid, flush=True)
    if n != 72:
        raise ValueError("Incomplete update set")
    log.context = {}
    log.emit("benchmark", "benchmark.completed", {"questions": n-previous, "outputs": (n-previous)*7})


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--resume", type=Path)
    for name in ("data", "model", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    run(p.parse_args())
