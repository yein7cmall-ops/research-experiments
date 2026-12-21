"""Opt-in CUDA FP64 eigensolver for the calibration-only GDN benchmark."""
from __future__ import annotations

import json
import statistics
import sys
import time
from contextlib import contextmanager
from unittest.mock import patch

import torch
import gdn_speed_benchmark as bench

ORIGINAL_CONFIG = bench.variant_config
VARIANT = "gpu_fp64"


def cuda_eigenvectors(matrix, _pool=None):
    if not matrix.is_cuda or matrix.dtype != torch.float64:
        raise ValueError("GPU FP64 variant requires a CUDA float64 Gram matrix")
    return torch.linalg.eigh(matrix)[1]


@contextmanager
def variant_config(name, pool, profile, graphs):
    if name != VARIANT:
        with ORIGINAL_CONFIG(name, pool, profile, graphs):
            yield
        return
    # "threaded" follows the original 8-layer grouping and original
    # forward/probe paths. Replace only the eigensolver and device transfers.
    with patch.object(bench, "cpu_eigenvectors", cuda_eigenvectors):
        with ORIGINAL_CONFIG("threaded", pool, profile, graphs):
            yield


@torch.inference_mode()
def eigensolve_smoke():
    """Time the eigensolve including CPU round-trip, with identical GPU inputs."""
    torch.set_num_threads(1)
    rng = torch.Generator().manual_seed(20261211)
    x = torch.randn(384, 40, 40, dtype=torch.float64, generator=rng).cuda()
    gram = x @ x.mT
    rank = 32
    cpu = lambda a: torch.linalg.eigh(a.cpu())[1].to(a.device)
    gpu = cuda_eigenvectors
    def projection(v):
        subspace = v[..., -rank:]
        return subspace @ subspace.mT
    cpu_out, gpu_out = cpu(gram), gpu(gram)
    error = (projection(cpu_out) - projection(gpu_out)).abs().max().item()
    timings = {"cpu": [], "cuda": []}
    methods = [("cpu", cpu), ("cuda", gpu)]
    for i in range(6):
        for name, fn in (methods if i % 2 == 0 else methods[::-1]):
            torch.cuda.synchronize()
            start = time.perf_counter()
            fn(gram)
            torch.cuda.synchronize()
            timings[name].append((time.perf_counter() - start) * 1000)
    med = {k: statistics.median(v) for k, v in timings.items()}
    print(json.dumps({"shape": list(gram.shape), "rank": rank,
                      "max_projection_error": error, "median_ms": med}, allow_nan=False), flush=True)
    if error > 1e-9:
        raise RuntimeError("synthetic rank-32 projector mismatch")


if __name__ == "__main__":
    if sys.argv[1:] == ["--gpu-smoke"]:
        eigensolve_smoke()
    else:
        with (patch.object(bench, "VARIANTS", (*bench.VARIANTS, VARIANT)),
              patch.object(bench, "variant_config", variant_config)):
            bench.main()

