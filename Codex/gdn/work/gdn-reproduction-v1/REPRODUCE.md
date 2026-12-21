# Reproduce the fixed-budget GDN-340M study

The `raw/` directory holds measured outcomes, not input data. No model snapshot, user data, downloaded TOFU text, or upstream code is redistributed. `protocol/` contains the original decision rules. Re-running on another CUDA/kernel stack may change numerical and timing results.

## 1. Recompute the tables from recorded outputs (no GPU)

From the extracted directory, in a Python environment with NumPy:

```text
python -B analysis/summarize.py raw/test-frozen-v1.jsonl raw/test-frozen-v1-continuation.jsonl
python -B analysis/other_summaries.py raw/tofu-check.jsonl raw/sketch-exploratory.jsonl
python -B analysis/summarize_sketch.py online raw/sketch-online-frozen.jsonl
python -B analysis/summarize_sketch.py transfer raw/sketch-tofu-transfer.jsonl
python -B analysis/coverage.py
python -B analysis/analyze_geometry.py raw/sketch-online-frozen.jsonl
python -B analysis/verify_bundle.py .
```

Each script writes JSON to stdout. The first and third scripts validate the locked sample sizes. Timestamp-dependent values are GPU timing samples already recorded in the raw files.

## 2. Prepare a rerun

See `protocol/reproduction.json` for the exact model checksum and tested dependency versions. Use a CUDA-enabled Python environment with PyTorch, NumPy, Flash Linear Attention plus its `fla-core`, Transformers, Tokenizers and Hugging Face Hub installed. The original Windows run used Triton-Windows; on Linux the supported Triton build may differ. Pin the Upstream Unwrite code, and add *its `unwrite/` subdirectory* to `PYTHONPATH`; the study only uses `leaves` and `rebuild` from `evaluate_linear_attention_step0`. Do not replace the study files with the upstream runners.

```text
git clone https://github.com/yihao-qiao/Unwrite.git upstream
git -C upstream checkout 7690c408844eb132aae460dfd0c65280f2156b21
hf download m-a-p/340M-20B-GatedDeltaNet-pure-baseline --revision 14661a98768e1f5d5493ff7b18f2d6809717a4c8 --local-dir model
hf download locuslab/TOFU forget10_perturbed.json retain_perturbed.json --repo-type dataset --revision 324592d84ae4f482ac7249b9285c2ecdb53e3a68 --local-dir tofu
```

If using an older Hub CLI, use its `huggingface-cli download` equivalent. For the recorded Windows configuration when Triton is installed into a separate dependency directory, `CUDA_HOME` refers to its bundled `triton/backends/nvidia`, and `CC` refers to `triton/runtime/tcc/tcc.exe`. Configure those before the first kernel launch. Set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` after obtaining the model. Verify the weight checksum if the loader is compatible but the model path is uncertain. Both public-QA runners verify the input hashes against the pinned manifest before inference.

## 3. Run with fresh output filenames

```text
python -B code/gdn_bounded_study.py --model model --split test --episodes 18 --all-pairs --output rerun-a.jsonl
python -B code/gdn_sketch_screen.py --model model --output rerun-exploratory.jsonl
python -B code/gdn_sketch_online.py --model model --smoke --output smoke-unused.jsonl
python -B code/gdn_sketch_online.py --model model --output rerun-b.jsonl
python -B code/gdn_tofu_screen.py --model model --tofu tofu --manifest upstream/runs/tofu_multi/manifest.json --output rerun-tofu.jsonl
python -B code/gdn_sketch_transfer.py --model model --tofu tofu --manifest upstream/runs/tofu_multi/manifest.json --output rerun-transfer.jsonl
```

The output files are created exclusively; choose fresh names rather than overwriting any official results. A can be summarized from one complete rerun file or multiple disjoint sequential segments. The optional fast-checkpoint numerical guard only affects timing; the gold reference is always segmented replay. Models and datasets remain under their original licenses.
