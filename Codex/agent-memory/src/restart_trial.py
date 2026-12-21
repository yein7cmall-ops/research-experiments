"""Run a writer, terminate it, roll the VM back and recover in a fresh reader."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from cube_runtime import Cube, Local
from event_protocol import EventLogger
from measure_repairs import ROOT, initial
from semantic_memory import Store


def child(phase, folder):
    state = json.loads((folder/"input.json").read_text(encoding="utf-8"))
    log = EventLogger()
    database = folder/"authority.sqlite"
    if phase == "writer":
        store = Store(log)
        store.restore(state["snapshot"])
        store.save_main(database)
        if state["replacement"] is None:
            store.forget(state["target"])
        else:
            store.correct(state["target"], state["replacement"], "selective")
        store.save_main(database)
        reason = None
    else:
        store = Store.load_main(database, log)
        try:
            store.restore(state["snapshot"])
        except ValueError as exc:
            reason = str(exc)
        else:
            raise RuntimeError("Stale snapshot accepted")
    print(json.dumps({"pid": os.getpid(), "state": store.export(), "rejection": reason}))


def invoke(phase, folder, snapshot, case):
    data = {"snapshot": snapshot, "target": case["target"], "replacement": case["replacement"]}
    (folder/"input.json").write_text(json.dumps(data), encoding="utf-8")
    process = subprocess.run([sys.executable, "-B", __file__, "--phase", phase, "--folder", str(folder)],
                             capture_output=True, text=True, timeout=45)
    if process.returncode:
        raise RuntimeError(process.stderr)
    return json.loads(process.stdout)


def run(args):
    cases = [json.loads(line) for line in (ROOT/"cases.jsonl").read_text(encoding="utf-8").splitlines()]
    args.output.mkdir(parents=True, exist_ok=False)
    log = EventLogger(args.output/"events.jsonl")
    runtime = Cube if args.runtime == "cube" else Local
    rows = []
    for case in cases[args.start:args.start+args.count]:
        log.context = {"case_id": case["case_id"], "runtime": args.runtime}
        with TemporaryDirectory() as tmp, runtime(log) as box:
            folder = Path(tmp)
            original = json.loads(json.dumps(initial(case, log).export()))
            box.write("state", original)
            box.checkpoint()
            restored = box.read("state")
            if restored != original:
                raise RuntimeError("Pause/resume mismatch")
            writer = invoke("writer", folder, restored, case)
            box.write("state", writer["state"])
            if box.read("state") != writer["state"]:
                raise RuntimeError("Edit did not reach guest")
            box.rollback()
            stale = box.read("state")
            if stale != original or stale == writer["state"]:
                raise RuntimeError("Rollback did not recover the stale state")
            reader = invoke("reader", folder, stale, case)
            if reader["state"] != writer["state"]:
                raise RuntimeError("Cold recovery changed content or provenance")
            box.write("state", reader["state"])
            after = box.read("state")
            if after != reader["state"] or {k: v["text"] for k, v in after.items()} != case["expected"]:
                raise RuntimeError("Post-restart readback mismatch")
            result = dict(case_id=case["case_id"], writer_pid=writer["pid"], reader_pid=reader["pid"],
                          rejected=reader["rejection"], state_exact=True,
                          digest=hashlib.sha256(json.dumps(after, sort_keys=True).encode()).hexdigest())
            rows.append(result)
            log.emit("evaluation", "restart.verified", result)
        print(case["case_id"], flush=True)
    if not rows or len(rows) != args.count:
        raise ValueError("Case slice incomplete")
    log.context = {}
    log.emit("benchmark", "benchmark.completed", {"n": len(rows)})
    (args.output/"summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("writer", "reader"))
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--runtime", choices=("cube", "local"), default="local")
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--count", type=int, default=24)
    args = parser.parse_args()
    if args.phase:
        child(args.phase, args.folder)
    else:
        if not args.output or not 0 <= args.start < args.start + args.count <= 24:
            parser.error("Specify a valid edit range and a new output directory")
        run(args)
