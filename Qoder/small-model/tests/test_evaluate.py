from __future__ import annotations

import copy
import json
import sys
import types

import pytest
import torch

import evaluate
import experience


@pytest.fixture()
def small_config() -> dict:
    return {
        "seed": 123,
        "training": {"sequence_length": 32, "loss_chunks": 2},
        "model": {"pad_token_id": 0, "eos_token_id": 2, "bos_token_id": 1},
        "evaluation": {
            "mechanism_examples": 8,
            "generation": {
                "max_new_tokens": 96,
                "num_return_sequences": 2,
                "temperature": 0.7,
                "top_p": 0.9,
                "do_sample": True,
                "max_prompt_tokens": 256,
            },
        },
        "experience": {
            "families": 9,
            "examples_per_family": 3,
            "holdout_families": 3,
            "max_steps": 4,
        },
        "state": {"mode": "baseline", "teacher_in_student_eval": False},
    }


class CharTokenizer:
    def encode(self, text: str) -> list[int]:
        return [1] + [ord(ch) % 250 for ch in text] + [2]

    def decode(self, ids: list[int]) -> str:
        return "".join(chr(i) for i in ids if i > 2)


class CaptureModel:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    def eval(self) -> None:
        pass

    def generate(self, input_ids, attention_mask, **kwargs):
        self.kwargs = kwargs
        n = kwargs["num_return_sequences"]
        new = torch.full((n, kwargs["max_new_tokens"]), 65, dtype=torch.long, device=input_ids.device)
        return torch.cat([input_ids.repeat(n, 1), new], dim=1)


class ScriptTokenizer:
    def __init__(self) -> None:
        self.script: dict[tuple[int, ...], str] = {}

    def encode(self, text: str) -> list[int]:
        return [1, 2, 3]

    def decode(self, ids: list[int]) -> str:
        return self.script.get(tuple(int(i) for i in ids), "")


class ScriptModel:
    def __init__(self, tokenizer: ScriptTokenizer, outputs: list[str]) -> None:
        self.tokenizer = tokenizer
        self.outputs = outputs
        self.calls = 0

    def eval(self) -> None:
        pass

    def generate(self, input_ids, attention_mask, **kwargs):
        raw = self.outputs[self.calls]
        self.calls += 1
        ids = [1000 + self.calls]
        self.tokenizer.script[tuple(ids)] = raw
        n = kwargs["num_return_sequences"]
        new = torch.tensor([ids] * n, dtype=torch.long, device=input_ids.device)
        return torch.cat([input_ids.repeat(n, 1), new], dim=1)


def _install_loss_stub(monkeypatch, multiplier: float = 2.0) -> list[tuple[int, bool]]:
    calls: list[tuple[int, bool]] = []

    def fake_next_token_loss(model, input_ids, labels, chunks, use_checkpoint):
        calls.append((chunks, use_checkpoint))
        valid = (labels != -100).sum()
        return valid.float() * multiplier, valid

    monkeypatch.setitem(sys.modules, "model", types.SimpleNamespace(next_token_loss=fake_next_token_loss))
    return calls


def test_synthetic_schema_determinism_and_holdout(small_config):
    records = list(experience.iter_synthetic_records(small_config))
    again = list(experience.iter_synthetic_records(small_config))
    assert records == again
    assert len(records) == 9 * 3

    task_types = set()
    train_rules = set()
    holdout_rules = set()
    train_groups = set()
    holdout_groups = set()
    for record in records:
        assert set(record) == set(experience.EXPERIENCE_FIELDS)
        assert record["kind"] == "synthetic_experience"
        assert record["provenance"]["kind"] == "program_synthetic"
        assert record["provenance"]["human_experience"] is False
        assert record["text"].startswith("情境：")
        task_types.add(record["situation"]["task_type"])
        rule = record["provenance"]["family_rule"]
        if record["split"] == "holdout":
            holdout_rules.add(rule)
            holdout_groups.add(record["group_id"])
        else:
            train_rules.add(rule)
            train_groups.add(record["group_id"])
    assert task_types == set(experience.TASK_TYPES)
    assert train_groups.isdisjoint(holdout_groups)
    assert train_rules.isdisjoint(holdout_rules)
    assert all(group.startswith("family-") and len(group) == len("family-0000") for group in train_groups | holdout_groups)

    article = experience.article_record("wiki-1", "普通文章。", split="train")
    for field in ("situation", "options", "choice", "reason", "outcome", "revision"):
        assert article[field] is None


