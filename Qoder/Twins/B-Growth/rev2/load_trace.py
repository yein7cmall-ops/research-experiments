"""Load the traceable B-Growth image to volatile CRAM only.

This is deliberately separate from load.py: the original BGRW2 image remains
pinned and this script never touches flash or EEPROM.
"""
from pathlib import Path
import hashlib
import json
import sys

R = Path(__file__).resolve().parent
sys.path.insert(0, str(R.parents[1] / "verification"))
import load_b_cram as L

RELEASE = R / "release_de14991729"
META = json.loads((RELEASE / "manifest.json").read_bytes())
L.BIT = RELEASE / "twin_b.sbit"
L.SVF = RELEASE / "growth.svf"
L.BIT_SHA = "de1499172995d12cafeb8e457ed9b96a8236ed91d9cd8a417223e723c7ef290b"
L.SVF_SHA = "d807ca3150864d925f51f6f1e93037417b1b4add0465ff19ea49a701de87b2ca"
L.need(META["bit"] == L.BIT_SHA and META["svf"] == L.SVF_SHA, "image manifest mismatch")
L.need(
    all(hashlib.sha256((R / name).read_bytes()).hexdigest() == digest for name, digest in META["sources"].items()),
    "RTL source mismatch",
)
L.need(
    sorted(META["ports"]) == sorted(
        [["clk", "input", "R4"], ["reset_n", "input", "U7"], ["uart_tx", "output", "D17"], ["uart_rx", "input", "E14"]]
    ),
    "pin mismatch",
)

if __name__ == "__main__":
    L.need(sys.argv[1:] == ["load-trace-cram"], "explicit volatile load mode required")
    sys.argv[1:] = ["load-twin-b-cram"]
    L.main()
