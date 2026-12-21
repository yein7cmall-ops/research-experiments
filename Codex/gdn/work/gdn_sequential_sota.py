"""Protocol-matched Unwrite Table 24a; immutable calibration/test JSONL artifacts."""
import argparse
import hashlib
import json
import time
from pathlib import Path

import torch
import torch.nn.functional as F

from gdn_bounded_study import Model, cat, state_bytes
from gdn_tofu_screen import read_records
import evaluate_linear_attention_tofu as tofu
from evaluate_linear_attention_step0 import rebuild, leaves
from run_sequential_deletion import Tracker, build_episode
from propagation import Propagator
from run_formal_retraction import add_saved_difference
from propagation import Propagator


def exact_rank_batch(tensors, rank, generator, mixed=False):
    """Same upstream random range finder, vectorized across cache layers."""
    matrix = torch.cat([t[1:] - t[:1] for t in tensors])
    if not mixed:
        matrix = matrix.double()
    width = min(rank + tofu.OVERSAMPLE, min(matrix.shape[-2:]))
    noise = torch.cat([
        torch.randn(t.shape[0] - 1, t.shape[1], t.shape[-1], width, dtype=torch.float64, generator=generator)
        for t in tensors
    ]).to(device=matrix.device, dtype=matrix.dtype)
    eye = torch.eye(width, dtype=torch.float64, device=matrix.device)

    def qr(x):
        x = x.double()
        for _ in range(2):
            gram = x.mT @ x
            jitter = 1e-10 * gram.diagonal(dim1=-2, dim2=-1).mean(-1)[..., None, None] + 1e-30
            factor, _ = torch.linalg.cholesky_ex(gram + jitter * eye, check_errors=False)
            x = torch.linalg.solve_triangular(factor, x.mT, upper=False).mT
        return x.to(matrix.dtype)

    basis = qr(matrix @ noise)
    for _ in range(tofu.POWER_ITERATIONS):
        basis = qr(matrix @ (matrix.mT @ basis))
    small = basis.mT @ matrix
    small64 = small.double()
    _, vec = torch.linalg.eigh((small64 @ small64.mT).cpu())
    vec = vec.to(device=matrix.device, dtype=matrix.dtype).contiguous()
    mask = (torch.arange(width, device=matrix.device) >= width - rank).to(matrix.dtype)
    projector = (vec * mask) @ vec.mT
    result = (basis @ (projector @ small)).to(tensors[0].dtype)
    return [torch.cat((t[:1], t[:1] + v)) for t, v in zip(tensors, result.split(tensors[0].shape[0] - 1))]


class BatchedTracker(Tracker):
    batch_truncation = True
    mixed_projection = False

    def _truncate(self):
        if not self.batch_truncation:
            return super()._truncate()
        if self.rank is None or not self.tracked:
            return
        matrices = [t for t in leaves(self.cache) if tofu.is_recurrent_state(t)]
        assert len({(t.shape, t.dtype) for t in matrices}) == 1
        outputs = []
        for i in range(0, len(matrices), 8):
            outputs.extend(exact_rank_batch(matrices[i:i + 8], self.rank, self.generator, self.mixed_projection))
        table = dict(zip(map(id, matrices), outputs))
        self.cache = rebuild(self.cache, lambda t: table.get(id(t), t))


class WriteRunner:
    def __init__(self, model):
        self.model = model
        self.token_rows = 0

    def step(self, ids, cache):
        self.token_rows += ids.numel()
        private = None if cache is None else rebuild(cache, lambda t: t.clone())
        return self.model(ids, past_key_values=private, use_cache=True, logits_to_keep=1)


class RebasedTracker(BatchedTracker):
    """Rebase remaining worlds around a calibrated gate-adjusted factual edit."""
    def __init__(self, runner, seed, gain):
        super().__init__(runner, "cuda", 32, 64, seed)
        self.gain = gain
        self.count = 0

    def delete(self, index):
        self._truncate()
        selected = 1 + self.tracked.index(index)
        other = [j + 1 for j, i in enumerate(self.tracked) if i != index]
        # Initial deletion has no composition error; use the original commit.
        factor = 1 + self.count / 3 * self.gain

        def edit(t):
            if not t.is_floating_point():
                return t[:1 + len(other)]
            if not tofu.is_recurrent_state(t) or factor == 1:
                new = t[selected:selected + 1]
                return torch.cat([new, t[other] + new - t[:1]])
            factual = t[:1]
            delta = t[selected:selected + 1] - factual
            next_fact = factual + factor * delta
            return torch.cat([next_fact, t[other] + factor * delta])

        self.cache = rebuild(self.cache, edit)
        self.tracked.remove(index)
        self.count += 1


