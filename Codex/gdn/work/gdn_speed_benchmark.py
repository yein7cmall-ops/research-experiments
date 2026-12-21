"""Isolated GDN-340M throughput evaluation; accepts calibration IDs only."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import importlib
import json
import math
from pathlib import Path
import statistics
import time
from unittest.mock import patch

import torch
import torch.nn.functional as F

import gdn_sequential_sota as study


PROJECT = Path(__file__).resolve().parent
MANIFEST = PROJECT / "unwrite-upstream/runs/tofu_multi/manifest.json"
TOFU = PROJECT / "gdn-study/tofu"
EXPECTED_MANIFEST = "b4cb2536d8c921b6c2fe2efee9df8ee6cb3d500560fb234dc8212114c105a504"
METHODS = {"rank32_every64": 0.0, "rebased_0.060": 0.06}
VARIANTS = ("original", "threaded", "packed", "packed_chunk", "packed_graph", "threaded_graph")


def cpu_eigenvectors(matrix, pool):
    """Use the same FP64 Torch/LAPACK solver, parallelized over independent heads."""
    matrix = matrix.cpu()
    sizes = min(matrix.shape[0], pool.workers)
    return torch.cat(list(pool.map(lambda part: torch.linalg.eigh(part)[1], matrix.chunk(sizes))))


def project_group(tensors, rank, generator, pool):
    """Same seeded mixed-precision projection, one batch across all 24 layers."""
    # torch.randn calls remain per layer and in original order.
    matrix = torch.cat([tensor[1:] - tensor[:1] for tensor in tensors])
    width = min(rank + study.tofu.OVERSAMPLE, min(matrix.shape[-2:]))
    noise = torch.cat([
        torch.randn(t.shape[0] - 1, t.shape[1], t.shape[-1], width,
                    dtype=torch.float64, generator=generator)
        for t in tensors
    ]).to(matrix)
    eye = torch.eye(width, dtype=torch.float64, device=matrix.device)

    def qr(value):
        value = value.double()
        for _ in range(2):
            gram = value.mT @ value
            jitter = 1e-10 * gram.diagonal(dim1=-2, dim2=-1).mean(-1)[..., None, None] + 1e-30
            factor, _ = torch.linalg.cholesky_ex(gram + jitter * eye, check_errors=False)
            value = torch.linalg.solve_triangular(factor, value.mT, upper=False).mT
        return value.to(matrix.dtype)

    basis = qr(matrix @ noise)
    for _ in range(study.tofu.POWER_ITERATIONS):
        basis = qr(matrix @ (matrix.mT @ basis))
    small = basis.mT @ matrix
    small64 = small.double()
    vectors = cpu_eigenvectors(small64 @ small64.mT, pool).to(matrix).contiguous()
    mask = (torch.arange(width, device=matrix.device) >= width - rank).to(matrix.dtype)
    result = (basis @ (((vectors * mask) @ vectors.mT) @ small)).to(tensors[0].dtype)
    return [torch.cat((t[:1], t[:1] + v)) for t, v in zip(tensors, result.split(tensors[0].shape[0] - 1))]


def truncate(tracker, pool, grouped):
    if tracker.rank is None or not tracker.tracked:
        return
    matrices = [t for t in study.leaves(tracker.cache) if study.tofu.is_recurrent_state(t)]
    assert matrices and len({(t.shape, t.dtype) for t in matrices}) == 1
    outputs = []
    size = len(matrices) if grouped else 8
    for i in range(0, len(matrices), size):
        outputs.extend(project_group(matrices[i:i + size], tracker.rank, tracker.generator, pool))
    table = dict(zip(map(id, matrices), outputs))
    tracker.cache = study.rebuild(tracker.cache, lambda tensor: table.get(id(tensor), tensor))


def pack_probes(engine, caches, batches, group_size=3):
    """Right-pad independent causal queries, without scoring any padded tokens."""
    rows = len(caches)
    found = {}
    # Preserve the original FLA <=64 dispatch boundary.
    for short in (True, False):
        same_kernel = [
            (index, item) for index, item in enumerate(batches)
            if ((item["input_ids"].shape[1] - 1) <= 64) == short
        ]
        for start in range(0, len(same_kernel), group_size):
            group = same_kernel[start:start + group_size]
            if len(group) == 1:
                index, item = group[0]
                found[index] = [row[0] for row in ORIGINAL_LOSSES(engine, caches, [item])]
                continue
            sizes = [item["input_ids"].shape[1] - 1 for _, item in group]
            width = max(sizes)
            ids = torch.cat([
                F.pad(item["input_ids"][:, :-1], (0, width - size)).repeat(rows, 1)
                for (_, item), size in zip(group, sizes)
            ]).cuda()
            hidden = engine.model.model(
                input_ids=ids, past_key_values=study.cat(caches * len(group)), use_cache=True
            ).last_hidden_state
            for block, ((index, item), end) in enumerate(zip(group, sizes)):
                labels = item["labels"][0, 1:]
                count = int((labels != -100).sum())
                assert count > 0 and (labels[-count:] != -100).all()
                selected = hidden[block * rows:(block + 1) * rows, end - count:end]
                logits = engine.model.lm_head(selected)
                point = F.cross_entropy(logits.float().transpose(1, 2),
                                        labels[-count:].cuda().repeat(rows, 1), reduction="none")
                found[index] = point.mean(-1)
            del hidden
    # Fallback probe outputs are already on CPU; consolidate packed outputs once.
    on_device = [index for index, value in found.items() if isinstance(value, torch.Tensor)]
    if on_device:
        host = torch.stack([found[index] for index in on_device]).tolist()
        found.update(zip(on_device, host))
    return list(zip(*(found[index] for index in range(len(batches)))))


ORIGINAL_LOSSES = study.losses
ORIGINAL_TRUNCATE = study.BatchedTracker._truncate
ORIGINAL_STEP = study.WriteRunner.step


class EigPool(ThreadPoolExecutor):
    def __init__(self, workers):
        super().__init__(workers)
        self.workers = workers


class WriteGraph:
    """Capture unchanged FP32 forwards of full 64-token chunks, not rank projection."""
    def __init__(self, runner, ids, state):
        self.ids = ids.clone()
        self.source = study.rebuild(state, lambda value: value.clone())
        self.graph = torch.cuda.CUDAGraph()
        # Prewarm and compile on a secondary stream before entering capture.
        prep = torch.cuda.Stream()
        prep.wait_stream(torch.cuda.current_stream())
        with torch.cuda.stream(prep):
            for _ in range(2):
                self._forward(runner)
        torch.cuda.current_stream().wait_stream(prep)
        with torch.cuda.graph(self.graph, stream=prep):
            self.output = self._forward(runner)

    def _forward(self, runner):
        # FLA mutates cache metadata during forward. Clone the cache tree;
        # the tensor inputs remain at the captured static addresses.
        private = study.rebuild(self.source, lambda value: value)
        return runner.model(self.ids, past_key_values=private, use_cache=True, logits_to_keep=1)

    def run(self, ids, state):
        self.ids.copy_(ids)
        for target, data in zip(study.leaves(self.source), study.leaves(state), strict=True):
            target.copy_(data)
        self.graph.replay()
        # Output cannot alias the graph's static buffers after the next replay.
        state_out = study.rebuild(self.output.past_key_values, lambda value: value.clone())
        for src, dest in zip(state.layers, state_out.layers, strict=True):
            dest._seen_tokens = src._seen_tokens + ids.shape[1]
        return type(self.output)(past_key_values=state_out, logits=self.output.logits.clone())


def graph_step(graphs, runner, ids, state):
    if state is None or ids.shape[1] != 64:
        return ORIGINAL_STEP(runner, ids, state)
    key = ids.shape[0]
    if key not in graphs:
        graphs[key] = WriteGraph(runner, ids, state)
    runner.token_rows += ids.numel()
    return graphs[key].run(ids, state)


class Profile:
    def __init__(self, enabled):
        self.enabled = enabled
        self.parts = []

    def wrap(self, name, call):
        if not self.enabled:
            return call

        def timed(*args, **kwargs):
            before, after = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
            before.record()
            result = call(*args, **kwargs)
            after.record()
            self.parts.append((name, before, after))
            return result

        return timed

    def result(self):
        sums = {}
        for name, before, after in self.parts:
            metric = sums.setdefault(name, {"count": 0, "seconds": 0.0})
            metric["count"] += 1
            metric["seconds"] += before.elapsed_time(after) / 1000
        return sums


@contextmanager
def variant_config(name, pool, profile, graphs):
    grouped = name.startswith("packed")
    tr = ORIGINAL_TRUNCATE if name == "original" else lambda self: truncate(self, pool, grouped)
    score = pack_probes if grouped else ORIGINAL_LOSSES
    layer = importlib.import_module("fla.layers.gated_deltanet")
    original_kernel = layer.fused_recurrent_gated_delta_rule
    step = (lambda self, ids, state: graph_step(graphs, self, ids, state)) if name.endswith("_graph") else ORIGINAL_STEP

    def chunk_for_short_input(*args, **kwargs):
        if 32 <= kwargs["q"].shape[1] <= 64:
            return layer.chunk_gated_delta_rule(*args, **kwargs)
        return original_kernel(*args, **kwargs)

    with (
        patch.object(study.BatchedTracker, "_truncate", profile.wrap("compress", tr)),
        patch.object(study.WriteRunner, "step", profile.wrap("state_forward_or_replay", step)),
        patch.object(study, "losses", profile.wrap("score_probes", score)),
        patch.object(layer, "fused_recurrent_gated_delta_rule",
                     chunk_for_short_input if name == "packed_chunk" else original_kernel),
    ):
        yield


def audit(original, faster):
    assert original["episode"] == faster["episode"]
    max_error = 0.0
    max_effect_error = 0.0
    for path in ("forward", "reverse"):
        a, b = original["paths"][path], faster["paths"][path]
        assert len(a["probes"]) == len(b["probes"]) == 4
        for method in METHODS:
            for budget in ("write_forward_token_rows", "peak_dense_cache_bytes"):
                assert a["costs"][method][budget] == b["costs"][method][budget]
        for x, y in zip(a["probes"], b["probes"]):
            for key in ("deletions_done", "deleted", "when"):
                assert x[key] == y[key]
            for p, q in ((x["reference"], y["reference"]), (x["no_edit"], y["no_edit"]),
                         *((x["methods"][k], y["methods"][k]) for k in METHODS)):
                left = [*p["target_loss"], p["retained_loss"], *p["additional_retained_loss"]]
                right = [*q["target_loss"], q["retained_loss"], *q["additional_retained_loss"]]
                assert len(left) == len(right) == 9
                assert all(map(math.isfinite, (*left, *right)))
                max_error = max(max_error, *(abs(v - w) for v, w in zip(left, right)))
            # Also verify paired effects, which may be orders of magnitude smaller than the raw losses.
            def effect(probe):
                def flatten(outcome):
                    return [*outcome["target_loss"], outcome["retained_loss"], *outcome["additional_retained_loss"]]
                old, new = (flatten(probe["methods"][method]) for method in METHODS)
                return [v - u for u, v in zip(old, new)]

            max_effect_error = max(max_effect_error, *(abs(v - w) for v, w in zip(effect(x), effect(y))))
    return {"max_nll_error": max_error, "max_paired_effect_error": max_effect_error,
            "passed": max(max_error, max_effect_error) <= 0.0001}


def cpu_smoke(pool):
    torch.manual_seed(20261211)
    matrix = torch.randn(384, 40, 40, dtype=torch.float64)
    matrix = matrix @ matrix.mT
    answers = {}
    for name, eigensolver in (("original", lambda x: torch.linalg.eigh(x)[1]),
                              ("threaded", lambda x: cpu_eigenvectors(x, pool))):
        answer = eigensolver(matrix)  # Warm worker and LAPACK contexts.
        timings = []
        for _ in range(5):
            start = time.perf_counter()
            result = eigensolver(matrix)
            timings.append(time.perf_counter() - start)
            assert torch.equal(result, answer)
        answers[name] = (answer, statistics.median(timings) * 1000)
    assert torch.equal(answers["original"][0], answers["threaded"][0])
    timings = {name: values[1] for name, values in answers.items()}
    print(json.dumps({"check": "384 independent FP64 eigensolves, 40x40", "bit_equal": True,
                      "median_ms": timings, "speedup": timings["original"] / timings["threaded"]}), flush=True)


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=4)
    parser.add_argument("--cases", type=int, nargs="+", default=[0, 1])
    parser.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS[:2])
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--cpu-smoke", action="store_true")
    args = parser.parse_args()
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    with EigPool(args.workers) as pool:
        if args.cpu_smoke:
            cpu_smoke(pool)
            return
        if not args.model or "original" not in args.variants or args.repeats < 1:
            parser.error("comparison requires --model, the original variant, and a positive repeat count")
        if len(set(args.variants)) != len(args.variants) or len(set(args.cases)) != len(args.cases):
            parser.error("select unique variants and calibration cases")
        raw = MANIFEST.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == EXPECTED_MANIFEST
        manifest = json.loads(raw)
        plans = {row["episode"]: row for row in manifest["episodes"] if row["split"] == "calibration"}
        if not set(args.cases) <= plans.keys():
            parser.error("only calibration episode IDs are accepted")
        forget, retain = [study.read_records(TOFU / manifest[f"{name}_file"], manifest[f"{name}_sha256"])
                          for name in ("forget", "retain")]
        torch.backends.cuda.matmul.allow_tf32 = False
        study.BatchedTracker.mixed_projection = True
        engine = study.Model(args.model)
        measurements, audits, graphs = {}, {}, {}
        for repeat in range(args.repeats):
            for index, case in enumerate(args.cases):
                shift = (index + repeat) % len(args.variants)
                order = args.variants[shift:] + args.variants[:shift]
                result = {}
                for name in order:
                    profile = Profile(args.profile)
                    torch.cuda.synchronize()
                    torch.cuda.reset_peak_memory_stats()
                    start = time.perf_counter()
                    with variant_config(name, pool, profile, graphs):
                        result[name] = study.eval_context(engine, plans[case], forget, retain, METHODS,
                                                          manifest["seed"] * 1000 + case, True)
                    torch.cuda.synchronize()
                    wall = time.perf_counter() - start
                    measurements.setdefault(name, []).append(wall)
                    print(json.dumps({"variant": name, "case": case, "repeat": repeat, "wall_seconds": wall,
                                      "peak_allocated_bytes": torch.cuda.max_memory_allocated(),
                                      "profile": profile.result()}), flush=True)
                for name, outcome in result.items():
                    check = audit(result["original"], outcome)
                    audits[name] = audits.get(name, True) and check["passed"]
                    print(json.dumps({"variant": name, "case": case, "repeat": repeat, "audit": check}), flush=True)
        medians = {name: statistics.median(values) for name, values in measurements.items()}
        ratios = {name: medians["original"] / t for name, t in medians.items()}
        print(json.dumps({"median_seconds": medians, "score_audit_passed_all": audits,
                          "end_to_end_speedup": ratios,
                          "verified_10x": any(audits[k] and ratio >= 10 for k, ratio in ratios.items())}),
              flush=True)


if __name__ == "__main__":
    main()
