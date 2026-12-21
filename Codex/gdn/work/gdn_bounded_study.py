"""Frozen GDN-340M, bounded online pair selection with exact replay references.

Set PYTHONPATH to the pinned FLA/Transformers and upstream Unwrite directories.
Inputs are synthetic; no user or production data is used. This studies inference
state reconstruction, not parameter unlearning or permanent data erasure.
"""

import argparse
import itertools
import json
import random
import time
from pathlib import Path

import fla  # noqa: F401
import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer

from evaluate_linear_attention_step0 import leaves, rebuild

N = 8
SLOTS = (2, 4, 6, 7)
METHODS = ("independent", "random", "recency", "lexical", "local_interaction")
POLICIES = METHODS[1:]
TEMPLATES = {
    "dev": (
        ("Inventory log\n", "{name} keeps the {item} in {value}.\n", "{name} keeps the {item} in"),
        ("Workshop ledger\n", "{name} bought the {item} from {value}.\n", "{name} bought the {item} from"),
    ),
    "test": (
        ("Museum register\n", "{name} catalogued the {item} at {value}.\n", "{name} catalogued the {item} at"),
        ("Transport bulletin\n", "{name} delivered the {item} to {value}.\n", "{name} delivered the {item} to"),
        ("Field notes\n", "{name} discovered the {item} near {value}.\n", "{name} discovered the {item} near"),
    ),
}
VOCAB = {
    "dev": (
        ("Mira", "Theo", "Lena", "Otto", "Nina", "Rosa", "Seth", "Edna"),
        ("brush", "drum", "key", "map", "ring", "bowl", "coin", "lamp"),
        ("Paris", "London", "Berlin", "Madrid", "Rome", "Vienna", "Dublin", "Florence"),
    ),
    "test": (
        ("Alice", "David", "Emma", "James", "Julia", "Kevin", "Laura", "Sofia"),
        ("violin", "camera", "anchor", "mirror", "ladder", "guitar", "journal", "compass"),
        ("Seattle", "Tokyo", "Boston", "Dallas", "Miami", "Denver", "Toronto", "Sydney"),
    ),
}


