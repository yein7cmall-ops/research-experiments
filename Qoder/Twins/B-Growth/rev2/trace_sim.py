"""Simulation check for the B-Growth provenance readouts.

This is only a deterministic RTL check. The physical evidence capture remains
in trace.py and refuses to run without the verified COM13 board.
"""
from pathlib import Path
from link import packet, RESET, sample, decode, need

patterns = [0x000F, 0x00F0, 0x0F00, 0xF000]
commands = [(24, RESET)]
commands += [sample(x, True) for x in patterns]
for _ in range(3):
    commands += [sample(patterns[0], True), sample(patterns[1])]
    commands += [sample(patterns[1], True), sample(patterns[2])]
commands += [(19, 0), (29, 0), (30, 1), (25, 1)]
commands += [(31, i) for i in range(4)]

requests = [packet(op, i, arg) for i, (op, arg) in enumerate(commands)]
Path("wire.in").write_text("\n".join(x[::-1].hex() for x in requests) + "\n")

lines = [line for line in Path("wire.log").read_text().splitlines() if line.startswith("RX ")]
need(len(lines) == len(requests), "wrong provenance frame count")
responses = [decode(tx, bytes.fromhex(line.split()[1])[::-1]) for tx, line in zip(requests, lines, strict=True)]

cell = responses[-7]
edge = responses[-6]
paths = responses[-4:]
need(cell[0] == 0x1D and cell[1] == 0 and int.from_bytes(cell[6:8], "little") > 0, "missing recruitment provenance")
need(edge[0] == 0x1E and int.from_bytes(edge[1:3], "little") == 1, "missing synapse provenance")
need(all(item[0] == 0x1F for item in paths), "missing propagation opcode")
need(any(int.from_bytes(item[3:5], "little") > 0 for item in paths), "missing propagation provenance")
print("PASS provenance readouts", {"cell": cell.hex(), "edge": edge.hex(), "paths": [x.hex() for x in paths]})
