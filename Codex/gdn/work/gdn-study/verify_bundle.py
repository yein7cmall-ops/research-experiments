"""Check locked outputs and their correspondence to the paper tables without rerunning CUDA."""
import json
import sys
from pathlib import Path

import other_summaries
import summarize
import summarize_sketch


def main(root):
    raw = root / "raw"
    derived = root / "reports"
    read = summarize_sketch.read
    eq = lambda obj, file: json.loads(json.dumps(obj)) == json.loads((derived / file).read_text(encoding="utf-8"))
    a = read(raw / "test-frozen-v1.jsonl") + read(raw / "test-frozen-v1-continuation.jsonl")
    b = read(raw / "sketch-online-frozen.jsonl")
    transfer = read(raw / "sketch-tofu-transfer.jsonl")
    assert eq(summarize.summarize(a), "gdn340m_holdout_summary.json")
    assert eq(summarize_sketch.online(b), "gdn340m_online_sketch_summary.json")
    assert eq(summarize_sketch.transfer(transfer), "gdn340m_transfer_summary.json")
    diag = {
        "tofu": other_summaries.tofu(read(raw / "tofu-check.jsonl")),
        "sketch": other_summaries.sketch(read(raw / "sketch-exploratory.jsonl")),
    }
    assert eq(diag, "gdn340m_external_exploratory.json")
    print("Verified all four recorded summary JSON files.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
