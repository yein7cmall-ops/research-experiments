"""Independent post-hoc evidence checks. Labels are read only after predictions are frozen."""
import argparse
import json
from pathlib import Path

from event_protocol import load_events
from read_public import messages, normalized
from retrieval import load_data, paired_ci


def check(path, data):
    by_id = {q["question_id"]: q for q in data}
    events = load_events(path / "longmemeval_s/events.jsonl")
    rerank = load_events(path / "rerank/events.jsonl")
    assert events[-1]["event_type"] == rerank[-1]["event_type"] == "benchmark.completed"
    evidence = {}
    for event in events + rerank:
        if event["event_type"] != "memory.retrieval":
            continue
        hit = event["payload"]
        key = hit["strategy"], hit["question_id"]
        assert key not in evidence
        evidence[key] = hit
        q = by_id[key[1]]
        assert len(set(hit["indices"])) == 10
        gold = set(q["answer_session_ids"])
        top5 = {q["haystack_session_ids"][i] for i in hit["indices"][:5]}
        assert hit["metrics"]["all@5"] == int(gold.issubset(top5))
    assert len(evidence) == 470 * 4
    diagnostics = {}
    paired = []
    for folder, reader, strategy, label in [
            ("qwen_updates", "excerpt", "fusion", "excerpt"),
            ("qwen_user_history", "user_history", "fusion", "user_history"),
            ("qwen_rerank", "user_history", "rerank", "rerank")]:
        trace = load_events(path / folder / "events.jsonl")
        assert trace[-1]["event_type"] == "benchmark.completed"
        predictions = [json.loads(s) for s in (path / folder / "predictions.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(predictions) == 72
        assert [p["question_id"] for p in predictions] == [
            q["question_id"] for q in data if q["question_type"] == "knowledge-update"
            and not q["question_id"].endswith("_abs")]
        details = []
        for row in predictions:
            qid = row["question_id"]
            q = by_id[qid]
            prompt = messages(q, evidence[strategy, qid], reader)[-1]["content"]
            turns = [t["content"] for session in q["haystack_sessions"] for t in session
                     if t.get("has_answer") and t["role"] == "user"]
            details.append(dict(question_id=qid, labeled_user_turns=len(turns),
                                full_turns_in_prompt=sum(t in prompt for t in turns),
                                exact=int(normalized(q["answer"]) == normalized(row["hypothesis"])),
                                abstain=int(normalized(row["hypothesis"]) == "unknown")))
        exact = [r["exact"] for r in details]
        paired.append(exact)
        assert sum(exact) == trace[-1]["payload"]["matches"]
        diagnostics[label] = dict(exact=sum(exact), unknown=sum(r["abstain"] for r in details),
                                   all_labeled_user_turns_present=sum(0 < r["labeled_user_turns"] ==
                                   r["full_turns_in_prompt"] for r in details),
                                   eligible=sum(r["labeled_user_turns"] > 0 for r in details))
        (path / folder / "coverage.json").write_text(json.dumps(details, indent=2), encoding="utf-8")
    diagnostics["paired_exact_delta_95ci"] = paired_ci([b-a for a, b in zip(paired[0], paired[1])])
    diagnostics["rerank_exact_delta_95ci"] = paired_ci([b-a for a, b in zip(paired[1], paired[2])])
    office = load_events(path / "office_qwen/events.jsonl")
    assert sum(e["event_type"] == "model.call.completed" for e in office) == 64
    assert sum(e["event_type"] == "trial.completed" for e in office) == 32
    assert not any(e["event_type"].endswith(".failed") for e in office)
    (path / "diagnostics.json").write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")
    print(diagnostics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    check(args.results, load_data(args.data))
