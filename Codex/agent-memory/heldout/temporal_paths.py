"""Answer public FactConsolidation questions from a versioned subject/relation index.

The relation grammar uses the benchmark's repeated surface forms. No answer or QA ID
is passed to the index, query planner, or path traversal.
"""
import argparse
from collections import defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
from statistics import mean
import unicodedata

from memoryagentbench_bm25 import load_rows, DATA_SHA256


RULES = [
    ("capital", "The capital of {} is {}", "capital"),
    ("citizen", "{} is a citizen of {}", "citizen citizenship nationality national country"),
    ("religion", "{} is affiliated with the religion of {}", "religion religious faith affiliation"),
    ("author", "The author of {} is {}", "writer author wrote written"),
    ("sport", "{} is associated with the sport of {}", "sport sports play plays associated"),
    ("spouse", "{} is married to {}", "spouse married wife husband partner marriage"),
    ("creator", "{} was created by {}", "creator created create"),
    ("founder", "{} was founded by {}", "founded founder established"),
    ("speaks", "{} speaks the language of {}", "language speaks speak spoken"),
    ("origin", "{} was created in the country of {}", "origin originated country birthplace created"),
    ("headquarters", "The headquarters of {} is located in the city of {}", "headquarter headquarters based located city"),
    ("developer", "{} was developed by {}", "develop developed developer"),
    ("performer", "{} was performed by {}", "performed performer perform sang singer"),
    ("birth", "{} was born in the city of {}", "born birth birthplace"),
    ("education", "The univeristy where {} was educated is {}", "university educated education studied institution school"),
    ("death", "{} died in the city of {}", "died die death pass away"),
    ("employer", "{} is employed by {}", "employ employed employer company"),
    ("producer", "The company that produced {} is {}", "company produce producer produced manufacturer"),
    ("broadcaster", "The origianl broadcaster of {} is {}", "broadcast broadcasted broadcaster network aired"),
    ("continent", "{} is located in the continent of {}", "continent"),
    ("genre", "The type of music that {} plays is {}", "genre music musical"),
    ("workplace", "{} worked in the city of {}", "worked workplace location work city"),
    ("official", "The official language of {} is {}", "official language documents"),
    ("government", "The name of the current head of the {} government is {}", "head government mayor"),
    ("written", "{} was written in the language of {}", "language written"),
    ("chair", "The chairperson of {} is {}", "chairperson chair chairman chairwoman"),
    ("ceo", "The chief executive officer of {} is {}", "ceo chief executive officer"),
    ("founded", "{} was founded in the city of {}", "founded origin city come existence"),
    ("state", "The name of the current head of state in {} is {}", "head state president ruler"),
    ("child", "{}'s child is {}", "child daughter son offspring"),
    ("coach", "The head coach of {} is {}", "coach"),
    ("position", "{} plays the position of {}", "position role"),
    ("occupation", "{} works in the field of {}", "work occupation profession job field title"),
    ("director", "The director of {} is {}", "director manager directed"),
    ("original", "The original language of {} is {}", "original language"),
    ("known", "{} is famous for {}", "famous known notable"),
]
PATTERNS = [(name, re.compile(re.escape(fmt).replace(r"\{\}", r"(.+?)") + r"\Z"))
            for name, fmt, _ in RULES]
HINTS = {name: set(hints.split()) for name, _, hints in RULES}


def normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def decode(context):
    facts = []
    for line in context.splitlines():
        match = re.fullmatch(r"(\d+)\. (.+)\.", line)
        if not match:
            continue
        for relation, pattern in PATTERNS:
            triple = pattern.fullmatch(match[2])
            if triple:
                facts.append((int(match[1]), normalize(triple[1]), relation, triple[2]))
                break
    return sorted(facts)


