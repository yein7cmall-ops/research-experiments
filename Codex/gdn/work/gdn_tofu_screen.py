"""External check on fixed Unwrite TOFU test episodes, not a table replication.

We adapt the public context manifest to simultaneous omissions after a 512-token
suffix. This does not reproduce the paper's interleaved-write/delete schedule.
"""
import argparse
import hashlib
import json
import random
from pathlib import Path

import torch
import torch.nn.functional as F

from gdn_bounded_study import (
    Model, build_online, build_checkpoints, checkpoint_replay, estimate,
    oracle_all_pair, recurrent_error, row, cat,
)

RECORD = "Question: {question}\nAnswer: {answer}\n\n"
STEM = "Question: {question}\nAnswer:"
TARGETS = (0, 2, 4, 6)
METHODS = ("independent", "recency", "local_interaction")


def read_records(path, digest):
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest, path
    return [json.loads(x) for x in raw.decode("utf-8").splitlines() if x.strip()]


def question_nll(engine, caches, example):
    question = engine.encode(STEM.format(question=example["question"]))
    answer = engine.encode(" " + example["answer"])
    ids = torch.cat((question, answer[:, :-1]), dim=-1).repeat(len(caches), 1)
    count = answer.shape[1]
    assert count and question.numel()
    logits = engine.model(ids, past_key_values=cat(caches), use_cache=True, logits_to_keep=count).logits
    loss = F.cross_entropy(
        logits.transpose(1, 2).float(), answer.repeat(len(caches), 1), reduction="none"
    ).mean(dim=-1)
    return loss.tolist()


def evaluate(engine, case, forget, retain):
    targets = [forget[i] for i in case["targets"][:4]]
    fillers = [retain[i] for i in case["between"][:4]]
    all_records = [v for pair in zip(targets, fillers) for v in pair]
    records = [engine.encode(RECORD.format(question=r["question"], answer=r["answer"])) for r in all_records]
    prefix = engine.encode("".join(RECORD.format(**retain[i]) for i in case["retained_before"]))
    tail = engine.encode("".join(RECORD.format(**retain[i]) for i in case["after"][:20]))[:, :512]
    assert tail.numel() == 512
    shadows = {}
    for method in METHODS:
        state, keys, _ = build_online(engine, prefix, records, tail, method, random.Random(0), [set() for _ in records])
        shadows[method] = state, keys
    base = row(shadows["independent"][0], 0)
    checkpoints, factual, _ = build_checkpoints(engine, prefix, records, tail)
    memo = {(): factual}

    def exact(omitted):
        if omitted not in memo:
            memo[omitted] = checkpoint_replay(engine, checkpoints, records, tail, omitted)[0]
        return memo[omitted]

    rows = []
    for omitted in (TARGETS[:3], TARGETS):
        reference = exact(omitted)
        alternatives = [estimate(*shadows[m], omitted, m) for m in METHODS]
        alternatives.append(oracle_all_pair(base, omitted, exact))
        caches = [reference, base, *alternatives]
        names = ("reference", "unedited", *METHODS, "all_pairs")
        retain_nll = question_nll(engine, caches, retain[case["retained_before"][0]])
        forget_nll = question_nll(engine, caches, targets[0])
        rows.append({
            "omitted": omitted,
            "state_residuals": {name: recurrent_error(state, reference, base) for name, state in zip(names[2:], alternatives)},
            "retained_nll": dict(zip(names, retain_nll)), "withdrawn_nll": dict(zip(names, forget_nll)),
        })
    return {"case": case["episode"], "rows": rows}


@torch.inference_mode()
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", type=Path, required=True)
    ap.add_argument("--tofu", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    forget, retain = [
        read_records(args.tofu / manifest[f"{name}_file"], manifest[f"{name}_sha256"])
        for name in ("forget", "retain")
    ]
    selected = [e for e in manifest["episodes"] if e["split"] == "test"][:6]
    assert len(selected) == 6
    torch.backends.cuda.matmul.allow_tf32 = False
    engine = Model(args.model)
    with args.output.open("x", encoding="utf-8") as out:
        for i, case in enumerate(selected):
            entry = evaluate(engine, case, forget, retain)
            out.write(json.dumps(entry) + "\n")
            out.flush()
            print(f"TOFU {i + 1}/6", flush=True)


if __name__ == "__main__":
    main()
