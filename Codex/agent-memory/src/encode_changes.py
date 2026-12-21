"""Measure actual BGE operations on old and corrected exchange text."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import random

from event_protocol import EventLogger
from freeze_dense import digest, inputs_hash
from measure_hybrid import check
from retrieval import DATA_SHA, Encoder, load_data, passages

SEED = 841107
ARMS = ("full", "session", "passage")


def chunks(session):
    groups = []
    for t in session:
        if not groups or t["role"] == "user":
            groups.append([])
        groups[-1].append(t)
    return groups


def annotated(groups):
    return [j for j, g in enumerate(groups) if any(t.get("has_answer") for t in g)]


def interventions(data):
    rng = random.Random(SEED)
    for q in data:
        if q["question_id"].endswith("_abs"):
            continue
        sessions = [chunks(s) for s in q["haystack_sessions"]]
        if q["question_type"] == "knowledge-update":
            a, i = sorted(q["haystack_session_ids"].index(k) for k in q["answer_session_ids"])
            old, latest = annotated(sessions[a]), annotated(sessions[i])
            check(len(latest)==1 and len(sessions[i]) > 1, q["question_id"])
            j = latest[0]
            options = [("restore", [])]
            if len(old)==1:
                options.append(("correct", [sessions[a][old[0]]]))
        else:
            # This disjoint control is selected without evidence IDs or turn labels.
            i, j = rng.choice([(i, j) for i, s in enumerate(sessions) if len(s)>1
                               for j, g in enumerate(s) if g[0]["role"]=="user"])
            options = [("random_restore", [])]
        for group, inserted in options:
            turns = sessions[i][:j]+inserted+sessions[i][j+1:]
            before = list(q["haystack_sessions"])
            before[i] = [t for g in turns for t in g]
            prior = [passages(s) for s in before]
            final = [passages(s) for s in q["haystack_sessions"]]
            check(len(prior[i]) == len(turns) and prior[i] != final[i], "Not a single passage correction")
            yield dict(qid=q["question_id"], group=group, i=i, j=j), q, before, prior, final


def operations(meta, prior, final, arm):
    # Return positions to (re)encode. All arms reuse the same unchanged query vector.
    if arm == "initial":
        return [(i,j) for i,g in enumerate(prior) for j in range(len(g))]
    if arm == "full":
        return [(i,j) for i,g in enumerate(final) for j in range(len(g))]
    if arm == "session":
        return [(meta["i"], j) for j in range(len(final[meta["i"]]))]
    if arm != "passage":
        raise ValueError(arm)
    # Positional provenance is kept separately even when a text vector is shared.
    known = {p for group in prior for p in group}
    slots = []
    for j, text in enumerate(final[meta["i"]]):
        if text not in known:
            slots.append((meta["i"], j))
            known.add(text)
    return slots


def compose_scores(meta, prior, final, before, arm, values):
    if arm == "full":
        return values
    old, reusable, offset = {}, {}, 0
    for i, group in enumerate(prior):
        for j, text in enumerate(group):
            old[i,j] = before[offset]
            reusable.setdefault(text, before[offset])
            offset += 1
    given = dict(zip(operations(meta, prior, final, arm), values, strict=True))
    for (i,j), score in given.items():
        reusable[final[i][j]] = score
    result = []
    for i, group in enumerate(final):
        if i != meta["i"]:
            result.extend(old[i,j] for j in range(len(group)))
        elif arm == "session":
            result.extend(given[i,j] for j in range(len(group)))
        else:
            result.extend(reusable[text] for text in group)
    return result


def documents(batch, arm):
    text, spans = [], []
    for meta, q, _, prior, final in batch:
        start = len(text)
        if arm == "initial":
            text.append("Represent this sentence for searching relevant passages: "+q["question"])
        groups = prior if arm == "initial" else final
        text.extend(groups[i][j] for i,j in operations(meta, prior, final, arm))
        spans.append((start, len(text)))
    return text, spans


def text_hash(texts):
    return hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode()).hexdigest()


def run(args):
    data = load_data(args.data)
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    enc = Encoder(args.encoder)
    log.emit("benchmark", "benchmark.started", dict(dataset_sha256=DATA_SHA, device=enc.device,
             model_sha256=digest(args.encoder/"model.safetensors"), seed=SEED, group_size=8, arms=ARMS,
             tokenizer_sha256=digest(args.encoder/"tokenizer.json")))
    stats = Counter()
    def count(module, args, kwargs):
        mask = kwargs["attention_mask"]
        stats.update(batches=1, rows=len(mask), tokens=int(mask.sum()), padded=int(mask.numel()))
    hook = enc.model.register_forward_pre_hook(count, with_kwargs=True)
    enc.encode(["warmup"])
    rng = random.Random(SEED+1)
    import itertools
    stream = iter(interventions(data))
    n = 0
    while batch := list(itertools.islice(stream, 8)):
        log.context = dict(offset=n)
        order = list(ARMS)
        rng.shuffle(order)
        queries, rows = [], []
        for arm in ["initial"]+order:
            texts, spans = documents(batch, arm)
            stats.clear()
            with log.operation("model", "model.embedding", arm=arm, text_sha256=text_hash(texts)) as op:
                z = enc.encode(texts) if texts else None
                op.update({k: stats[k] for k in ("rows", "tokens", "batches", "padded")})
                check(op["rows"]==len(texts), "Forward count")
            for k, ((meta, q, _, prior, final), (s, e)) in enumerate(zip(batch, spans)):
                if arm=="initial":
                    queries.append(z[s])
                    s += 1
                    rows.append({**meta, "before": inputs_hash(q["question"], prior),
                                 "after": inputs_hash(q["question"], final)})
                rows[k][arm] = (z[s:e] @ queries[k]).tolist() if e>s else []
        for row in rows:
            log.emit("memory", "correction.encoded", row)
        n += len(rows)
        if n%40==0:
            print(n, flush=True)
    hook.remove()
    check(n==538, "Coverage")
    log.context = {}
    log.emit("benchmark", "benchmark.completed", {"n": n})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for k in ("data", "encoder", "output"):
        parser.add_argument("--"+k, type=Path, required=True)
    run(parser.parse_args())
