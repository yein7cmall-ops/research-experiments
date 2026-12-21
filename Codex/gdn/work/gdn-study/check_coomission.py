"""CPU unit check: joint row stays exact without truncation for all 24 orders."""
import itertools
import sys
from pathlib import Path
from types import SimpleNamespace

import torch

base = Path(__file__).resolve().parent
code = base / "code" if (base / "code").is_dir() else base.parent
sys.path.insert(0, str(code))
from gdn_sequential_sota import CoOmissionTracker


class FakeRunner:
    def __init__(self):
        self.forward_calls = 0

    def step(self, ids, cache):
        self.forward_calls += 1
        h = torch.zeros(ids.shape[0], 1, 2, 2, dtype=torch.float64) if cache is None else cache["h"].clone()
        for token in ids.T:
            h = torch.sin(h * 0.9 + token[:, None, None, None] * 0.1)
        return SimpleNamespace(past_key_values={"h": h})


def test():
    prefix, gaps = [1, 2], [[7, 3, 4], [2, 1], [3, 4], [2, 3, 4], [5, 6]]
    target = [[i + 5, i + 11] for i in range(4)]
    filler = [[i + 1, i + 2] for i in range(4)]
    stable = prefix + sum(filler, []) + gaps[0]
    for order in itertools.permutations(range(4)):
        runner = FakeRunner()
        tracker = CoOmissionTracker(runner, "cpu", rank=None, interval=64, seed=819)
        tracker.write(prefix)
        for j in range(4):
            tracker.write_target(j, target[j])
            tracker.write(filler[j])
        tracker.write(gaps[0])
        assert tracker.cache["h"].size(0) == 5
        for j, index in enumerate(order):
            prev = runner.forward_calls
            tracker.delete(index)
            assert runner.forward_calls == prev
            assert tracker.cache["h"].size(0) == 4 - j
            tracker.write(gaps[j + 1])
            expected = FakeRunner().step(torch.tensor([stable + sum(gaps[1:j+2], [])]), None).past_key_values["h"]
            assert torch.equal(tracker.cache["h"][-1:], expected)
    print("All 24 nontruncated deletion orders passed; every delete made zero forward calls.")


if __name__ == "__main__":
    test()