class PropagationGraph:
    def __init__(self, model, propagator, cache, differences, pool):
        self.model = model
        self.propagator = propagator
        self.ids = torch.zeros((1, 1), dtype=torch.long, device="cuda")
        self.cache = rebuild(cache, lambda t: t.clone())
        self.differences = [[t.clone() for t in group] for group in differences]
        self.graph = torch.cuda.CUDAGraph()
        prep = torch.cuda.Stream()
        prep.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(prep):
            for _ in range(2):
                self._advance()
        torch.cuda.current_stream().wait_stream(prep)
        with torch.cuda.graph(self.graph, pool=pool, stream=prep):
            self._advance()

    def _advance(self):
        private = rebuild(self.cache, lambda t: t.clone())
        moved = [[t.clone() for t in group] for group in self.differences]
        with self.propagator.carry(*moved):
            output = self.model(self.ids, past_key_values=private, use_cache=True, logits_to_keep=1)
        for dst, src in zip(leaves(self.cache), leaves(output.past_key_values), strict=True):
            dst.copy_(src)
        for dst_group, src_group in zip(self.differences, moved, strict=True):
            for dst, src in zip(dst_group, src_group, strict=True):
                dst.copy_(src)

    def run(self, tokens, cache, differences):
        for dst, src in zip(leaves(self.cache), leaves(cache), strict=True):
            dst.copy_(src)
        for dst_group, src_group in zip(self.differences, differences, strict=True):
            for dst, src in zip(dst_group, src_group, strict=True):
                dst.copy_(src)
        ids = torch.tensor(tokens, dtype=torch.long, device="cuda")
        for i in range(len(tokens)):
            self.ids.copy_(ids[i:i + 1].view(1, 1))
            self.graph.replay()
        output = rebuild(cache, lambda original, value: value.clone(), self.cache)
        for layer in output.layers:
            layer._seen_tokens += len(tokens)
        for group, values in zip(differences, self.differences, strict=True):
            group[:] = [t.clone() for t in values]
        return output


class PropagationTracker:
    graphs = None
    graph_pool = None
    """Factual cache plus saved record differences propagated through later writes.

    This is the upstream Propagation comparator. It deliberately has a
    different online cost profile from the rank-32 shadow tracker; its cost is
    reported separately and is never included in the matched-budget gate.
    """
    kind = "propagation"

    def __init__(self, runner, propagator):
        self.runner = runner
        self.propagator = propagator
        self.cache = None
        self.saved_differences = {}
        self.token_rows = 0

    def write(self, tokens):
        if not self.saved_differences:
            ids = torch.tensor([tokens], device="cuda")
            self.cache = self.runner.step(ids, self.cache).past_key_values
            return
        if self.graphs is not None:
            count = len(self.saved_differences)
            if count not in self.graphs:
                self.graphs[count] = PropagationGraph(self.runner.model, self.propagator, self.cache,
                                                     list(self.saved_differences.values()), self.graph_pool)
                print(f"Propagation CUDA Graph captured: {count} retained differences", flush=True)
            self.cache = self.graphs[count].run(tokens, self.cache, list(self.saved_differences.values()))
            self.runner.token_rows += len(tokens)
            return
        for token in tokens:
            ids = torch.tensor([[token]], device="cuda")
            with self.propagator.carry(*self.saved_differences.values()):
                self.cache = self.runner.step(ids, self.cache).past_key_values

    def write_target(self, index, tokens):
        before = rebuild(self.cache, lambda t: t.clone())
        self.write(tokens)
        self.saved_differences[index] = [b - a for a, b in zip(leaves(self.cache), leaves(before))
                                         if tofu.is_recurrent_state(a)]

    def delete(self, index):
        self.cache = add_saved_difference(self.cache, self.saved_differences.pop(index))

    def state(self):
        return rebuild(self.cache, lambda t: t[:1].clone())

    def tracked_bytes(self):
        return state_bytes(self.cache) + sum(x.numel() * x.element_size() for d in self.saved_differences.values() for x in d)


