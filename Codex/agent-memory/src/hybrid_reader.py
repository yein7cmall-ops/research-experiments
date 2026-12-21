"""Answer with time-ordered, versioned projections of a hybrid retrieval view."""
from collections import defaultdict
import argparse
import hashlib
import json
from pathlib import Path
import random
import sys

from event_protocol import EventLogger, load_events
from freeze_dense import ROOT, digest
from hybrid_index import HybridIndex
from measure_hybrid import Rebuild, check, frozen, shortened
from model_client import Qwen
from retrieval import DATA_SHA, load_data, passages
from semantic_memory import Store
sys.path.insert(0, str(ROOT/"official"))
from generate_full import make_prompt


def fingerprint(prompt):
    return hashlib.sha256(json.dumps(prompt, ensure_ascii=False).encode()).hexdigest()


def reader_prompt(q, view, change=None):
    sessions = q["haystack_sessions"].copy()
    if change:
        i = change["i"]
        sessions[i] = [] if change["mode"] == "withdraw" else shortened(sessions[i])
    if any(not sessions[i] for i, _ in view):
        raise ValueError("Reading a deleted session")
    return make_prompt({**q, "haystack_sessions": sessions},
                       {"indices": [i for i, _ in view], "pair_indices": [p for _, p in view]})


def select(path):
    # Select from retrieval outcomes alone. Paired edits on the same question
    # force a hard negative, a direct hit and an indirect hit per block.
    pool = defaultdict(lambda: defaultdict(list))
    for r in map(json.loads, path.read_text(encoding="utf8").splitlines()):
        arm = r["fusion"]
        if arm["prompt_changed"]:
            role = "direct" if arm["read"] else "indirect"
        elif not arm["read"] and not arm["changed"]:
            role = "stable"
        else:
            continue
        pool[r["mode"], r["qid"]][role].append(r["i"])
    rng = random.Random(64187)
    selected, used = [], set()
    for mode in ("redact_last_exchange", "withdraw"):
        ids = sorted(qid for (m, qid), g in pool.items() if m == mode and len(g) == 3 and qid not in used)
        for qid in rng.sample(ids, 4):
            used.add(qid)
            for role in ("direct", "indirect", "stable"):
                selected.append(dict(mode=mode, qid=qid, role=role, i=rng.choice(pool[mode, qid][role])))
    rng.shuffle(selected)
    return selected


def cases(qmap, scores, selected):
    for item in selected:
        qid, i = item["qid"], item["i"]
        q = qmap[qid]
        groups = [passages(s) for s in q["haystack_sessions"]]
        sims = scores[qid]["cosines"]
        edits = {i: 0 if item["mode"] == "withdraw" else len(groups[i])-1}
        idx = HybridIndex(q["question"], groups, sims)
        initial = idx.fused({})[0]
        changed = idx.fused(edits)[0]
        full = Rebuild(q["question"], groups, sims)(edits)["fusion"]
        check(full == changed, item)
        before, after = reader_prompt(q, initial), reader_prompt(q, changed, item)
        check((before == after) == (item["role"] == "stable"), item)
        check((i in dict(initial)) == (item["role"] == "direct"), item)
        yield item, before, after, initial, full


def project(log, before, initial, baseline, after, view):
    store = Store(log)
    for key, text in (("Q/view", json.dumps([initial, fingerprint(before)])), ("B/independent", baseline)):
        store.write(key, text)
    old = store.read_inputs(["Q/view"])
    check(store.publish_answer("A/answer", baseline, old), "Original answer")
    store.write("A/draft", "Draft: {0}", ["A/answer"])
    store.correct("Q/view", json.dumps([view, fingerprint(after)]), "selective")
    invalidated = not store.retrieve("A")
    if invalidated:
        check(not store.publish_answer("A/answer", baseline, old), "Accepted stale answer")
    return store, invalidated


def finish(store, invalidated, answer):
    if invalidated:
        check(store.publish_answer("A/answer", answer, store.read_inputs(["Q/view"])), "Fresh answer")
        store.write("A/draft", "Draft: {0}", ["A/answer"])
    check(store.retrieve("A") == {"A/answer": answer, "A/draft": "Draft: "+answer}, "Draft mismatch")
    check(store.export()["A/answer"]["version"] == (2 if invalidated else 1), "Unexpected version")


def run(args):
    qmap = {q["question_id"]: q for q in load_data(args.data)}
    scores = frozen(args.cache)
    selected = select(args.cases)
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    log.emit("benchmark", "benchmark.started", dict(seed=64187, dataset_sha256=DATA_SHA, selected=selected,
             cases_sha256=digest(args.cases), cache_sha256=digest(args.cache)))
    model = Qwen(args.model, log)
    initial_answers, rng = {}, random.Random(3551)
    for pos, (item, before, after, initial, view) in enumerate(cases(qmap, scores, selected)):
        qid = item["qid"]
        log.context = {**item, "pos": pos}
        model.torch.cuda.empty_cache()
        if qid not in initial_answers:
            log.context["arm"] = "initial"
            initial_answers[qid] = model.complete(before)
            log.emit("agent", "reader.initial", dict(answer=initial_answers[qid], prompt=fingerprint(before)))
        baseline = initial_answers[qid]
        log.context["arm"] = "controller"
        store, stale = project(log, before, initial, baseline, after, view)
        order = ["cold", "warm", "indexed"]
        rng.shuffle(order)
        for arm in order:
            log.context["arm"] = arm
            hit = (arm == "warm" and fingerprint(before) == fingerprint(after)) or (arm == "indexed" and not stale)
            answer = baseline if hit else model.complete(after)
            if arm == "indexed":
                finish(store, stale, answer)
                check(store.retrieve("B") == {"B/independent": baseline}, "Independent answer modified")
            log.emit("agent", "reader.output", dict(answer=answer, hit=hit, prompt=fingerprint(after), view=view))
        print(pos+1, qid, item["role"], flush=True)
    log.context = {}
    log.emit("benchmark", "benchmark.completed", {"edits": len(selected)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("data", "cache", "cases", "model", "output"):
        parser.add_argument("--"+key, type=Path, required=True)
    run(parser.parse_args())
