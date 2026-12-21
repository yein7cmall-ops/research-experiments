"""Crash-safe checkpointing for the RSI baseline.

Design
------
* Checkpoints are plain ``torch.save`` dicts (tensors / primitives only) and
  are always re-loaded with ``weights_only=True`` before being published, so
  every published file is guaranteed loadable under the safe unpickler.
* Files are written to a same-directory temp file, fsynced, verified, then
  published with ``os.replace`` (atomic on the same volume). The index
  ``checkpoint_index.json`` is updated atomically afterwards.
* Retention: logical roles ``last`` / ``prev`` / ``best``. The caller marks a
  best checkpoint via ``state["is_best"] = True``. Files outside the keep set
  (and beyond ``max_bytes``) are deleted. ``last`` and ``best`` are never
  dropped by the byte budget; ``prev`` is dropped first.
* Loading verifies the recorded sha256, falls back from a corrupt/missing
  ``last`` to ``prev`` (then ``best``), and REFUSES to resume when the saved
  fingerprints differ from the current ones. It never silently returns
  "start from scratch".

State dict convention (produced by the caller at optimizer-step boundaries,
never mid-step; no gradients are stored)::

    {
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "data_state": <plain dict>,
        "rng": capture_rng_state(),
        "elapsed_seconds": float,
        "input_tokens": int,
        "target_tokens": int,
        "optimizer_steps": int,      # "step" is accepted as an alias
        "fingerprints": {"config_sha256": ..., "data_sha256": ...,
                         "tokenizer_sha256": ..., "code_sha256": ...},
        "is_best": bool,             # optional, marks best
        ...                          # any other weights_only-safe entries
    }
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import torch

__all__ = [
    "capture_rng_state",
    "restore_rng_state",
    "save_checkpoint",
    "load_checkpoint",
    "atomic_write_json",
    "restore_training_state",
    "INDEX_NAME",
]

INDEX_NAME = "checkpoint_index.json"
DEFAULT_KEEP = ("last", "prev", "best")
DEFAULT_MAX_BYTES = 8 * 1024**3  # 8 GiB


# ---------------------------------------------------------------------------
# RNG capture / restore (everything is weights_only-safe: primitives + tensors)
# ---------------------------------------------------------------------------

def capture_rng_state() -> dict:
    """Snapshot python, numpy, torch CPU and (if available) all CUDA RNGs."""
    np_state = np.random.get_state()
    state: dict[str, Any] = {
        "version": 1,
        "python": random.getstate(),
        # numpy's raw state contains an ndarray; store it as plain lists so
        # torch.load(weights_only=True) can always restore it.
        "numpy": {
            "bit_generator": str(np_state[0]),
            "keys": np_state[1].tolist(),
            "pos": int(np_state[2]),
            "has_gauss": int(np_state[3]),
            "cached_gauss": float(np_state[4]),
        },
        "torch_cpu": torch.get_rng_state(),
        "cuda": None,
    }
    if torch.cuda.is_available():
        state["cuda"] = torch.cuda.get_rng_state_all()
    return state


def restore_rng_state(state: dict) -> None:
    """Restore RNGs captured by :func:`capture_rng_state`."""
    if state.get("python") is not None:
        random.setstate(state["python"])
    np_state = state.get("numpy")
    if np_state is not None:
        np.random.set_state(
            (
                np_state["bit_generator"],
                np.asarray(np_state["keys"], dtype=np.uint32),
                int(np_state["pos"]),
                int(np_state["has_gauss"]),
                float(np_state["cached_gauss"]),
            )
        )
    if state.get("torch_cpu") is not None:
        torch.set_rng_state(state["torch_cpu"])
    cuda_states = state.get("cuda")
    if cuda_states is not None and torch.cuda.is_available():
        for index, rng in enumerate(cuda_states):
            if index < torch.cuda.device_count():
                torch.cuda.set_rng_state(rng, device=index)


# ---------------------------------------------------------------------------
# Atomic JSON + hashing helpers
# ---------------------------------------------------------------------------

def atomic_write_json(path: str | Path, data: Any) -> None:
    """Write JSON atomically: same-dir temp file, fsync, os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp_json_", suffix=".json")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _read_index(run_dir: Path) -> dict:
    path = run_dir / INDEX_NAME
    if not path.exists():
        return {"version": 1, "last": None, "prev": None, "best": None, "checkpoints": []}
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _state_step(state: dict) -> int:
    return int(state.get("optimizer_steps", state.get("step", 0)))


# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------

def save_checkpoint(
    run_dir: str | Path,
    state: dict,
    config: dict,
    keep: Sequence[str] | None = DEFAULT_KEEP,
    max_bytes: int | None = DEFAULT_MAX_BYTES,
) -> Path:
    """Save ``state`` atomically, verify it, update the index, prune old files.

    Returns the path of the published checkpoint. On any failure the temp
    file is removed and the previous last/index remain untouched. ``keep``
    and ``max_bytes`` default to the config's ``checkpoints`` section when
    passed as ``None``.
    """
    if not isinstance(state, dict):
        raise TypeError(f"state must be a dict, got {type(state).__name__}")
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    if keep is None:
        keep = tuple(config.get("checkpoints", {}).get("retain", DEFAULT_KEEP))
    if max_bytes is None:
        max_bytes = int(config.get("checkpoints", {}).get("max_bytes", DEFAULT_MAX_BYTES))
    keep = tuple(keep)
    max_bytes = int(max_bytes)

    step = _state_step(state)
    target_tokens = int(state.get("target_tokens", 0))
    elapsed_seconds = float(state.get("elapsed_seconds", 0.0))
    is_best = bool(state.get("is_best", False))
    filename = f"step_{step:09d}.pt"
    final_path = run_dir / filename

    index = _read_index(run_dir)
    entries = {entry["filename"]: entry for entry in index.get("checkpoints", [])}
    old_last = index.get("last")
    old_prev = index.get("prev")
    old_best = index.get("best")

    # Write to a same-volume temp file, fsync, hash, verify, then publish.
    fd, tmp_name = tempfile.mkstemp(dir=run_dir, prefix=".tmp_ckpt_", suffix=".pt.tmp")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with open(tmp_path, "wb") as handle:
            torch.save(state, handle)
            handle.flush()
            os.fsync(handle.fileno())
        sha256 = _sha256_file(tmp_path)
        verified = torch.load(tmp_path, map_location="cpu", weights_only=True)
        if not isinstance(verified, dict):
            raise ValueError("checkpoint state must be a dict")
        del verified
        os.replace(tmp_path, final_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise

    # Update logical roles.
    new_last = filename
    new_prev = old_last if (old_last and old_last != filename) else old_prev
    new_best = filename if is_best else old_best
    if new_best is not None and not (run_dir / new_best).exists():
        new_best = None
    if "prev" not in keep:
        new_prev = None
    if "best" not in keep:
        new_best = None

    protected = {new_last}
    if new_prev:
        protected.add(new_prev)
    if new_best:
        protected.add(new_best)

    def size_of(name: str) -> int:
        path = run_dir / name
        return path.stat().st_size if path.exists() else 0

    # Byte budget: drop oldest droppable (prev) first; never drop last/best.
    total = sum(size_of(name) for name in protected)
    while total > max_bytes:
        droppable = sorted(
            protected - {new_last, new_best},
            key=lambda name: entries.get(name, {}).get("step", 0),
        )
        if not droppable:
            break
        victim = droppable[0]
        protected.discard(victim)
        if victim == new_prev:
            new_prev = None
        total -= size_of(victim)

    # Prune every checkpoint file outside the protected set (incl. orphans).
    for path in run_dir.glob("*.pt"):
        if path.name not in protected:
            path.unlink(missing_ok=True)

    now = datetime.now(timezone.utc).isoformat()
    entries[filename] = {
        "filename": filename,
        "sha256": sha256,
        "step": step,
        "target_tokens": target_tokens,
        "elapsed_seconds": elapsed_seconds,
        "created_at": now,
        "is_best": filename == new_best,
        "bytes": size_of(filename),
    }
    kept_entries = []
    for name in sorted(protected, key=lambda n: entries.get(n, {}).get("step", 0)):
        entry = dict(entries.get(name, {"filename": name}))
        entry["is_best"] = name == new_best
        kept_entries.append(entry)
    new_index = {
        "version": 1,
        "project": config.get("project"),
        "schema_version": config.get("schema_version"),
        "updated_at": now,
        "last": new_last if "last" in keep else None,
        "prev": new_prev,
        "best": new_best,
        "checkpoints": kept_entries,
    }
    atomic_write_json(run_dir / INDEX_NAME, new_index)
    return final_path


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------

def load_checkpoint(
    run_dir: str | Path,
    fingerprints: dict | None,
    prefer: str = "last",
) -> tuple[dict, dict]:
    """Load a checkpoint, returning ``(state, metadata)``.

    ``metadata`` contains the index entry (filename/sha256/step/target_tokens/
    elapsed_seconds/created_at/is_best) plus ``file`` (filename), ``path``
    (absolute path) and ``role`` (which logical slot was used).

    Order: ``prefer='last'`` tries last -> prev -> best; corrupt, truncated
    (sha256 mismatch) or missing files fall through to the next candidate.
    A fingerprint mismatch raises ``ValueError`` immediately (no fallback,
    no silent fresh start). If nothing usable exists, raises ``RuntimeError``
    (or ``FileNotFoundError`` when there is no index at all).

    ``fingerprints=None`` skips the fingerprint check (inspection only).
    States are loaded with ``weights_only=True`` onto CPU; the caller moves
    tensors to the training device.
    """
    run_dir = Path(run_dir)
    index_path = run_dir / INDEX_NAME
    if not index_path.exists():
        raise FileNotFoundError(
            f"No checkpoint index at {index_path}; refusing to silently start from scratch."
        )
    try:
        with open(index_path, "r", encoding="utf-8") as handle:
            index = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"Corrupt checkpoint index {index_path}: {exc}") from exc

    orders = {
        "last": ("last", "prev", "best"),
        "prev": ("prev", "last", "best"),
        "best": ("best", "last", "prev"),
    }
    if prefer not in orders:
        raise ValueError(f"prefer must be one of {sorted(orders)}, got {prefer!r}")
    entries = {entry["filename"]: entry for entry in index.get("checkpoints", [])}

    errors: list[str] = []
    tried: set[str] = set()
    for role in orders[prefer]:
        filename = index.get(role)
        if not filename or filename in tried:
            continue
        tried.add(filename)
        path = run_dir / filename
        entry = entries.get(filename, {})
        if not path.exists():
            errors.append(f"{role}={filename}: file missing")
            continue
        expected_sha = entry.get("sha256")
        if expected_sha and _sha256_file(path) != expected_sha:
            errors.append(f"{role}={filename}: sha256 mismatch")
            continue
        try:
            state = torch.load(path, map_location="cpu", weights_only=True)
        except Exception as exc:  # corrupt pickle / truncated file / unsafe globals
            errors.append(f"{role}={filename}: load failed ({type(exc).__name__}: {exc})")
            continue
        if not isinstance(state, dict):
            errors.append(f"{role}={filename}: state is not a dict")
            continue
        if fingerprints is not None and state.get("fingerprints") != fingerprints:
            raise ValueError(
                f"Fingerprint mismatch in {filename}: refusing to resume. "
                f"saved={state.get('fingerprints')!r} current={fingerprints!r}"
            )
        metadata = dict(entry)
        metadata.update({"file": filename, "filename": filename, "path": str(path), "role": role})
        return state, metadata

    raise RuntimeError(
        f"No usable checkpoint in {run_dir} (prefer={prefer}): " + "; ".join(errors)
    )


def restore_training_state(state: dict, model: torch.nn.Module, optimizer: Any = None) -> dict:
    """Restore model/optimizer/RNG from a loaded state; return counters/data.

    Returns ``{"data_state", "step", "target_tokens", "elapsed_seconds"}`` for
    the caller to reinstate. The caller owns the data pipeline state.
    """
    model.load_state_dict(state["model"])
    if optimizer is not None and state.get("optimizer") is not None:
        optimizer.load_state_dict(state["optimizer"])
    if state.get("rng") is not None:
        restore_rng_state(state["rng"])
    return {
        "data_state": state.get("data_state"),
        "step": _state_step(state),
        "target_tokens": int(state.get("target_tokens", 0)),
        "elapsed_seconds": float(state.get("elapsed_seconds", 0.0)),
    }