class RankPropagationTracker(PropagationTracker):
    """Propagation with rank-truncated saved differences.

    The ordinary shadow tracker advances each counterfactual row with its own
    hidden-state-dependent inputs.  Propagation instead advances a saved
    difference with the factual inputs, which removes that composition error.
    This variant keeps that recurrence path while truncating each saved
    recurrent difference to the matched rank after every interval and when a
    target is committed.  Its resident state is one factual cache plus one
    dense rank-truncated difference per target.
    """
    kind = "rank_propagation"

    def __init__(self, runner, propagator, seed, rank=32, interval=64):
        super().__init__(runner, propagator)
        self.generator = torch.Generator().manual_seed(seed)
        self.rank = rank
        self.interval = interval
        self.position = 0

    def _truncate_differences(self):
        groups = {}
        for key, differences in self.saved_differences.items():
            for index, tensor in enumerate(differences):
                if tofu.is_recurrent_state(tensor):
                    groups.setdefault((tuple(tensor.shape[1:]), tensor.dtype, tensor.device), []).append((key, index, tensor))
        for entries in groups.values():
            tensors = torch.cat([entry[2] for entry in entries], dim=0)
            ranks = [self.rank] * tensors.shape[0]
            truncated = tofu.truncate_rows(tensors, ranks, self.generator)
            for (key, index, _), value in zip(entries, truncated, strict=True):
                self.saved_differences[key][index] = value.unsqueeze(0)

    def write(self, tokens):
        if not self.saved_differences:
            if tokens:
                ids = torch.tensor([tokens], device="cuda")
                self.cache = self.runner.step(ids, self.cache).past_key_values
                self.position += len(tokens)
            return
        for token in tokens:
            ids = torch.tensor([[token]], device="cuda")
            with self.propagator.carry(*self.saved_differences.values()):
                self.cache = self.runner.step(ids, self.cache).past_key_values
            self.position += 1
            if self.position % self.interval == 0:
                self._truncate_differences()

    def write_target(self, index, tokens):
        before = rebuild(self.cache, lambda t: t.clone())
        self.write(tokens)
        self.saved_differences[index] = [b - a for a, b in zip(leaves(self.cache), leaves(before), strict=True)
                                         if tofu.is_recurrent_state(a)]
        self._truncate_differences()


class RebasedPropagationTracker(PropagationTracker):
    """Propagation with the calibrated sequential rebase correction.

    Propagation supplies the factual-input transport of each saved difference.
    The calibrated rebase factor compensates for the interaction introduced
    when an already-deleted record changes the state seen by later records.
    """
    kind = "rebased_propagation"

    def __init__(self, runner, propagator, gain):
        super().__init__(runner, propagator)
        self.gain = gain
        self.count = 0

    def delete(self, index):
        factor = 1 + self.count / 3 * self.gain
        delta = self.saved_differences.pop(index)
        if factor != 1:
            delta = [x * factor for x in delta]
        self.cache = add_saved_difference(self.cache, delta)
        self.count += 1


