"""Exercise the actual Triton kernels, on CPU with TRITON_INTERPRET=1 or CUDA."""

import argparse
import json
import os
from pathlib import Path

import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if args.device == "cpu":
        os.environ["TRITON_INTERPRET"] = "1"
    import torch
    from astra_exponent_checkpoint import TILE, _measure, _pack, _unpack, Frame

    rng = np.random.default_rng(260906872)
    def words(exps):
        sign = rng.integers(0, 2, size=len(exps), dtype=np.uint16)
        mant = rng.integers(0, 128, size=len(exps), dtype=np.uint16)
        return (sign << 15) | (exps.astype(np.uint16) << 7) | mant

    # Decode every 16-bit representation, including NaN payloads and signed
    # zeros. Forcing individual tiles to every width covers threshold edges.
    all_words = np.arange(65536, dtype=np.uint16)
    different = []
    for extent in [0, 1, 3, 4, 15, 16, 63, 64, 255]:
        lo = (255 - extent) // 2
        exps = rng.integers(lo, lo + extent + 1, size=TILE, dtype=np.uint16)
        exps[[0, 1]] = [lo, lo + extent]
        different.append(words(exps))
    cases = {
        "all_bf16_words_sorted": all_words,
        "all_bf16_words_permuted": rng.permutation(all_words),
        "all_tile_widths": np.concatenate(different),
        "last_one": np.concatenate(different)[: TILE * 8 + 1],
        "last_seven": np.concatenate(different)[: TILE * 8 + 7],
        "single_negative_zero": np.array([0x8000], dtype=np.uint16),
        "clustered_exponents": words(np.clip(rng.normal(117, 2, 32781).round(), 0, 255)),
    }
    results = []
    for name, array in cases.items():
        src = torch.from_numpy(array).to(args.device)
        n = len(array)
        blocks = (n + TILE - 1) // TILE
        sizes = torch.zeros(blocks + 1, dtype=torch.int32, device=args.device)
        _measure[(blocks,)](src, sizes, n, TILE, num_warps=4)
        offsets = sizes.cumsum(0, dtype=torch.int32)
        encoded = torch.empty(int(offsets[-1]), dtype=torch.uint8, device=args.device)
        _pack[(blocks,)](src, offsets, encoded, n, TILE, num_warps=4)
        decoded = torch.empty_like(src)
        _unpack[(blocks,)](offsets, encoded, decoded, n, TILE, num_warps=4)
        assert torch.equal(src, decoded), name
        expected_sizes = []
        for start in range(0, n, TILE):
            exps = (array[start:start + TILE] >> 7) & 255
            spread = int(exps.max()) - int(exps.min())
            planes = sum(spread > threshold for threshold in (0, 3, 15, 63))
            expected_sizes.append(1 + TILE + TILE // 4 * planes)
        assert expected_sizes == sizes[1:].cpu().tolist()
        used = min(encoded.nbytes + offsets.nbytes, src.nbytes)
        if args.device == "cuda":
            frame = Frame.pack(src)
            assert frame.nbytes == used and torch.equal(src, frame.unpack())
        results.append({"case": name, "word_count": n, "raw_bytes": src.nbytes,
                        "encoded_bytes_with_index_and_raw_fallback": used,
                        "all_16bit_patterns_match": True})
    report = {"device": args.device, "triton_interpreter": args.device == "cpu",
              "all_pass": True, "cases": results}
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report), flush=True)


if __name__ == "__main__":
    main()
