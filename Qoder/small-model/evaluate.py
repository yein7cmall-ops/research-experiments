"""Evaluation helpers for the Chinese GPT-2 baseline.

The caller owns data loading and JSON persistence.  This module never loads a
holdout split into training; ``data_batches`` must be supplied by the caller.
Model/tokenizer implementations are imported lazily so the module can be tested
with small CPU stubs before the other agents' files exist.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Iterable, Mapping
from typing import Any

HUMAN_REVIEW_FIELDS = (
    "author_identification",
    "reader_preference_distribution",
    "expression_quality",
)


def _generation_settings(config: Mapping[str, Any], prompt_len: int | None = None) -> dict[str, Any]:
    evaluation = config.get("evaluation", {})
    gen = evaluation.get("generation", {})
    training = config.get("training", {})
    model_cfg = config.get("model", {})
    sequence_length = int(training.get("sequence_length", 2048))
    max_prompt_tokens = int(gen.get("max_prompt_tokens", sequence_length))
    configured_max_new = int(gen.get("max_new_tokens", 96))
    settings = {
        "do_sample": bool(gen.get("do_sample", True)),
        "temperature": float(gen.get("temperature", 0.8)),
        "top_p": float(gen.get("top_p", 0.95)),
        "num_return_sequences": int(gen.get("num_return_sequences", 1)),
        "max_prompt_tokens": max_prompt_tokens,
        "sequence_length": sequence_length,
        "use_cache": True,
        "pad_token_id": model_cfg.get("pad_token_id", 0),
        "eos_token_id": model_cfg.get("eos_token_id", 2),
    }
    if prompt_len is None:
        settings["max_new_tokens"] = configured_max_new
    else:
        settings["max_new_tokens"] = max(0, min(configured_max_new, sequence_length - prompt_len))
    return settings


def _encode(tokenizer: Any, text: str) -> list[int]:
    encoded = tokenizer.encode(text)
    if hasattr(encoded, "ids"):
        return [int(x) for x in encoded.ids]
    if isinstance(encoded, Mapping):
        return [int(x) for x in encoded.get("input_ids", encoded.get("ids", []))]
    return [int(x) for x in encoded]


def _decode(tokenizer: Any, ids: list[int]) -> str:
    if hasattr(tokenizer, "decode"):
        return str(tokenizer.decode(ids))
    from tokenizer import decode  # type: ignore

    return str(decode(ids))


def _prompt_text(prompt: Any) -> str:
    if isinstance(prompt, Mapping):
        return str(prompt.get("prompt", ""))
    return str(prompt)


def _prompt_metadata(prompt: Any) -> dict[str, Any]:
    if isinstance(prompt, Mapping):
        return {
            key: prompt[key]
            for key in ("record_id", "group_id", "split", "task_type")
            if key in prompt
        }
    return {}


def _extract_sequences(output: Any) -> Any:
    import torch

    if isinstance(output, Mapping):
        output = output.get("sequences", output.get("output_ids"))
    elif hasattr(output, "sequences"):
        output = output.sequences
    elif isinstance(output, (tuple, list)):
        output = output[0]
    if not isinstance(output, torch.Tensor):
        output = torch.as_tensor(output)
    if output.dim() == 1:
        output = output.unsqueeze(0)
    return output


def generate_probes(
    model: Any,
    tokenizer: Any,
    prompts: Iterable[Any],
    config: Mapping[str, Any],
    device: Any,
) -> list[dict[str, Any]]:
    """Generate open-ended continuations with fixed config sampling settings.

    Reference answers are never inserted into the prompt.  Prompt plus generated
    continuation is capped at ``training.sequence_length``.
    """
    import torch

    if isinstance(prompts, (str, Mapping)):
        prompts = [prompts]
    device = torch.device(device)
    if hasattr(model, "eval"):
        model.eval()
    results: list[dict[str, Any]] = []
    for prompt in prompts:
        text = _prompt_text(prompt)
        prompt_ids = _encode(tokenizer, text)
        settings = _generation_settings(config, len(prompt_ids))
        if len(prompt_ids) > settings["max_prompt_tokens"]:
            raise ValueError(
                f"prompt has {len(prompt_ids)} tokens, exceeding max_prompt_tokens={settings['max_prompt_tokens']}"
            )
        if settings["max_new_tokens"] <= 0:
            raise ValueError("prompt leaves no room for generation within sequence_length")
        input_ids = torch.tensor([prompt_ids], dtype=torch.long, device=device)
        attention_mask = torch.ones_like(input_ids)
        kwargs = {
            "max_new_tokens": settings["max_new_tokens"],
            "num_return_sequences": settings["num_return_sequences"],
            "do_sample": settings["do_sample"],
            "temperature": settings["temperature"],
            "top_p": settings["top_p"],
            "use_cache": True,
            "pad_token_id": settings["pad_token_id"],
            "eos_token_id": settings["eos_token_id"],
        }
        with torch.inference_mode():
            output = model.generate(input_ids=input_ids, attention_mask=attention_mask, **kwargs)
        sequences = _extract_sequences(output)
        metadata = _prompt_metadata(prompt)
        for index in range(settings["num_return_sequences"]):
            seq = sequences[index] if index < sequences.shape[0] else sequences[-1]
            seq_ids = [int(x) for x in seq.tolist()]
            if len(seq_ids) >= len(prompt_ids) and seq_ids[: len(prompt_ids)] == prompt_ids:
                generated_ids = seq_ids[len(prompt_ids) :]
            else:
                generated_ids = seq_ids
            generated_ids = generated_ids[: settings["max_new_tokens"]]
            allowed = settings["sequence_length"] - len(prompt_ids)
            generated_ids = generated_ids[:allowed]
            results.append(
                {
                    **metadata,
                    "prompt": text,
                    "prompt_token_ids": prompt_ids,
                    "generated_text": _decode(tokenizer, generated_ids),
                    "token_ids": generated_ids,
                    "sampling_config": settings,
                    "sequence_index": index,
                }
            )
    return results


def _as_tensor(value: Any, device: Any) -> Any:
    import torch

    if isinstance(value, torch.Tensor):
        return value.to(device)
    return torch.as_tensor(value, dtype=torch.long, device=device)


def _unpack_batch(batch: Any) -> tuple[Any, Any, str]:
    if isinstance(batch, Mapping):
        input_ids = batch["input_ids"]
        labels = batch.get("labels", input_ids)
        source = str(batch.get("source", batch.get("origin", "unknown")))
        return input_ids, labels, source
    if isinstance(batch, (tuple, list)):
        if len(batch) == 2:
            return batch[0], batch[1], "unknown"
        if len(batch) >= 3:
            return batch[0], batch[1], str(batch[2])
    raise ValueError("batch must be a mapping with input_ids/labels/source or a tuple")


def _loss_entry(total: dict[str, Any]) -> dict[str, Any]:
    valid = int(total["valid_targets"])
    return {
        "loss": (float(total["sum_loss"]) / valid) if valid > 0 else None,
        "sum_loss": float(total["sum_loss"]),
        "valid_targets": valid,
        "batches": int(total["batches"]),
    }


def evaluate_loss(
    model: Any,
    tokenizer: Any,
    data_batches: Iterable[Any],
    config: Mapping[str, Any],
    device: Any,
) -> dict[str, Any]:
    """Return per-source and overall loss normalized by valid target count."""
    import torch
    from model import next_token_loss  # type: ignore

    device = torch.device(device)
    if hasattr(model, "eval"):
        model.eval()
    chunks = int(config.get("training", {}).get("loss_chunks", 1))
    totals: dict[str, dict[str, Any]] = {}
    overall = {"sum_loss": 0.0, "valid_targets": 0, "batches": 0}
    with torch.inference_mode():
        for batch in data_batches:
            input_ids, labels, source = _unpack_batch(batch)
            input_ids = _as_tensor(input_ids, device)
            labels = _as_tensor(labels, device)
            sum_loss, valid_count = next_token_loss(model, input_ids, labels, chunks, False)
            sum_loss_value = float(sum_loss.item() if isinstance(sum_loss, torch.Tensor) else sum_loss)
            valid_value = int(valid_count.item() if isinstance(valid_count, torch.Tensor) else valid_count)
            entry = totals.setdefault(source, {"sum_loss": 0.0, "valid_targets": 0, "batches": 0})
            entry["sum_loss"] += sum_loss_value
            entry["valid_targets"] += valid_value
            entry["batches"] += 1
            overall["sum_loss"] += sum_loss_value
            overall["valid_targets"] += valid_value
            overall["batches"] += 1
    overall_entry = _loss_entry(overall)
    return {
        "overall": overall_entry,
        "by_source": {source: _loss_entry(total) for source, total in totals.items()},
        "loss": overall_entry["loss"],
        "valid_targets": overall_entry["valid_targets"],
    }


def _parse_option_answer(raw: str | None, option_ids: Iterable[str]) -> str | None:
    """Conservative option-letter parser; ambiguous text returns None."""
    if raw is None:
        return None
    ids = {str(x).upper() for x in option_ids}
    text = str(raw).strip()
    if not text:
        return None
    upper = text.upper()
    if upper in ids:
        return upper
    bracketed = re.fullmatch(r"[\s\"'【\[（(]*([A-Za-z])[\s\"'】\]）).。!！,，;；]*", upper)
    if bracketed and bracketed.group(1) in ids:
        return bracketed.group(1)
    prefixed = re.fullmatch(
        r"\s*(?:最终答案|修正后选择|答案|选择|应选|选)\s*(?:是|为)?\s*[:：]?\s*([A-Za-z])\s*[。.!！,，;；\s]*",
        upper,
    )
    if prefixed and prefixed.group(1) in ids:
        return prefixed.group(1)
    return None


def evaluate_mechanism(
    model: Any,
    tokenizer: Any,
    prompts: Iterable[Any],
    config: Mapping[str, Any],
    device: Any,
) -> list[dict[str, Any]]:
    """Let the student answer independently, then score with the program verifier."""
    from experience import verify  # type: ignore

    if isinstance(prompts, (str, Mapping)):
        prompts = [prompts]
    mech_config = copy.deepcopy(dict(config))
    mech_config.setdefault("evaluation", {}).setdefault("generation", {})["num_return_sequences"] = 1
    results: list[dict[str, Any]] = []
    for prompt in prompts:
        probes = generate_probes(model, tokenizer, [prompt], mech_config, device)
        raw = probes[0]["generated_text"] if probes else ""
        if isinstance(prompt, Mapping):
            option_ids = [o["id"] for o in prompt.get("options", [])]
            metadata = _prompt_metadata(prompt)
        else:
            option_ids = []
            metadata = {}
        parsed = _parse_option_answer(raw, option_ids)
        verdict = verify(prompt, parsed)
        results.append(
            {
                **metadata,
                "prompt": _prompt_text(prompt),
                "raw": raw,
                "generated_text": raw,
                "parsed_answer": parsed,
                "correct": bool(verdict["correct"]),
                "constraint_satisfied": bool(verdict["constraint_satisfied"]),
                "expected": verdict["expected"],
                "details": verdict["details"],
                "sampling_config": probes[0]["sampling_config"] if probes else _generation_settings(mech_config),
            }
        )
    return results


def _repetition_rate(texts: list[str]) -> float | None:
    rates: list[float] = []
    for text in texts:
        compact = re.sub(r"\s+", "", text)
        if len(compact) < 2:
            continue
        bigrams = [compact[i : i + 2] for i in range(len(compact) - 1)]
        total = len(bigrams)
        repeated = total - len(set(bigrams))
        rates.append(repeated / total)
    if not rates:
        return None
    return sum(rates) / len(rates)


def _mechanism_summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(results)
    correct = sum(1 for r in results if r.get("correct"))
    satisfied = sum(1 for r in results if r.get("constraint_satisfied"))
    by_task: dict[str, dict[str, int]] = {}
    by_split: dict[str, dict[str, int]] = {}
    for result in results:
        task = str(result.get("task_type", "unknown"))
        split = str(result.get("split", "unknown"))
        for bucket, key in ((by_task, task), (by_split, split)):
            entry = bucket.setdefault(key, {"total": 0, "correct": 0})
            entry["total"] += 1
            entry["correct"] += int(bool(result.get("correct")))
    return {
        "total": total,
        "correct": correct,
        "accuracy": (correct / total) if total else None,
        "constraint_satisfied": satisfied,
        "by_task_type": by_task,
        "by_split": by_split,
    }


def build_review_sheet(probes: list[dict[str, Any]], mechanism_results: list[dict[str, Any]]) -> dict[str, Any]:
    """Preserve raw outputs and leave human judgment fields null until reviewed.

    The automatic repetition rate is only a homogeneity proxy; it is not a
    measure of personal charm or literary quality.
    """
    reviewed_probes: list[dict[str, Any]] = []
    texts: list[str] = []
    for probe in probes:
        item = copy.deepcopy(probe)
        for field in HUMAN_REVIEW_FIELDS:
            item.setdefault(field, None)
        reviewed_probes.append(item)
        texts.append(str(item.get("generated_text", "")))
    return {
        "probes": reviewed_probes,
        "mechanism_results": copy.deepcopy(mechanism_results),
        "mechanism_summary": _mechanism_summary(mechanism_results),
        "human_review_fields": list(HUMAN_REVIEW_FIELDS),
        "review_status": "unreviewed",
        "automatic_metrics": {
            "repetition_rate": _repetition_rate(texts),
            "repetition_rate_definition": "mean within-text repeated character-bigram ratio",
            "interpretation": "仅作为同质化代理，不用于判断个人魅力或文采",
        },
    }


def run_evaluation(
    model: Any,
    tokenizer: Any,
    config: Mapping[str, Any],
    device: Any,
    split: str,
    data_batches: Iterable[Any] | None = None,
    prompts: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Run loss/probe/mechanism evaluation and return a JSON-serializable dict.

    The caller is responsible for saving JSON.  Initial and final runs should
    pass the same prompts and the same config sampling settings.
    """
    from experience import mechanism_prompts  # type: ignore

    if prompts is None:
        limit = config.get("evaluation", {}).get("mechanism_examples")
        prompts = mechanism_prompts(config, split, limit=limit)
    prompts = list(prompts)
    loss = evaluate_loss(model, tokenizer, data_batches, config, device) if data_batches is not None else None
    probes = generate_probes(model, tokenizer, prompts, config, device)
    mechanism_results = evaluate_mechanism(model, tokenizer, prompts, config, device)
    review_sheet = build_review_sheet(probes, mechanism_results)
    result: dict[str, Any] = {
        "schema_version": 1,
        "split": split,
        "seed": config.get("seed"),
        "state": copy.deepcopy(config.get("state", {})),
        "sampling_config": _generation_settings(config),
        "loss": loss,
        "probes": probes,
        "mechanism_results": mechanism_results,
        "review_sheet": review_sheet,
    }
    try:
        from model import count_parameters  # type: ignore

        result["parameter_count"] = int(count_parameters(model))
    except Exception:
        pass
    return result