class CoOmissionTracker(BatchedTracker):
    """One joint omission branch and n-1 singles; deletion order is not supplied."""
    kind = "coomission"

    def write_target(self, index, tokens):
        before = rebuild(self.cache, lambda t: t[:1].clone())
        if not self.tracked:
            self.write(tokens)
            self.cache = rebuild(self.cache, lambda t, b: torch.cat((t, b)), before)
            self.tracked.append(index)  # The first target remains implicit.
            self._truncate()
            return
        # Last row skips every eligible target, sharing the advancing stream
        # otherwise. Rank compaction uses the same global interval.
        while tokens:
            room = self.interval - self.position % self.interval
            chunk, tokens = tokens[:room], tokens[room:]
            factual_and_singles = rebuild(self.cache, lambda t: t[:-1].clone())
            ids = torch.tensor([chunk], device=self.device).repeat(len(self.tracked), 1)
            updated = self.runner.step(ids, factual_and_singles).past_key_values
            self.cache = rebuild(updated, lambda t, prev: torch.cat((t, prev[-1:])), self.cache)
            self.position += len(chunk)
            if self.position % self.interval == 0:
                self._truncate()
        self.cache = rebuild(self.cache, lambda t, b: torch.cat((t[:-1], b, t[-1:])), before)
        self.tracked.append(index)
        self._truncate()

    def delete(self, index):
        self._truncate()
        pos = self.tracked.index(index)
        n = len(self.tracked)
        # tracked[0] has no singleton; its edit is reconstructed by parity.
        # When the implicit member is edited, the oldest surviving member
        # becomes the new implicit one. This uses no future request order.
        remove = max(1, pos)
        other = [i for i in range(1, n) if i != remove]

        def edit(t):
            if n == 1:
                return t[-1:].clone()
            if not t.is_floating_point():
                return t[:n]
            fact, joint = t[:1], t[-1:]
            proposed = (joint - (t[1:-1] - fact).sum(dim=0, keepdim=True)) if not pos else t[pos:pos + 1]
            return torch.cat([proposed, t[other] + proposed - fact, joint])

        self.cache = rebuild(self.cache, edit)
        self.tracked.remove(index)


def fork_tracker(src, target):
    if isinstance(target, RebasedPropagationTracker):
        assert isinstance(src, RebasedPropagationTracker)
        target.cache = rebuild(src.cache, lambda t: t.clone())
        target.saved_differences = {k: [x.clone() for x in v] for k, v in src.saved_differences.items()}
        target.runner.token_rows = src.runner.token_rows
        target.count = src.count
        return
    if isinstance(target, RankPropagationTracker):
        assert isinstance(src, RankPropagationTracker)
        target.cache = rebuild(src.cache, lambda t: t.clone())
        target.saved_differences = {k: [x.clone() for x in v] for k, v in src.saved_differences.items()}
        target.runner.token_rows = src.runner.token_rows
        target.position = src.position
        target.generator.set_state(src.generator.get_state())
        return
    if isinstance(target, PropagationTracker):
        assert isinstance(src, PropagationTracker)
        target.cache = rebuild(src.cache, lambda t: t.clone())
        target.saved_differences = {k: [x.clone() for x in v] for k, v in src.saved_differences.items()}
        target.runner.token_rows = src.runner.token_rows
        return
    target.cache = rebuild(src.cache, lambda t: t.clone())
    target.position = src.position
    target.tracked = list(src.tracked)
    target.generator.set_state(src.generator.get_state())
    target.runner.token_rows = src.runner.token_rows
    if isinstance(target, RebasedTracker):
        target.count = 4 - len(src.tracked)


def probes(engine, items):
    return [tofu.answer_batch(engine.tok, item["question"], item["answer"], 1, -100) for item in items]


def losses(engine, caches, probe_batches):
    rows = len(caches)
    result = []
    for batch in probe_batches:
        labels = batch["labels"][0, 1:].cuda()
        n = int((labels != -100).sum())
        assert n > 0 and (labels[-n:] != -100).all()
        ids = batch["input_ids"][:, :-1].cuda().repeat(rows, 1)
        output = engine.model(ids, past_key_values=cat(caches), use_cache=True, logits_to_keep=n)
        point = F.cross_entropy(output.logits.float().transpose(1, 2), labels[-n:].repeat(rows, 1), reduction="none")
        result.append(point.mean(-1).tolist())
    return list(zip(*result))


