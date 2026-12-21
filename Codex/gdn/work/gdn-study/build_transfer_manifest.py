"""Build a fresh, model-independent TOFU multi-record manifest.

No model output is read.  The seed and resulting manifest hash are the
prospective split lock for the v2 experiment.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "unwrite-upstream" / "scripts"))
from tofu_multi_manifest import build


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tofu", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--seed", type=int, default=20261211)
    a = p.parse_args()
    manifest = build(a.tofu, seed=a.seed)
    manifest["purpose"] = "Prospective v2 transfer split; no prior model outcomes used."
    text = json.dumps(manifest, indent=1) + "\n"
    a.output.parent.mkdir(parents=True, exist_ok=True)
    if a.output.exists():
        assert a.output.read_text(encoding="utf-8") == text, "Existing manifest differs; refusing overwrite"
    else:
        a.output.write_text(text, encoding="utf-8")
    print(json.dumps({"path": str(a.output), "sha256": hashlib.sha256(text.encode()).hexdigest(),
                      "seed": a.seed, "episodes": len(manifest["episodes"])}, indent=2))


if __name__ == "__main__":
    main()