def test_prompts_hide_answers_and_verify_is_programmatic(small_config):
    records = {r["record_id"]: r for r in experience.iter_synthetic_records(small_config)}
    prompts = experience.mechanism_prompts(small_config, "holdout", limit=6)
    assert len(prompts) == 6
    assert len({p["group_id"] for p in prompts}) == 3
    for prompt in prompts:
        assert "正确答案" not in prompt["prompt"]
        assert prompt["expected"]["option_id"] in {o["id"] for o in prompt["options"]}
        record = records[prompt["record_id"]]
        if record["revision"] is not None:
            assert record["revision"]["reason"] not in prompt["prompt"]
        correct = prompt["expected"]["option_id"]
        assert experience.verify(prompt, correct)["correct"] is True
        assert experience.verify(prompt, {"option_id": correct})["correct"] is True
        assert experience.verify(prompt, "Z")["correct"] is False

        tampered = copy.deepcopy(prompt)
        tampered["expected"] = {"option_id": "Z", "action": None}
        tampered["choice"] = {"option_id": "Z"}
        assert experience.verify(tampered, correct)["correct"] is True


def test_environment_fixed_policy_and_model_interface(small_config):
    env = experience.Environment(small_config)
    state = env.reset(family=0, example=0)
    action = experience.fixed_policy(state)
    assert action is not None
    new_state, outcome, done = env.step(state, action)
    assert done is True
    assert outcome["accepted"] is True
    assert new_state["done"] is True

    wrong = next(o["id"] for o in state["options"] if o["id"] != action)
    _, bad_outcome, _ = env.step(state, wrong)
    assert bad_outcome["accepted"] is False

    prompt = experience.mechanism_prompts(small_config, "train", limit=1)[0]
    assert experience.model_policy_interface(prompt, lambda text: "A") == "A"


def test_evaluate_loss_normalizes_by_valid_targets(monkeypatch, small_config):
    calls = _install_loss_stub(monkeypatch)
    batches = [
        {"input_ids": [[1, 2, 3]], "labels": [[1, -100, 3]], "source": "wiki"},
        {"input_ids": [[1, 2]], "labels": [[-100, -100]], "source": "wiki"},
        {"input_ids": [[1, 2, 3, 4]], "labels": [[1, 2, -100, 4]], "source": "synthetic"},
    ]
    result = evaluate.evaluate_loss(object(), None, batches, small_config, "cpu")
    assert result["overall"]["valid_targets"] == 5
    assert result["overall"]["loss"] == pytest.approx(2.0)
    assert result["by_source"]["wiki"]["valid_targets"] == 2
    assert result["by_source"]["wiki"]["loss"] == pytest.approx(2.0)
    assert result["by_source"]["synthetic"]["valid_targets"] == 3
    assert result["by_source"]["synthetic"]["loss"] == pytest.approx(2.0)
    assert calls == [(2, False)] * 3


def test_evaluate_loss_zero_valid_targets(monkeypatch, small_config):
    _install_loss_stub(monkeypatch)
    batches = [{"input_ids": [[1, 2]], "labels": [[-100, -100]], "source": "wiki"}]
    result = evaluate.evaluate_loss(object(), None, batches, small_config, "cpu")
    assert result["overall"]["valid_targets"] == 0
    assert result["overall"]["loss"] is None
    assert result["loss"] is None


