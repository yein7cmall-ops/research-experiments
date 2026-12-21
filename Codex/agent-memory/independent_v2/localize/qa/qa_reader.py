"""Run the original offline Qwen reader with a separately sealed differential queue."""
import argparse
import json
from pathlib import Path
import sys
from unittest.mock import patch

QA = Path(__file__).resolve().parent
sys.path.insert(0, str(QA.parents[1]))
import bemula_reader as reader
from bemula_plan import DATA, SYSTEM, check, digest, sha


def tasks(path, plan):
    check(sha(path) == plan["queue"], "Differential queue changed")
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    check(len(rows) == len({r["sha256"] for r in rows}) == plan["new_prompts"], "Queue coverage")
    for row in rows:
        messages = row["messages"]
        check(set(row) == {"sha256", "messages"} and row["sha256"] == digest(messages),
              "Invalid prompt digest")
        check([m["role"] for m in messages] == ["system", "user"]
              and all(set(m) == {"role", "content"} and isinstance(m["content"], str)
                      for m in messages) and messages[0]["content"] == SYSTEM, "Message schema")
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, default=Path("D:/models/Qwen2.5-7B-Instruct"))
    p.add_argument("--queue", type=Path, default=DATA/"localize_queue.jsonl")
    p.add_argument("--out", type=Path, default=QA/"reader")
    p.add_argument("--plan", type=Path, default=QA/"plan.json")
    p.add_argument("--limit", type=int)
    p.add_argument("--token-lengths", action="store_true")
    a = p.parse_args()
    plan = json.loads(a.plan.read_text(encoding="utf8"))
    if plan["new_prompts"] == 0:
        tasks(a.queue, plan)
        print("All prompts already available")
    else:
        # The original reader pins two prior queues. Bind the new manifest only
        # for this call. The original offline generation and batch checks stand.
        with patch.object(reader, "queue_items", lambda path: tasks(path, plan)):
            reader.run(a)