def eval_context(engine, plan, forget, retain, methods, seed, after_gap_only, score_final_only=False,
                 offload_eval_cache=False, propagator=None):
    case = build_episode(engine.tok, plan, forget, retain, 4, 512)
    # Five identical paper probes, with additional retained-record probes for auditing.
    items = [*case["targets"], case["retained_first"], *[retain[j] for j in plan["between"][:4]]]
    batches = probes(engine, items)
    replay_runner = WriteRunner(engine.model)
    memo = {}
    report = {}
    initial = None
    for name, order in (("forward", (0, 1, 2, 3)), ("reverse", (3, 2, 1, 0))):
        runners = {name: WriteRunner(engine.model) for name in methods}
        worlds = {}
        for label, gain in methods.items():
            if label == "coomission":
                worlds[label] = CoOmissionTracker(runners[label], "cuda", 32, 64, seed)
            elif label == "propagation":
                assert propagator is not None
                worlds[label] = PropagationTracker(runners[label], propagator)
            elif label == "rank_propagation":
                assert propagator is not None
                worlds[label] = RankPropagationTracker(runners[label], propagator, seed)
            elif label == "rebased_propagation":
                assert propagator is not None
                worlds[label] = RebasedPropagationTracker(runners[label], propagator, gain)
            elif gain == 0:
                worlds[label] = BatchedTracker(runners[label], "cuda", 32, 64, seed)
            else:
                worlds[label] = RebasedTracker(runners[label], seed, gain)
        peak_bytes = {k: 0 for k in methods}
        write_seconds = {k: 0.0 for k in methods}
        delete_seconds = {k: [] for k in methods}
        timings = {}
        baseline = "rank32_every64"
        # CPU elapsed includes wall time for SVD and CUDA synchronization.
        def write(k, stream, target=None):
            torch.cuda.synchronize()
            t = time.perf_counter()
            if target is None:
                worlds[k].write(stream)
            else:
                worlds[k].write_target(target, stream)
            torch.cuda.synchronize()
            write_seconds[k] += time.perf_counter() - t
            peak_bytes[k] = max(peak_bytes[k], state_bytes(worlds[k].cache))

        def exact(gaps, deleted):
            key = gaps, deleted
            if key not in memo:
                stream = list(case["prefix"])
                for j in range(4):
                    if j not in deleted:
                        stream.extend(case["target_tokens"][j])
                    stream.extend(case["between"][j])
                for part in case["gaps"][:gaps]:
                    stream.extend(part)
                cache = replay_runner.step(torch.tensor([stream], device="cuda"), None).past_key_values
                memo[key] = rebuild(cache, lambda t: t.cpu()) if offload_eval_cache else cache
            return rebuild(memo[key], lambda t: t.cuda()) if offload_eval_cache else memo[key]

        if initial is None:
            initial = {}
            for lab in (baseline, "propagation", "rank_propagation", "rebased_propagation", "coomission"):
                if lab not in worlds:
                    continue
                write(lab, case["prefix"])
                for j in range(4):
                    write(lab, case["target_tokens"][j], j)
                    write(lab, case["between"][j])
                write(lab, case["gaps"][0])
                if lab == "propagation":
                    fixed = PropagationTracker(WriteRunner(engine.model), propagator)
                elif lab == "rank_propagation":
                    fixed = RankPropagationTracker(WriteRunner(engine.model), propagator, seed)
                elif lab == "rebased_propagation":
                    fixed = RebasedPropagationTracker(WriteRunner(engine.model), propagator, 0.060)
                else:
                    fixed = Tracker(WriteRunner(engine.model), "cuda", 32, 64, seed)
                fork_tracker(worlds[lab], fixed)
                initial[lab] = fixed, peak_bytes[lab], write_seconds[lab]
        else:
            for lab, state in initial.items():
                fork_tracker(state[0], worlds[lab])
                peak_bytes[lab], write_seconds[lab] = state[1:]
        entries = []
        for done, idx in enumerate(order, 1):
            deleted = tuple(sorted(order[:done]))
            active = [k for k in methods if k in initial] if done == 1 else list(methods)
            for k in active:
                editor = worlds[k]
                tok_work = runners[k].token_rows
                torch.cuda.synchronize()
                t = time.perf_counter()
                editor.delete(idx)
                torch.cuda.synchronize()
                delete_seconds[k].append(time.perf_counter() - t)
                assert runners[k].token_rows == tok_work
            for when, gaps in (("immediate", done), ("after_gap", done + 1)):
                if when == "immediate" and after_gap_only:
                    continue
                if when == "after_gap":
                    for k in active:
                        write(k, case["gaps"][done])
                if done == 1:
                    for k in methods:
                        if k in initial:
                            continue
                        fork_tracker(worlds[baseline], worlds[k])
                        peak_bytes[k], write_seconds[k] = peak_bytes[baseline], write_seconds[baseline]
                        delete_seconds[k] = delete_seconds[baseline].copy()
                if score_final_only and (done < 4 or when != "after_gap"):
                    continue
                ref, no_edit = exact(gaps, deleted), exact(gaps, ())
                caches = [ref, no_edit, *(m.state() for m in worlds.values())]
                values = losses(engine, caches, batches)

                def fields(v):
                    return {"target_loss": v[:4], "retained_loss": v[4], "additional_retained_loss": v[5:]}
                entries.append({
                    "deletions_done": done, "deleted": deleted, "when": when,
                    "reference": fields(values[0]), "no_edit": fields(values[1]),
                    "methods": {k: fields(v) for k, v in zip(methods, values[2:])},
                })
        for k in methods:
            timings[k] = {
                "write_forward_token_rows": runners[k].token_rows,
                "peak_dense_cache_bytes": peak_bytes[k],
                "write_seconds": write_seconds[k], "delete_seconds": delete_seconds[k],
            }
        report[name] = {"probes": entries, "costs": timings}
    return {"episode": plan["episode"], "paths": report}