def test_generate_probes_respects_length_and_sampling(small_config):
    small_config["training"]["sequence_length"] = 16
    tokenizer = CharTokenizer()
    model = CaptureModel()
    probes = evaluate.generate_probes(model, tokenizer, ["你好"], small_config, "cpu")
    assert len(probes) == 2
    assert model.kwargs["use_cache"] is True
    assert model.kwargs["do_sample"] is True
    assert model.kwargs["temperature"] == pytest.approx(0.7)
    assert model.kwargs["top_p"] == pytest.approx(0.9)
    assert model.kwargs["max_new_tokens"] == 12
    for probe in probes:
        assert len(probe["prompt_token_ids"]) + len(probe["token_ids"]) <= 16
        assert probe["sampling_config"]["max_new_tokens"] == 12
        assert probe["generated_text"] == "A" * 12
        assert "正确答案" not in probe["prompt"]


def test_generate_probes_rejects_overlong_prompt(small_config):
    small_config["evaluation"]["generation"]["max_prompt_tokens"] = 5
    with pytest.raises(ValueError):
        evaluate.generate_probes(CaptureModel(), CharTokenizer(), ["你好世界"], small_config, "cpu")


def test_parse_option_answer_conservative():
    ids = ["A", "B", "C", "D"]
    assert evaluate._parse_option_answer("A", ids) == "A"
    assert evaluate._parse_option_answer("答案：B。", ids) == "B"
    assert evaluate._parse_option_answer("（C）", ids) == "C"
    assert evaluate._parse_option_answer("我觉得A和B都可以", ids) is None
    assert evaluate._parse_option_answer("", ids) is None
    assert evaluate._parse_option_answer(None, ids) is None


def test_evaluate_mechanism_scores_independently(small_config):
    prompts = experience.mechanism_prompts(small_config, "train", limit=2)
    tokenizer = ScriptTokenizer()
    outputs = [prompts[0]["expected"]["option_id"], "我觉得A和B都可以"]
    model = ScriptModel(tokenizer, outputs)
    results = evaluate.evaluate_mechanism(model, tokenizer, prompts, small_config, "cpu")
    assert len(results) == 2
    assert results[0]["correct"] is True
    assert results[0]["parsed_answer"] == prompts[0]["expected"]["option_id"]
    assert results[1]["correct"] is False
    assert results[1]["parsed_answer"] is None
    assert results[1]["raw"] == "我觉得A和B都可以"
    assert results[0]["sampling_config"]["num_return_sequences"] == 1


def test_build_review_sheet_human_fields_null():
    probes = [{"prompt": "p", "generated_text": "aaaa", "token_ids": [1]}]
    mechanism = [{"correct": True, "task_type": "state_update", "split": "holdout"}]
    sheet = evaluate.build_review_sheet(probes, mechanism)
    for field in evaluate.HUMAN_REVIEW_FIELDS:
        assert sheet["probes"][0][field] is None
    assert sheet["review_status"] == "unreviewed"
    assert sheet["automatic_metrics"]["repetition_rate"] == pytest.approx(2 / 3)
    assert sheet["mechanism_summary"]["accuracy"] == pytest.approx(1.0)
    assert "同质化代理" in sheet["automatic_metrics"]["interpretation"]


def test_run_evaluation_json_and_same_settings(monkeypatch, small_config):
    small_config["training"]["sequence_length"] = 64
    _install_loss_stub(monkeypatch)
    prompts = experience.mechanism_prompts(small_config, "train", limit=1)
    tokenizer = ScriptTokenizer()
    model = ScriptModel(tokenizer, ["A", "A"])
    batches = [{"input_ids": [[1, 2, 3]], "labels": [[1, -100, 3]], "source": "mixed"}]
    result = evaluate.run_evaluation(
        model,
        tokenizer,
        small_config,
        "cpu",
        split="train",
        data_batches=batches,
        prompts=prompts,
    )
    json.dumps(result, ensure_ascii=False)
    assert result["split"] == "train"
    assert result["loss"]["overall"]["loss"] == pytest.approx(2.0)
    assert len(result["probes"]) == 2
    assert len(result["mechanism_results"]) == 1
    assert result["sampling_config"]["num_return_sequences"] == 2
    assert result["mechanism_results"][0]["sampling_config"]["num_return_sequences"] == 1
    for field in evaluate.HUMAN_REVIEW_FIELDS:
        assert result["review_sheet"]["probes"][0][field] is None