def make_case(split, index):
    rng = random.Random((77001 if split == "dev" else 848091) + index)
    names_pool, items_pool, values_pool = VOCAB[split]
    stratum = ("distinct", "shared_entity", "interleaved")[index % 3]
    names = rng.sample(names_pool, N)
    if stratum == "shared_entity":
        names = [names[i // 4] for i in range(N)]
    elif stratum == "interleaved":
        names = [names[i % 2] for i in range(N)]
    items = rng.sample(items_pool, N)
    if stratum == "interleaved":
        # Re-use an item across entities, but never the (entity, item) combination.
        items = [items[i // 2] for i in range(N)]
    values = rng.sample(values_pool, N)
    prefix, record, probe = TEMPLATES[split][(index // 3) % len(TEMPLATES[split])]
    records = [record.format(name=n, item=x, value=v) for n, x, v in zip(names, items, values)]
    probes = [probe.format(name=n, item=x) for n, x in zip(names, items)]
    delete_sets = []
    for k in (3, 5):
        candidates = list(itertools.combinations(range(N), k))
        delete_sets.extend(rng.sample(candidates, 2))
    tail_n = (1, 6)[(index // 9 if split == "test" else index) % 2]
    tail = ["The report was filed. The office is closed.\n"] * tail_n
    return stratum, prefix, records, probes, values, delete_sets, tail


def rec_tensors(cache):
    return [t for t in leaves(cache) if t.ndim == 4]


def cat(caches):
    return rebuild(caches[0], lambda *ts: torch.cat(ts, dim=0), *caches[1:])


def row(state, j):
    return rebuild(state, lambda t: t[j:j + 1].clone())


def state_bytes(state):
    return sum(t.numel() * t.element_size() for t in leaves(state))


def recurrent_error(state, reference, factual):
    est, ref, base = map(rec_tensors, (state, reference, factual))
    numerator = sum((a - b).square().sum() for a, b in zip(est, ref))
    scale = sum((a - b).square().sum() for a, b in zip(base, ref))
    return float((numerator / scale.clamp_min(1e-18)).sqrt())


class Model:
    def __init__(self, path):
        self.tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model, info = AutoModelForCausalLM.from_pretrained(
            path, local_files_only=True, dtype=torch.float32, output_loading_info=True
        )
        assert not info["missing_keys"], info
        expected_unused = ({f"model.layers.{j}.attn.D" for j in range(24)}
                           if self.model.config.model_type == "gated_deltanet" else set())
        assert set(info["unexpected_keys"]) == expected_unused, info
        self.model.cuda().eval()
        # GDN pure baseline has no position-dependent attention. Every batched
        # shadow row skips the same tokens as exact replay, despite shared cache metadata.
        assert self.model.config.model_type in ("gated_deltanet", "gla") and self.model.config.attn is None

    def encode(self, text):
        return self.tok(text, add_special_tokens=False, return_tensors="pt").input_ids.cuda()

    def step(self, tokens, state=None):
        # Accept ownership of mutable cache. Callers clone only where needed.
        return self.model(tokens, past_key_values=state, use_cache=True, logits_to_keep=1)


def warm_step(engine, ids, cache):
    return engine.step(ids, cache).past_key_values


def choose(policy, index, before, after, tokens, rng):
    if policy == "random":
        return rng.randrange(index)
    if policy == "recency":
        return index - 1
    if policy == "lexical":
        current = tokens[index]
        return max(range(index), key=lambda i: (len(tokens[i] & current) / max(1, len(tokens[i] | current)), i))
    assert policy == "local_interaction"
    scores = None
    # Fixed deterministic subset of layers and coordinates. This uses already
    # available singleton branches, no additional forward or future omissions.
    for layer in (5, 11, 17, 23):
        a, b = before[layer], after[layer]
        local = (a[1:index + 1, :, ::8, ::8] - a[:1, :, ::8, ::8]) - (
            b[1:index + 1, :, ::8, ::8] - b[:1, :, ::8, ::8]
        )
        contribution = local.square().sum(dim=(1, 2, 3))
        scores = contribution if scores is None else scores + contribution
    return int(scores.argmax())


def build_online(engine, prefix, records, tail, policy, rng, wordsets):
    torch.cuda.synchronize()
    start = time.perf_counter()
    current = warm_step(engine, prefix, None)
    keys = [()]
    pairs = []
    token_rows = prefix.numel()
    started = 0
    peak_resident = state_bytes(current)
    policy_seconds = 0.0
    # Row order invariant: factual, then singletons in input order, then pairs.
    for j, tokens in enumerate(records):
        keep_pair = policy != "independent" and j in SLOTS
        before = current
        # Keep the previous state intact for prospective shadow rows.
        after = warm_step(engine, tokens.repeat(len(keys), 1), rebuild(before, lambda t: t.clone()))
        token_rows += tokens.numel() * len(keys)
        key = None
        if keep_pair:
            t0 = time.perf_counter()
            i = choose(policy, j, rec_tensors(before), rec_tensors(after), wordsets, rng)
            policy_seconds += time.perf_counter() - t0
            key = (i, j)
        old_pair_rows = len(keys) - (j + 1)
        def append(a, b):
            additions = [a[:j + 1], b[:1]]
            if old_pair_rows:
                additions.append(a[j + 1:])
            if key is not None:
                additions.append(b[key[0] + 1:key[0] + 2])
            return torch.cat(additions)
        current = rebuild(after, append, before)
        keys.insert(j + 1, (j,))
        if key is not None:
            keys.append(key)
            pairs.append(key)
        started = max(started, len(keys))
        peak_resident = max(peak_resident, state_bytes(current))
    current = warm_step(engine, tail.repeat(len(keys), 1), current)
    token_rows += tail.numel() * len(keys)
    torch.cuda.synchronize()
    return current, keys, {
        "pairs": pairs, "peak_persistent_cache_bytes": peak_resident,
        "max_rows": started, "write_token_rows": token_rows,
        "write_seconds": time.perf_counter() - start,
        "selection_seconds": policy_seconds,
    }


def estimate(packed, keys, omitted, policy):
    # Base + all singleton differences + only tracked pair interactions.
    coefficients = [0] * len(keys)
    coefficients[0] = 1 - len(omitted)
    for idx in omitted:
        coefficients[keys.index((idx,))] = 1
    if policy != "independent":
        for idx, key in enumerate(keys):
            if len(key) == 2 and set(key) <= set(omitted):
                coefficients[idx] = 1
                coefficients[0] += 1
                for member in key:
                    coefficients[keys.index((member,))] -= 1
    def combine(t):
        out = torch.zeros_like(t[:1])
        for j, w in enumerate(coefficients):
            if w:
                out.add_(t[j:j + 1], alpha=w)
        return out
    return rebuild(packed, combine)


def test_rows_against_replay(packed, keys, replay):
    errors = []
    for j, key in enumerate(keys):
        shadow = row(packed, j)
        matches = rec_tensors(replay(key))
        errors.append(max(float((a - b).abs().max()) for a, b in zip(rec_tensors(shadow), matches)))
    max_error = max(errors)
    assert max_error < 5e-4, ("streamed shadow diverges from exact replay", max_error)
    return max_error


def build_checkpoints(engine, prefix, records, tail):
    """Exact replay baseline. It may retain the original token stream."""
    torch.cuda.synchronize()
    start = time.perf_counter()
    current = warm_step(engine, prefix, None)
    before = []
    for ids in records:
        before.append(current)
        current = warm_step(engine, ids, rebuild(current, lambda t: t.clone()))
    factual = warm_step(engine, tail, current)
    torch.cuda.synchronize()
    return before, factual, {
        "peak_persistent_cache_bytes": state_bytes(factual) + sum(state_bytes(s) for s in before),
        "raw_token_bytes": (prefix.numel() + sum(r.numel() for r in records) + tail.numel()) * 8,
        "write_token_rows": prefix.numel() + sum(r.numel() for r in records) + tail.numel(),
        "write_seconds": time.perf_counter() - start,
    }


def checkpoint_replay(engine, before, records, tail, omitted):
    first = min(omitted)
    state = rebuild(before[first], lambda t: t.clone())
    work = tail.numel()
    for i in range(first, len(records)):
        if i not in omitted:
            work += records[i].numel()
            state = warm_step(engine, records[i], state)
    return warm_step(engine, tail, state), work


def fast_checkpoint_replay(engine, before, records, tail, omitted):
    first = min(omitted)
    survivor = torch.cat([*(r for i, r in enumerate(records) if i >= first and i not in omitted), tail], dim=1)
    return warm_step(engine, survivor, rebuild(before[first], lambda t: t.clone()))


def score(engine, caches, probe_tokens, candidate_ids, correct_id):
    probs = engine.step(probe_tokens.repeat(len(caches), 1), cat(caches)).logits[:, -1].double()
    logprobs = F.log_softmax(probs, dim=-1)
    ref = logprobs[0]
    kl = (ref.exp() * (ref - logprobs)).sum(dim=-1).clamp_min(0)
    value_logp = logprobs[:, correct_id]
    forced_choice_match = probs[:, candidate_ids].argmax(dim=-1) == candidate_ids.index(correct_id)
    return [[float(a), float(b), bool(c)] for a, b, c in zip(kl, value_logp, forced_choice_match)]


def oracle_all_pair(base, omitted, replay):
    singles = [replay((i,)) for i in omitted]
    pairs = [replay(pair) for pair in itertools.combinations(omitted, 2)]
    n, p = len(singles), len(pairs)
    def combine(b, *states):
        out = b * (1 - n + p)
        for i, t in enumerate(states):
            out.add_(t, alpha=(2 - n if i < n else 1))
        return out
    return rebuild(base, combine, *singles, *pairs)


def evaluate(engine, split, idx, *, verify, all_pairs):
    stratum, prologue, lines, queries, answers, sets, tail_chunks = make_case(split, idx)
    prefix, records, query_tokens, tail = (
        engine.encode(prologue), [engine.encode(s) for s in lines],
        [engine.encode(s) for s in queries], engine.encode("".join(tail_chunks)),
    )
    answer_ids = [engine.encode(" " + s).tolist()[0] for s in answers]
    # Llama tokenizer represents these continuations as a shared whitespace
    # token followed by one candidate token. Condition every probe on the space.
    assert all(len(q) == 2 for q in answer_ids) and len({q[0] for q in answer_ids}) == 1, answer_ids
    ws = answer_ids[0][0]
    query_tokens = [torch.cat((x, x.new_tensor([[ws]])), 1) for x in query_tokens]
    answer_ids = [q[1] for q in answer_ids]
    assert len(set(answer_ids)) == N
    wordsets = [set(s.lower().replace(".", "").split()) for s in lines]
    packed = {}
    costs = {}
    # Shuffle execution order so thermal or warm-cache order is not policy-specific.
    order = [*METHODS, "checkpoint"]
    random.Random(95092 + idx).shuffle(order)
    for policy in order:
        if policy == "checkpoint":
            checkpoints, checkpoint_base, costs[policy] = build_checkpoints(engine, prefix, records, tail)
            continue
        state, keys, overhead = build_online(engine, prefix, records, tail, policy, random.Random(44120 + idx), wordsets)
        packed[policy] = (state, keys)
        costs[policy] = overhead
    base = row(packed["independent"][0], 0)
    histories = {}

    def exact(omitted):
        if omitted not in histories:
            histories[omitted] = (
                checkpoint_replay(engine, checkpoints, records, tail, omitted)[0]
                if omitted else checkpoint_base
            )
        return histories[omitted]

    check = None
    replay_check = None
    if verify:
        check = max(test_rows_against_replay(state, keys, exact) for state, keys in packed.values())
        # A segmentation-matched check for the reference implementation, and a
        # separate diagnostic for differing Triton execution paths.
        omitted = sets[0]
        surviving = [prefix, *(x for i, x in enumerate(records) if i not in omitted), tail]
        fresh = None
        for ids in surviving:
            fresh = warm_step(engine, ids, fresh)
        flat = warm_step(engine, torch.cat(surviving, dim=1), None)
        ref = exact(omitted)
        replay_check = {
            "checkpoint_vs_fresh_segmented": recurrent_error(ref, fresh, base),
            "flat_vs_fresh_segmented": recurrent_error(flat, fresh, base),
        }
        assert replay_check["checkpoint_vs_fresh_segmented"] < 1e-5, replay_check
    rows = []
    for k, omitted in enumerate(sets):
        torch.cuda.synchronize()
        t0 = time.perf_counter()
        reference, replay_work = checkpoint_replay(engine, checkpoints, records, tail, omitted)
        torch.cuda.synchronize()
        replay_ms = 1000 * (time.perf_counter() - t0)
        t0 = time.perf_counter()
        fast_reference = fast_checkpoint_replay(engine, checkpoints, records, tail, omitted)
        torch.cuda.synchronize()
        fast_replay_ms = 1000 * (time.perf_counter() - t0)
        fast_diff = recurrent_error(fast_reference, reference, base)
        histories[omitted] = reference
        methods = list(METHODS)
        approximations = []
        deletion_ms = {}
        for method in methods:
            ts = time.perf_counter()
            approx = estimate(*packed[method], omitted, method)
            torch.cuda.synchronize()
            deletion_ms[method] = (time.perf_counter() - ts) * 1000
            approximations.append(approx)
        if all_pairs:
            methods.append("all_pairs")
            approximations.append(oracle_all_pair(base, omitted, exact))
        residuals = {m: recurrent_error(s, reference, base) for m, s in zip(methods, approximations)}
        # Two probes per request (one kept, one withdrawn), rotated with the
        # request index. Record the distribution plus semantic forced-choice.
        retained = [i for i in range(N) if i not in omitted]
        probe_indices = (retained[k % len(retained)], omitted[k % len(omitted)])
        probes = {}
        for label, j in zip(("retained", "withdrawn"), probe_indices):
            vals = score(engine, [reference, base, *approximations], query_tokens[j], answer_ids, answer_ids[j])
            probes[label] = {
                m: {"kl_from_replay": kl, "original_answer_logp": logp, "choice_correct": correct}
                for m, (kl, logp, correct) in zip(("replay", "unedited", *methods), vals)
            }
        rows.append({
            "omitted": omitted, "residuals": residuals, "probes": probes,
            "delete_ms": deletion_ms, "checkpoint_replay_ms": replay_ms,
            "fast_checkpoint_ms": fast_replay_ms, "fast_checkpoint_residual": fast_diff,
            "fast_checkpoint_eligible": fast_diff < 5e-3,
            "checkpoint_token_rows": replay_work,
            "active_pairs": {
                method: sum(set(pair) <= set(omitted) for pair in costs[method]["pairs"])
                for method in POLICIES
            },
        })
    return {
        "index": idx, "split": split, "stratum": stratum, "tail_tokens": tail.numel(),
        "records": lines, "shadow_equivalence_max_abs": check, "replay_check": replay_check,
        "costs": costs, "rows": rows,
    }


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--split", choices=sorted(TEMPLATES), required=True)
    parser.add_argument("--episodes", type=int, required=True)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--all-pairs", action="store_true")
    args = parser.parse_args()
    torch.backends.cuda.matmul.allow_tf32 = False
    engine = Model(args.model)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents tuning runs from overwriting held-out outcomes.
    with args.output.open("x", encoding="utf-8") as out:
        for i in range(args.start, args.start + args.episodes):
            result = evaluate(engine, args.split, i, verify=(i == 0), all_pairs=args.all_pairs)
            out.write(json.dumps(result, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{args.split} {i + 1}/{args.start + args.episodes}: {result['stratum']}, "
                  f"shadow_check={result['shadow_equivalence_max_abs']}", flush=True)


if __name__ == "__main__":
    main()
