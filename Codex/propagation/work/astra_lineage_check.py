"""Exercise ownership guards and direct raw fallback on synthetic CUDA cache."""

import json
from pathlib import Path
from types import SimpleNamespace

import torch

from astra_exponent_checkpoint import DirectPlan


class MockCache:
    def __init__(self):
        raw = torch.randint(0, 65536, (2, 128, 128), dtype=torch.int32, device="cuda").to(torch.uint16)
        self.layers = [SimpleNamespace(conv_states=raw[0].view(torch.bfloat16).T,
                                       recurrent_states=raw[1].view(torch.bfloat16),
                                       has_previous_state=True, is_conv_states_initialized=True,
                                       is_recurrent_states_initialized=True)]
        self.length = 3
        self.crop_calls = 0

    def crop(self, n):
        self.crop_calls += 1
        self.length = n


def reject_before_crop(plan, checkpoint):
    before = (plan.cache.length, plan.cache.crop_calls)
    try:
        plan.restore(checkpoint)
    except ValueError:
        assert (plan.cache.length, plan.cache.crop_calls) == before
        return
    raise AssertionError("invalid checkpoint accepted")


@torch.inference_mode()
def main():
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    torch.manual_seed(260906872)
    cache = MockCache()
    audit = SimpleNamespace(_layer_types=lambda m: ["linear_attention"],
                            _cache_length=lambda c: c.length, _rope_owner=lambda m: None)
    plan = DirectPlan(None, cache, audit)
    other = DirectPlan(None, MockCache(), audit)
    parent = plan.pack()
    fields = (cache.layers[0].conv_states, cache.layers[0].recurrent_states)
    words = [t.view(torch.uint16).clone() for t in fields]
    assert parent.frame.offsets is None
    cache.length += 1
    for t in fields:
        t.fill_(2)
    child = plan.pack()
    assert child.frame.offsets is not None
    other.cache.length = 7
    reject_before_crop(other, parent)
    reject_before_crop(DirectPlan(None, cache, audit), parent)
    plan.restore(parent)
    assert all(torch.equal(x, t.view(torch.uint16)) for x, t in zip(words, fields))
    cache.length += 5
    reject_before_crop(plan, child)
    plan.restore(parent)
    result = dict(raw_direct_scatter_noncontiguous_words_exact=True, packed_child_created=True,
                  foreign_cache_rejected_before_crop=True, same_cache_different_plan_rejected_before_crop=True,
                  stale_branch_rejected_before_crop_after_length_regrowth=True, repeated_ancestor_restore=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
