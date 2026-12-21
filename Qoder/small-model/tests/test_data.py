from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from data import (
    PackedMixer,
    assign_splits,
    deduplicate_records,
    normalize_text,
    stable_group_split,
    write_token_bin,
)
from tokenizer import load_tokenizer, train_tokenizer


def test_normalize_and_deduplicate():
    records = [
        {"text": "中文\r\n测试", "group_id": "a"},
        {"text": "中文\n测试", "group_id": "b"},
        {"text": "另一条", "group_id": "c"},
    ]
    result = list(deduplicate_records(records))
    assert len(result) == 2
    assert normalize_text("中文\r\n测试") == "中文\n测试"


def test_split_is_stable_and_disjoint():
    fractions = {"train": 0.98, "dev": 0.01, "holdout": 0.01}
    groups = [f"g-{i}" for i in range(1000)]
    first = [stable_group_split(g, 42, fractions) for g in groups]
    second = [stable_group_split(g, 42, fractions) for g in groups]
    assert first == second
    assert set(first) <= {"train", "dev", "holdout"}


def test_synthetic_holdout_families_are_whole_groups():
    config = {
        "seed": 42,
        "dataset": {"split_fractions": {"train": 0.98, "dev": 0.01, "holdout": 0.01}},
        "experience": {"families": 10, "holdout_families": 2},
    }
    records = [
        {"kind": "synthetic_experience", "group_id": f"family-{i:04d}", "text": f"t{i}"}
        for i in range(10)
    ]
    assigned = list(assign_splits(records, config))
    holdout = {r["group_id"] for r in assigned if r["split"] == "holdout"}
    assert holdout == {"family-0008", "family-0009"}


def test_mixer_resume_and_no_silent_repeat(tmp_path):
    config = {"training": {"sequence_length": 4}, "dataset": {"synthetic_token_fraction": 0.5}, "seed": 7}
    streams = {
        "wiki": np.arange(20, dtype=np.uint16),
        "synthetic": np.arange(100, 120, dtype=np.uint16),
    }
    mixer = PackedMixer(streams, config)
    for _ in range(3):
        mixer.next_sequence()
    state = mixer.state_dict()
    expected = [mixer.next_sequence() for _ in range(3)]
    resumed = PackedMixer(streams, config)
    resumed.load_state_dict(state)
    actual = [resumed.next_sequence() for _ in range(3)]
    assert all(np.array_equal(a, b) for a, b in zip(expected, actual))
    with pytest.raises(StopIteration):
        for _ in range(100):
            mixer.next_sequence()


def test_mixer_falls_back_when_one_source_exhausts():
    config = {"training": {"sequence_length": 4}, "dataset": {"synthetic_token_fraction": 0.9}, "seed": 7}
    streams = {
        "wiki": np.arange(40, dtype=np.uint16),
        "synthetic": np.arange(100, 108, dtype=np.uint16),
    }
    mixer = PackedMixer(streams, config)
    sequences = []
    while True:
        try:
            sequences.append(mixer.next_sequence())
        except StopIteration:
            break
    assert len(sequences) == 12
    assert mixer.offsets["synthetic"] == 8
    assert mixer.offsets["wiki"] == 40


def test_tokenizer_roundtrip_and_bin(tmp_path):
    config = {"tokenizer": {"vocab_size": 300, "min_frequency": 1}}
    texts = ["中文写作与独特见解。", "ASCII text 123", "混合 mixed 中文"] * 20
    meta = train_tokenizer(texts, config, tmp_path)
    tokenizer = load_tokenizer(tmp_path)
    assert meta["vocab_size"] == 300
    stat = write_token_bin(tmp_path / "test.bin", texts[:3], tokenizer)
    assert stat["tokens"] > 0
    arr = np.memmap(tmp_path / "test.bin", dtype=np.uint16, mode="r")
    assert len(arr) == stat["tokens"]