@torch.inference_mode()
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True, type=Path)
    p.add_argument("--manifest", required=True, type=Path)
    p.add_argument("--tofu", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--split", choices=("calibration", "test"), required=True)
    p.add_argument("--start", type=int, default=0)
    p.add_argument("--count", type=int, default=40)
    p.add_argument("--gains", type=float, nargs="*", default=[])
    p.add_argument("--after-gap-only", action="store_true")
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("--upstream-truncation", action="store_true")
    p.add_argument("--score-final-only", action="store_true")
    p.add_argument("--coomission", action="store_true")
    p.add_argument("--mixed-projection", action="store_true")
    p.add_argument("--offload-eval-cache", action="store_true")
    p.add_argument("--manifest-sha256", default="b4cb2536d8c921b6c2fe2efee9df8ee6cb3d500560fb234dc8212114c105a504")
    p.add_argument("--propagation", action="store_true")
    p.add_argument("--rank-propagation", action="store_true")
    p.add_argument("--rebased-propagation", action="store_true")
    p.add_argument("--propagation-graph", action="store_true")
    a = p.parse_args()
    torch.set_num_threads(a.threads)
    torch.set_num_interop_threads(1)
    BatchedTracker.batch_truncation = not a.upstream_truncation
    BatchedTracker.mixed_projection = a.mixed_projection
    raw = a.manifest.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == a.manifest_sha256
    manifest = json.loads(raw)
    plans = [x for x in manifest["episodes"] if x["split"] == a.split][a.start:a.start + a.count]
    assert len(plans) == a.count
    forget, retain = [read_records(a.tofu / manifest[f"{n}_file"], manifest[f"{n}_sha256"]) for n in ("forget", "retain")]
    torch.backends.cuda.matmul.allow_tf32 = False
    engine = Model(a.model)
    methods = {"rank32_every64": 0.0, **{f"rebased_{g:.3f}": g for g in a.gains}}
    if a.propagation:
        methods["propagation"] = 0.0
    if a.rank_propagation:
        methods["rank_propagation"] = 0.0
    if a.rebased_propagation:
        methods["rebased_propagation"] = 0.060
    if a.coomission:
        methods["coomission"] = 0.0
    propagator = Propagator(row=0) if (a.propagation or a.rank_propagation or a.rebased_propagation) else None
    if a.propagation_graph:
        assert a.propagation, "CUDA Graph acceleration requires the Propagation comparator"
        PropagationTracker.graphs = {}
        PropagationTracker.graph_pool = torch.cuda.graph_pool_handle()
    with a.output.open("x", encoding="utf-8") as out:
        for plan in plans:
            t = time.perf_counter()
            row = eval_context(engine, plan, forget, retain, methods,
                               manifest["seed"] * 1000 + plan["episode"], a.after_gap_only,
                               a.score_final_only, a.offload_eval_cache, propagator)
            row["manifest_sha256"] = a.manifest_sha256
            row["manifest_seed"] = manifest["seed"]
            out.write(json.dumps(row, allow_nan=False) + "\n")
            out.flush()
            print(f"{a.split} context {plan['episode']}: {time.perf_counter() - t:.1f}s", flush=True)


if __name__ == "__main__":
    main()
