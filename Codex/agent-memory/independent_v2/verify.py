"""Replay the local scores without loading a model, using a temporary prompt queue."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / "work" / "independent_v2"


def run(*args):
    print("Checking", *map(str, args), flush=True)
    subprocess.run([sys.executable, "-B", *args], cwd=HERE, check=True)


def compare(fresh, published, names):
    for name in names:
        if (fresh / name).read_bytes() != (published / name).read_bytes():
            raise ValueError(f"Recomputed artifact differs: {published / name}")


def main(data, core_only):
    os.environ.update(CUDA_VISIBLE_DEVICES="-1", HF_HUB_OFFLINE="1", PYTHONUTF8="1",
                      OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    run("fetch.py", "--data", data, "--verify")
    run("-m", "unittest", "test_support_cut")
    run("meme_eval.py", "--data", data, "--verify")
    run("meme_stress.py", "--data", data, "--verify")
    with tempfile.TemporaryDirectory(dir=data, prefix="replay-") as tmp:
        root = Path(tmp)
        for key in ("dialogues", "questions", "profiles"):
            filename = f"bemula_data_full_{key}.jsonl"
            shutil.copyfile(data / filename, root / filename)
        run("bemula_plan.py", "--data", root, "--out", root / "evaluation",
            "--queue", root / "queue.jsonl")
        compare(root / "evaluation", HERE / "evaluation", ("actions.jsonl", "views.jsonl", "plan.json"))
        run("bemula_minimal.py", "--data", root, "--out", root / "minimal")
        compare(root / "minimal", HERE / "minimal",
                ("actions.jsonl", "views.jsonl", "source_counts.jsonl", "summary.json"))
        for scorer in ("bemula_score.py", "bemula_minimal_score.py"):
            run(scorer, "--data", root, "--verify")
            if not core_only:
                run(scorer, "--data", root, "--verify", "--model")
        if not core_only:
            run("text_eval.py", "--data", root, "--verify")
    print("PASS", "core only" if core_only else "including cached Qwen and BGE results")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--core-only", action="store_true",
                        help="Skip both the Qwen logs and the BGE retrieval comparison.")
    args = parser.parse_args()
    main(args.data.resolve(), args.core_only)
