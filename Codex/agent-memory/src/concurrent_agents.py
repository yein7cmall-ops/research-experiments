"""Force an interleaving where a draft is generated from a pre-edit summary."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Event

from event_protocol import EventLogger
from measure_repairs import ROOT, generate_node, initial
from model_client import Qwen


def scenario(case, pool, model, log):
    project = case["target"].split("/")[0]
    source = project + "/summary"
    output = project + "/late-draft"
    log.context = {"case_id": case["case_id"]}
    store = initial(case, log)
    captured, edited = Event(), Event()

    def author():
        inputs = store.read_inputs([source])
        captured.set()
        text = generate_node(model, output, "Draft {0}", [inputs[0][1].text])
        if not edited.wait(timeout=60):
            raise TimeoutError("Editor did not commit")
        published = store.publish(output, text, "Draft {0}", inputs)
        if published or case["facts"][case["target"]] not in text:
            raise ValueError("Missing stale input or accepted obsolete write")
        if case["replacement"] is not None:
            latest = store.read_inputs([source])
            retry = generate_node(model, output, "Draft {0}", [latest[0][1].text])
            if not store.publish(output, retry, "Draft {0}", latest):
                raise RuntimeError("Fresh retry rejected")
        return text

    def editor():
        if not captured.wait(timeout=60):
            raise TimeoutError("Writer did not capture inputs")
        if case["replacement"] is None:
            store.forget(case["target"])
        else:
            store.correct(case["target"], case["replacement"], "selective")
        edited.set()

    writer = pool.submit(author)
    updater = pool.submit(editor)
    updater.result(timeout=90)
    obsolete = writer.result(timeout=180)
    expected = case["expected"].copy()
    if case["replacement"] is not None:
        expected[output] = "Draft " + expected[source]
    observed = {key: node["text"] for key, node in store.export().items()}
    if observed != expected or any(case["facts"][case["target"]] in text
                                   for text in store.retrieve(project).values()):
        raise ValueError("Unexpected post-edit state")
    log.emit("evaluation", "concurrency.verified", {"stale_text": obsolete,
             "retried": case["replacement"] is not None, "published": observed.get(output)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--model", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False, parents=True)
    cases = [json.loads(s) for s in (ROOT/"cases.jsonl").read_text(encoding="utf-8").splitlines()]
    log = EventLogger(args.output/"events.jsonl")
    model = Qwen(args.model, log)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for case in cases:
            scenario(case, pool, model, log)
            print(case["case_id"], flush=True)
    log.context = {}
    completed = [e["payload"] for e in log.events if e["event_type"] == "concurrency.verified"]
    summary = {"n": len(completed), "retries": sum(p["retried"] for p in completed),
               "obsolete_rejected": sum(e["event_type"] == "memory.publish.rejected" for e in log.events),
               "model_calls": sum(e["event_type"] == "model.call.completed" for e in log.events)}
    log.emit("benchmark", "benchmark.completed", summary)
    (args.output/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(summary)
