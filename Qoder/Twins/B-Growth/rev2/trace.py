"""Read-only provenance capture for the B-Growth board.

This script talks only to the verified COM13 BGRW2 board. It never fabricates
responses and never substitutes a simulator when the board is unavailable.
"""
from pathlib import Path
import json
import struct
import time
from link import hardware, sample, RESET, status

R = Path(__file__).resolve().parent


def birth(data):
    if data[0] != 0x1D:
        raise ValueError("invalid cell evidence opcode")
    return {
        "meta": data[10:14].hex(),
        "stimulus": data[8:10].hex(),
        "observation": int.from_bytes(data[6:8], "little"),
        "parent": data[5] & 31,
        "distance": data[4] & 31,
        "reason": data[3],
        "conflict_witness": data[2],
        "cell": data[1] & 31,
    }


def edge(data):
    if data[0] != 0x1E:
        raise ValueError("invalid synapse evidence opcode")
    packed = int.from_bytes(data[3:5], "little") & 0x3FF
    transient = packed & 31
    stable = (packed >> 5) & 31
    signed = lambda value: value - 32 if value & 16 else value
    return {
        "meta": data[8:12].hex(),
        "observation": int.from_bytes(data[6:8], "little"),
        "reason": data[5],
        "packed_weight": packed,
        "transient": signed(transient),
        "stable": signed(stable),
        "effective": signed(transient) + signed(stable),
        "address": int.from_bytes(data[1:3], "little") & 0x3FF,
    }


def propagation(data):
    if data[0] != 0x1F:
        raise ValueError("invalid propagation evidence opcode")
    return {
        "parent_mask": data[9:13].hex(),
        "stimulus": data[5:9].hex(),
        "count": int.from_bytes(data[3:5], "little"),
        "last_wave": data[2],
        "cell": data[1] & 31,
    }


def main():
    patterns = [0x000F, 0x00F0, 0x0F00, 0xF000]
    with hardware() as (call, _log):
        call(24, RESET)
        call(*sample(patterns[0], True, (1, 1, 1, 1)))
        for pattern in patterns[1:]:
            call(*sample(pattern, True))
        for _ in range(4):
            call(*sample(patterns[0], True))
            call(*sample(patterns[1]))
            call(*sample(patterns[1], True))
            call(*sample(patterns[2]))
        info = status(call(19))
        cells = info["cells"]
        cells_evidence = [birth(call(29, i)) for i in range(cells)]
        edges = [edge(call(30, i * 32 + j)) for i, j in ((0, 1), (1, 0), (1, 2))]
        call(25, 1)
        paths = [propagation(call(31, i)) for i in range(cells)]

    result = {
        "source": "BGRW2 COM13 physical board",
        "status": info,
        "cells": cells_evidence,
        "synapses": edges,
        "propagation": paths,
    }
    if not any(item["observation"] for item in cells_evidence):
        raise AssertionError("board returned no recruitment provenance")
    if not any(item["count"] for item in paths):
        raise AssertionError("board returned no propagation provenance")
    out = R / ("trace_" + str(time.time_ns()) + ".json")
    out.write_text(json.dumps(result, indent=2), encoding="utf8")
    print(out)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
