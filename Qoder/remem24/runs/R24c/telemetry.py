"""Read-only GPU telemetry. Public API: stop = start(path, get_state); stop()."""

import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

__all__ = ["start"]
_MISSING = "missing"
_FIELDS = ("util_pct", "vram_used_mib", "vram_total_mib")
_INTERVAL = 10
_WINDOW = 60


def _value(raw, default_unit):
    # amd-smi emits both "12 %" and {"value": 12, "unit": "%"}.
    unit = default_unit
    if isinstance(raw, dict):
        unit = raw.get("unit") or unit
        raw = raw.get("value")
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-zA-Z%]*)\s*", str(raw))
    if not match:
        return _MISSING
    number = float(match[1])
    unit = (match[2] or str(unit)).lower()
    if default_unit == "%":
        return number if unit == "%" and number <= 100 else _MISSING
    # AMD SMI labels its binary memory sizes MB/GB on some versions.
    factor = {"b": 1 / 2**20, "bytes": 1 / 2**20, "mib": 1, "mb": 1,
              "gib": 1024, "gb": 1024}.get(unit)
    if factor is None or not math.isfinite(number * factor):
        return _MISSING
    return number * factor


def _gpu(source, index, util=None, used=None, total=None, unit="mib"):
    return {"source": source, "id": str(index), "util_pct": _value(util, "%"),
            "vram_used_mib": _value(used, unit), "vram_total_mib": _value(total, unit)}


def _command(name, *args):
    exe = shutil.which(name)
    if not exe and name in ("rocm-smi", "amd-smi"):
        exe = shutil.which(name, path="/opt/rocm/bin")
    if not exe:
        raise FileNotFoundError(name)
    return subprocess.run(
        [exe, *args], check=True, timeout=2, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
        errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    ).stdout


def _nvidia():
    data = _command("nvidia-smi", "--query-gpu=index,utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits")
    return [_gpu("nvidia-smi", *row) for row in csv.reader(data.splitlines(), skipinitialspace=True)
            if len(row) == 4 and row[0].isdigit()]


def _rocm():
    data = json.loads(_command("rocm-smi", "--showuse", "--showmeminfo", "vram", "--json"))
    return [_gpu("rocm-smi", card, info.get("GPU use (%)"),
                 info.get("VRAM Total Used Memory (B)"), info.get("VRAM Total Memory (B)"), "b")
            for card, info in data.items() if re.fullmatch(r"card\d+", card)]


def _amd():
    data = json.loads(_command("amd-smi", "metric", "--json"))
    if isinstance(data, dict):
        data = data.get("gpu_data", data.get("gpus", [data]))
    cards = []
    for info in data:
        if not isinstance(info, dict) or "gpu" not in info:
            continue
        usage = info.get("usage") or {}
        mem = info.get("mem_usage") or info.get("memory_usage") or {}
        cards.append(_gpu("amd-smi", info["gpu"], usage.get("gfx_activity"),
                          mem.get("used_vram", mem.get("vram_used")),
                          mem.get("total_vram", mem.get("vram_total"))))
    return cards


def _sysfs():
    def read(path):
        try:
            return path.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            return None

    cards = []
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        if not card.name[4:].isdigit():  # Exclude display connectors.
            continue
        device = card / "device"
        values = [read(device / name) for name in
                  ("gpu_busy_percent", "mem_info_vram_used", "mem_info_vram_total")]
        if any(v is not None for v in values):
            cards.append(_gpu("sysfs", card.name, *values, unit="b"))
    return cards


def _read_once():
    readers = (_nvidia,) if os.name == "nt" else (_sysfs, _amd, _rocm, _nvidia)
    best, best_score = [], ()
    for reader in readers:
        try:
            cards = reader()
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError, csv.Error):
            continue
        if not cards:
            continue
        # Prefer actual utilization, then VRAM. Never join unrelated device indices.
        score = tuple(sum(c[key] != _MISSING for c in cards) for key in _FIELDS)
        if score > best_score:
            best, best_score = cards, score
        if min(score) == len(cards):
            break
    return best or [_gpu(_MISSING, _MISSING)]


def _averages(samples):
    groups = {}
    for sample in samples:
        for card in sample:
            groups.setdefault((card["source"], card["id"]), []).append(card)
    result = []
    for (source, index), cards in groups.items():
        avg = {"source": source, "id": index, "valid_counts": {}}
        for key in _FIELDS:
            values = [card[key] for card in cards if card[key] != _MISSING]
            avg["valid_counts"][key] = len(values)
            avg[key] = sum(values) / len(values) if values else _MISSING
        result.append(avg)
    return result


def start(path, get_state):
    """Append UTF-8 JSONL immediately and every 10 s; return an idempotent stop().

    Each sample and completed avg_1m window carries ts_utc, state and gpus.
    get_state() runs on the daemon thread and should promptly return a JSON dict.
    Averages exclude missing values independently; stop does not emit a partial minute.
    """
    stopped = threading.Event()
    log = open(path, "a", encoding="utf-8", newline="\n", buffering=1)

    def run():
        with log:
            origin = deadline = time.monotonic()
            window = 0
            samples = []
            while not stopped.wait(max(0, deadline - time.monotonic())):
                elapsed = time.monotonic() - origin
                ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                try:
                    state = get_state()
                    if not isinstance(state, dict):
                        state = _MISSING
                except Exception:
                    state = _MISSING
                record = {"ts_utc": ts, "state": state}
                current = int(elapsed // _WINDOW)
                if current != window:
                    record_avg = dict(record, kind="avg_1m", sample_count=len(samples),
                                      gpus=_averages(samples))
                    log.write(json.dumps(record_avg, ensure_ascii=False) + "\n")
                    window, samples = current, []
                cards = _read_once()
                samples.append(cards)
                record.update(kind="sample", gpus=cards)
                log.write(json.dumps(record, ensure_ascii=False) + "\n")
                # Anchor to monotonic time; skip missed ticks instead of replaying them.
                tick = int((time.monotonic() - origin) // _INTERVAL) + 1
                deadline = origin + tick * _INTERVAL

    worker = threading.Thread(target=run, name="gpu-telemetry", daemon=True)
    try:
        worker.start()
    except Exception:
        log.close()
        raise

    def stop():
        stopped.set()
        if threading.current_thread() is not worker:
            worker.join()

    return stop
