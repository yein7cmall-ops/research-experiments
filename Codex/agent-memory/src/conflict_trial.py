"""Ordered two-process stale checkpoints and controlled bad template outputs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from event_protocol import EventLogger
from measure_repairs import ROOT, initial
from semantic_memory import Store


def commit(db, case):
    store = Store.load_main(db, EventLogger())
    if case["replacement"] is None:
        store.forget(case["target"])
    else:
        store.correct(case["target"], case["replacement"], "selective")
    store.save_main(db)
    print(os.getpid())


def run_case(case, log):
    target = case["target"]
    log.context = {"case_id": case["case_id"]}
    with TemporaryDirectory() as folder:
        db = Path(folder)/"store.sqlite"
        store = initial(case, log)
        store.save_main(db)
        stale = Store.load_main(db, log)
        stale.correct(target, "temporary", "selective")
        stale.correct(target, case["facts"][target], "selective")
        winner = subprocess.run([sys.executable, "-B", __file__, "--commit", str(db)],
                                input=json.dumps(case), capture_output=True, text=True, timeout=30)
        if winner.returncode:
            raise RuntimeError(winner.stderr)
        try:
            stale.save_main(db)
        except ValueError as exc:
            if str(exc) != "Checkpoint changed since load or save":
                raise
        else:
            raise RuntimeError("Stale checkpoint overwrote another process")
        restored = Store.load_main(db, log)
        state = {k: v["text"] for k, v in restored.export().items()}
        if state != case["expected"]:
            raise RuntimeError("Durable state mismatch")
        log.emit("evaluation", "checkpoint.conflict.rejected", {
            "stale_pid": os.getpid(), "winner_pid": int(winner.stdout),
            "stale_version": stale.export()[target]["version"], "state": state})

    if case["replacement"] is None:
        return
    before = store.export()
    for key, record in case["derived"].items():
        if record["text"] == case["expected"][key]:
            continue
        def inject(name, template, inputs):
            return record["text"] if name == key else template.format(*inputs)
        history = store.history.copy()
        try:
            store.correct(target, case["replacement"], "selective", generate=inject)
        except ValueError as exc:
            if str(exc) != "Structured output differs from its declared inputs":
                raise
        else:
            raise RuntimeError("Stale generated text accepted")
        if store.export() != before or history != store.history:
            raise RuntimeError("Failed edit partly published")
        log.emit("evaluation", "injection.rejected", {"key": key, "injected": record["text"],
                                                       "unchanged": True})
    store.correct(target, case["replacement"], "selective")
    if store.export() != restored.export():
        raise RuntimeError("Retry differs from successful commit")
    log.emit("evaluation", "retry.verified", {"state_exact": True})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--commit", type=Path)
    mode.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.commit:
        commit(args.commit, json.load(sys.stdin))
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        log = EventLogger(args.output/"events.jsonl")
        for line in (ROOT/"cases.jsonl").read_text(encoding="utf-8").splitlines():
            run_case(json.loads(line), log)
        counts = {kind: sum(e["event_type"] == kind for e in log.events)
                  for kind in ("checkpoint.conflict.rejected", "injection.rejected", "retry.verified")}
        log.context = {}
        log.emit("benchmark", "benchmark.completed", counts)
        (args.output/"summary.json").write_text(json.dumps(counts, indent=2), encoding="utf-8")
        print(counts)
