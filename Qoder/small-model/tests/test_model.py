"""CPU FP32 tests for model.py: construction, tying, optimizer, schedule, chunked loss."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
import torch
import torch.nn.functional as F
from transformers import GPT2LMHeadModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from model import (  # noqa: E402
    build_model,
    count_parameters,
    learning_rate,
    load_config,
    make_optimizer,
    next_token_loss,
)


def small_config() -> dict:
    return {
        "project": "test-small",
        "seed": 1234,
        "model": {
            "vocab_size": 64,
            "n_positions": 32,
            "n_embd": 16,
            "n_layer": 2,
            "n_head": 2,
            "n_inner": 32,
            "activation_function": "gelu",
            "resid_pdrop": 0.0,
            "embd_pdrop": 0.0,
            "attn_pdrop": 0.0,
            "layer_norm_epsilon": 1e-5,
            "initializer_range": 0.02,
            "tie_word_embeddings": True,
            "bos_token_id": 1,
            "eos_token_id": 2,
            "pad_token_id": 0,
            "attn_implementation": "sdpa",
        },
        "training": {
            "learning_rate": 3e-4,
            "min_learning_rate": 3e-5,
            "warmup_target_tokens": 1000,
            "schedule_horizon_target_tokens": 10000,
            "weight_decay": 0.1,
            "beta1": 0.9,
            "beta2": 0.95,
            "loss_chunks": 8,
        },
    }


@pytest.fixture()
def config() -> dict:
    return small_config()


@pytest.fixture()
def model(config) -> GPT2LMHeadModel:
    return build_model(config, device="cpu", seed=42)


# ---------------------------------------------------------------------------
# build_model / load_config
# ---------------------------------------------------------------------------

def test_build_model_random_init_tying_and_specials(config):
    model = build_model(config, device="cpu", seed=7)
    assert isinstance(model, GPT2LMHeadModel)
    assert model.lm_head.weight is model.transformer.wte.weight
    assert model.config.bos_token_id == 1
    assert model.config.eos_token_id == 2
    assert model.config.pad_token_id == 0
    assert model.config.tie_word_embeddings is True
    assert model.config._attn_implementation == "sdpa"
    assert model.config.vocab_size == 64
    for param in model.parameters():
        assert param.device.type == "cpu"
        assert param.dtype == torch.float32


def test_build_model_seed_reproducible(config):
    a = build_model(config, device="cpu", seed=123)
    b = build_model(config, device="cpu", seed=123)
    c = build_model(config, device="cpu", seed=124)
    for (name_a, pa), (name_b, pb) in zip(a.named_parameters(), b.named_parameters()):
        assert name_a == name_b
        assert torch.equal(pa, pb), name_a
    assert any(
        not torch.equal(pa, pc)
        for pa, pc in zip(a.parameters(), c.parameters())
    )


@pytest.mark.parametrize(
    "mutation",
    [
        {"bos_token_id": -1},
        {"eos_token_id": 64},
        {"pad_token_id": "0"},
        {"bos_token_id": 2},  # collides with eos
        {"pad_token_id": True},
    ],
)
def test_build_model_rejects_bad_special_tokens(config, mutation):
    config["model"].update(mutation)
    with pytest.raises(ValueError):
        build_model(config, device="cpu", seed=0)


def test_load_config_real_file():
    path = ROOT / "config.json"
    if not path.exists():
        pytest.skip("main agent has not created config.json yet")
    config = load_config(path)
    assert isinstance(config, dict)
    assert config["model"]["vocab_size"] == config["tokenizer"]["vocab_size"]
    lr = learning_rate(config["training"]["warmup_target_tokens"], config)
    assert lr == pytest.approx(config["training"]["learning_rate"])
    lr_end = learning_rate(config["training"]["schedule_horizon_target_tokens"], config)
    assert lr_end == pytest.approx(config["training"]["min_learning_rate"])


# ---------------------------------------------------------------------------
# count_parameters
# ---------------------------------------------------------------------------

def test_count_parameters_unique(config, model):
    v = config["model"]["vocab_size"]
    h = config["model"]["n_embd"]
    p = config["model"]["n_positions"]
    layers = config["model"]["n_layer"]
    inner = config["model"]["n_inner"]
    per_layer = (
        2 * h  # ln_1 weight+bias
        + (h * 3 * h + 3 * h)  # attn c_attn
        + (h * h + h)  # attn c_proj
        + 2 * h  # ln_2
        + (h * inner + inner)  # mlp c_fc
        + (inner * h + h)  # mlp c_proj
    )
    expected = v * h + p * h + layers * per_layer + 2 * h  # ln_f; lm_head tied
    assert count_parameters(model) == expected

    unique = {id(param): param for param in model.parameters()}
    assert count_parameters(model) == sum(param.numel() for param in unique.values())
    duplicated = sum(tensor.numel() for tensor in model.state_dict().values())
    assert duplicated - count_parameters(model) == v * h  # exactly one tied copy


# ---------------------------------------------------------------------------
# make_optimizer
# ---------------------------------------------------------------------------

def test_optimizer_groups_unique_and_shared_once(config, model):
    optimizer = make_optimizer(model, config)
    assert isinstance(optimizer, torch.optim.AdamW)
    assert len(optimizer.param_groups) == 2

    all_ids = [id(param) for group in optimizer.param_groups for param in group["params"]]
    assert len(all_ids) == len(set(all_ids)), "shared weight entered optimizer twice"
    trainable = {id(param) for param in model.parameters() if param.requires_grad}
    assert set(all_ids) == trainable

    wte_id = id(model.transformer.wte.weight)
    assert all_ids.count(wte_id) == 1

    decay_group, no_decay_group = optimizer.param_groups
    assert decay_group["weight_decay"] == pytest.approx(0.1)
    assert no_decay_group["weight_decay"] == 0.0
    assert decay_group["lr"] == pytest.approx(3e-4)
    assert no_decay_group["lr"] == pytest.approx(3e-4)
    assert decay_group["betas"] == (0.9, 0.95)

    names = {id(param): name for name, param in model.named_parameters()}
    for param in decay_group["params"]:
        name = names[id(param)]
        assert param.dim() >= 2
        assert not name.endswith("bias")
        assert "norm" not in name.lower()
        assert not any(part.startswith("ln") for part in name.lower().split("."))
    for param in no_decay_group["params"]:
        name = names[id(param)]
        assert param.dim() < 2 or name.endswith("bias") or "ln" in name.lower()
    # embeddings are 2D non-norm -> decay; norms/biases -> no_decay
    assert wte_id in {id(param) for param in decay_group["params"]}
    assert id(model.transformer.h[0].ln_1.weight) in {id(param) for param in no_decay_group["params"]}
    # CPU model must not use fused kernels even on a CUDA-enabled machine.
    assert decay_group["fused"] is False
    assert no_decay_group["fused"] is False


# ---------------------------------------------------------------------------
# learning_rate
# ---------------------------------------------------------------------------

def test_learning_rate_boundaries(config):
    lr, min_lr = 3e-4, 3e-5
    assert learning_rate(0, config) == 0.0
    assert learning_rate(-100, config) == 0.0
    assert learning_rate(500, config) == pytest.approx(lr / 2)
    assert learning_rate(999, config) == pytest.approx(lr * 0.999)
    assert learning_rate(1000, config) == pytest.approx(lr)
    assert learning_rate(10000, config) == pytest.approx(min_lr)
    assert learning_rate(10001, config) == pytest.approx(min_lr)
    assert learning_rate(10**9, config) == pytest.approx(min_lr)
    midpoint = learning_rate(5500, config)
    assert midpoint == pytest.approx(min_lr + 0.5 * (lr - min_lr))


def test_learning_rate_monotone(config):
    values = [learning_rate(x, config) for x in range(0, 20001, 100)]
    warmup_end = 1000 // 100
    for a, b in zip(values[:warmup_end], values[1 : warmup_end + 1]):
        assert b >= a
    for a, b in zip(values[warmup_end:], values[warmup_end + 1 :]):
        assert b <= a
    assert all(v >= 3e-5 - 1e-12 for v in values[1:])


def test_learning_rate_degenerate_schedule(config):
    config["training"]["warmup_target_tokens"] = 0
    assert learning_rate(0, config) == 0.0
    assert learning_rate(1, config) <= 3e-4
    assert learning_rate(10000, config) == pytest.approx(3e-5)
    config["training"]["schedule_horizon_target_tokens"] = 0
    assert learning_rate(1, config) == pytest.approx(3e-5)


# ---------------------------------------------------------------------------
# next_token_loss: chunked vs full equivalence (values AND gradients)
# ---------------------------------------------------------------------------

def _make_batch(vocab_size: int, batch: int = 3, seq: int = 11):
    torch.manual_seed(0)
    input_ids = torch.randint(0, vocab_size, (batch, seq))
    labels = input_ids.clone()
    labels[0, 3] = -100
    if batch > 1:
        labels[1, 5:9] = -100
    if batch > 2:
        labels[2, 0] = -100  # first label column is dropped by the shift anyway
    return input_ids, labels


@pytest.mark.parametrize("chunks", [2, 3, 8, 16])
def test_chunked_loss_and_grads_match_full(config, chunks):
    input_ids, labels = _make_batch(config["model"]["vocab_size"])
    model_full = build_model(config, device="cpu", seed=42)
    model_chunk = build_model(config, device="cpu", seed=42)

    loss_full, valid_full = next_token_loss(model_full, input_ids, labels, chunks=1, use_checkpoint=False)
    loss_chunk, valid_chunk = next_token_loss(model_chunk, input_ids, labels, chunks=chunks, use_checkpoint=True)

    expected_valid = int((labels[:, 1:] != -100).sum())
    assert valid_full == expected_valid
    assert valid_chunk == expected_valid
    torch.testing.assert_close(loss_chunk, loss_full, rtol=1e-5, atol=1e-6)

    loss_full.backward()
    loss_chunk.backward()
    grads_full = dict(model_full.named_parameters())
    grads_chunk = dict(model_chunk.named_parameters())
    assert grads_full.keys() == grads_chunk.keys()
    for name in grads_full:
        ga, gb = grads_full[name].grad, grads_chunk[name].grad
        assert ga is not None and gb is not None, name
        torch.testing.assert_close(ga, gb, rtol=1e-4, atol=1e-6, msg=lambda m: f"{name}: {m}")


def test_no_checkpoint_chunked_matches_full(config):
    input_ids, labels = _make_batch(config["model"]["vocab_size"])
    model_a = build_model(config, device="cpu", seed=42)
    model_b = build_model(config, device="cpu", seed=42)
    loss_a, valid_a = next_token_loss(model_a, input_ids, labels, chunks=1, use_checkpoint=False)
    loss_b, valid_b = next_token_loss(model_b, input_ids, labels, chunks=8, use_checkpoint=False)
    assert valid_a == valid_b
    torch.testing.assert_close(loss_a, loss_b, rtol=1e-6, atol=1e-6)


def test_labels_default_to_input_ids(config, model):
    input_ids, _ = _make_batch(config["model"]["vocab_size"])
    loss_default, valid_default = next_token_loss(model, input_ids, chunks=4)
    loss_explicit, valid_explicit = next_token_loss(model, input_ids, input_ids, chunks=1, use_checkpoint=False)
    assert valid_default == valid_explicit == int(input_ids[:, 1:].numel())
    torch.testing.assert_close(loss_default, loss_explicit, rtol=1e-6, atol=1e-6)


# ---------------------------------------------------------------------------
# shift correctness
# ---------------------------------------------------------------------------

def test_shift_single_position_matches_manual(config, model):
    input_ids, _ = _make_batch(config["model"]["vocab_size"])
    t = 4  # hidden position t predicts label position t+1
    labels = torch.full_like(input_ids, -100)
    labels[:, t + 1] = input_ids[:, t + 1]
    loss, valid = next_token_loss(model, input_ids, labels, chunks=8, use_checkpoint=True)
    assert valid == input_ids.size(0)

    with torch.no_grad():
        hidden = model.transformer(input_ids, use_cache=False).last_hidden_state
        logits = model.lm_head(hidden[:, t]).float()
    expected = F.cross_entropy(logits, labels[:, t + 1], reduction="sum")
    torch.testing.assert_close(loss, expected, rtol=1e-5, atol=1e-6)


def test_shift_ignores_first_label_and_last_input(config):
    input_ids, labels = _make_batch(config["model"]["vocab_size"])
    model_a = build_model(config, device="cpu", seed=42)
    model_b = build_model(config, device="cpu", seed=42)
    loss_a, valid_a = next_token_loss(model_a, input_ids, labels, chunks=4)

    labels_b = labels.clone()
    labels_b[:, 0] = torch.where(labels_b[:, 0] == -100, 5, -100)  # first label column unused
    ids_b = input_ids.clone()
    ids_b[:, -1] = (ids_b[:, -1] + 1) % config["model"]["vocab_size"]  # last input position unused
    loss_b, valid_b = next_token_loss(model_b, ids_b, labels_b, chunks=4)
    assert valid_a == valid_b
    torch.testing.assert_close(loss_a, loss_b, rtol=1e-6, atol=1e-6)


# ---------------------------------------------------------------------------
# padding / ignore / empty targets
# ---------------------------------------------------------------------------

def test_padding_ignore_valid_count(config, model):
    input_ids, _ = _make_batch(config["model"]["vocab_size"])
    labels = input_ids.clone()
    labels[:, 6:] = -100  # tail padding
    labels[0, :] = -100  # fully ignored row
    loss, valid = next_token_loss(model, input_ids, labels, chunks=8)
    assert valid == int((labels[:, 1:] != -100).sum())
    assert valid == 2 * 5  # rows 1,2 contribute positions 1..5
    assert loss.item() > 0
    loss.backward()
    assert model.transformer.wte.weight.grad is not None


@pytest.mark.parametrize("chunks,use_checkpoint", [(8, True), (1, False), (3, True)])
def test_all_ignored_returns_connected_zero(config, chunks, use_checkpoint):
    model = build_model(config, device="cpu", seed=42)
    input_ids, _ = _make_batch(config["model"]["vocab_size"])
    labels = torch.full_like(input_ids, -100)
    loss, valid = next_token_loss(model, input_ids, labels, chunks=chunks, use_checkpoint=use_checkpoint)
    assert valid == 0
    assert loss.item() == 0.0
    assert loss.requires_grad
    loss.backward()  # must not raise
    for param in model.parameters():
        assert param.grad is None or torch.count_nonzero(param.grad) == 0


def test_single_token_sequence(config, model):
    input_ids = torch.randint(0, config["model"]["vocab_size"], (2, 1))
    loss, valid = next_token_loss(model, input_ids, chunks=8, use_checkpoint=True)
    assert valid == 0
    assert loss.item() == 0.0
    assert loss.requires_grad
    loss.backward()


def test_no_grad_chunked_matches_full(config):
    input_ids, labels = _make_batch(config["model"]["vocab_size"])
    model_a = build_model(config, device="cpu", seed=42)
    model_b = build_model(config, device="cpu", seed=42)
    with torch.no_grad():
        loss_full, valid_full = next_token_loss(model_a, input_ids, labels, chunks=1, use_checkpoint=False)
        loss_chunk, valid_chunk = next_token_loss(model_b, input_ids, labels, chunks=8, use_checkpoint=True)
    assert not loss_chunk.requires_grad
    assert valid_full == valid_chunk
    torch.testing.assert_close(loss_chunk, loss_full, rtol=1e-6, atol=1e-6)


def test_bad_shapes_rejected(config, model):
    with pytest.raises(ValueError):
        next_token_loss(model, torch.randint(0, 64, (5,)))
    with pytest.raises(ValueError):
        next_token_loss(model, torch.randint(0, 64, (2, 5)), torch.randint(0, 64, (2, 6)))


# ---------------------------------------------------------------------------
# default forward / generate stay intact for evaluate.py
# ---------------------------------------------------------------------------

def test_default_forward_and_generate(config, model):
    input_ids, _ = _make_batch(config["model"]["vocab_size"], batch=2, seq=6)
    out = model(input_ids, labels=input_ids)
    assert out.logits.shape == (2, 6, config["model"]["vocab_size"])
    assert torch.isfinite(out.loss)
    generated = model.generate(input_ids, max_new_tokens=2, do_sample=False, pad_token_id=0)
    assert generated.shape == (2, 8)