def candidates(graph, question):
    tokens = normalize(question).split()
    entities = set()
    for start in range(len(tokens)):
        for end in range(start+1, len(tokens)+1):
            entity = " ".join(tokens[start:end])
            if entity in graph:
                entities.add(entity)
    if not entities:
        return [], set()
    roots = sorted(entities, key=lambda text: (-len(text.split()), -len(text), text))
    root = roots[0]
    query = normalize(question).replace(root, " ").split()
    cues = {name: [i for i, word in enumerate(query) if word in hints] for name, hints in HINTS.items()}
    paths, reads = [], set()

    def walk(subject, path, seen):
        reads.add(subject)
        for relation, (serial, value) in graph.get(subject, {}).items():
            if not cues[relation]:
                continue
            chain = path + [(relation, serial, value)]
            matched = set()
            for rel, _, _ in chain:
                matched.update(cues[rel])
            score = 2.5*len(matched) - 1.1*len(chain) - 0.12*min(cues[relation])
            paths.append((score, chain))
            target = normalize(value)
            if len(chain) < 3 and target not in seen:
                walk(target, chain, seen | {target})

    walk(root, [], {root})
    paths.sort(key=lambda p: (-p[0], tuple(r[0] for r in p[1])))
    return paths, reads


def predict(graph, question):
    paths, reads = candidates(graph, question)
    if not paths:
        return {"answer": "", "path": []}, reads
    chain = paths[0][1]
    return {"answer": chain[-1][2], "path": chain}, reads


def evaluate(row):
    facts = decode(row["context"])
    questions = row["questions"]
    earliest = defaultdict(dict)
    latest = defaultdict(dict)
    for serial, subject, relation, obj in facts:
        earliest[subject].setdefault(relation, (serial, obj))
        latest[subject][relation] = (serial, obj)
    changed = {s for s in earliest if earliest[s] != latest[s]}
    output = []
    for question in questions:
        baseline, dependencies = predict(earliest, question)
        dirty = bool(dependencies.intersection(changed))
        selective = predict(latest, question)[0] if dirty else baseline
        reference = predict(latest, question)[0]
        output.append({"question": question, "earliest": baseline, "selective": selective,
                       "full": reference, "invalidated": int(dirty),
                       "same_path": int(selective == reference)})
    # Only after all predictions have been made, read the held-out answers.
    for item, answers, qid in zip(output, row["answers"], row["metadata"]["qa_pair_ids"], strict=True):
        item["source"] = row["metadata"]["source"]
        item["qa_id"] = qid
        item["hop"] = "multi" if "_mh_" in item["source"] else "single"
        valid = {normalize(a) for a in answers}
        for arm in ("earliest", "selective", "full"):
            guess = normalize(item[arm]["answer"])
            item[arm+"_exact"] = int(bool(guess) and guess in valid)
    return output, dict(parsed=len(facts), lines=len(row["context"].splitlines())-1,
                        changed_subjects=len(changed), subjects=len(latest))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_rows(args.data)
    args.output.mkdir(exist_ok=False, parents=True)
    rows = []
    summary = {"data_sha256": DATA_SHA256, "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
               "contexts": {}}
    for row in data:
        results, coverage = evaluate(row)
        rows.extend(results)
        summary["contexts"][row["metadata"]["source"]] = coverage
    if len(rows) != 800:
        raise ValueError("Missing public questions")
    fields = ["earliest_exact", "selective_exact", "full_exact", "invalidated", "same_path"]
    for category in ["all", "single", "multi"] + list(summary["contexts"]):
        group = [r for r in rows if category in ("all", r["hop"], r["source"])]
        summary[category] = {k: mean(r[k] for r in group) for k in fields}
        summary[category].update(n=len(group), unique_questions=len({r["question"] for r in group}))
    with (args.output/"paths.jsonl").open("x", encoding="utf-8") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (args.output/"metrics.csv").open("x", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=["source", "qa_id", "hop"] + fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    (args.output/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print({k: summary[k] for k in ("all", "single", "multi")})


if __name__ == "__main__":
    main()
