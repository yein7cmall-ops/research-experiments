"""Small offline counterfactual smoke test on the pinned pretrained GDN checkpoint."""

import json
import os
from itertools import combinations

import fla  # noqa: F401  (registers the model)
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from evaluate_linear_attention_step0 import Runner, leaves, rebuild

RECORDS = (
    "Mira stores the blue orchard key in the brass cabinet.\n",
    "Mira stores the green orchard key in the kitchen drawer.\n",
    "The archivist Lena catalogued the antique violin in Berlin.\n",
    "The archivist Lena catalogued the bronze telescope in Oslo.\n",
    "Theo keeps the copper compass in the attic.\n",
    "Theo keeps the silver compass near the cellar door.\n",
)
PREFIX = "Notes from the inventory:\n"
SUFFIX = "End of notes.\n"
PROBES = (
    "Mira stores the blue orchard key in the",
    "Lena catalogued the antique violin in",
    "Theo keeps the copper compass in the",
)
SETS = ((0,), (0, 2), (0, 2, 4), (0, 1, 3, 4, 5))


@torch.inference_mode()
def main():
    path = os.environ["FREEWILL_GDN_PATH"]
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    model, info = AutoModelForCausalLM.from_pretrained(
        path, local_files_only=True, dtype=torch.float32, output_loading_info=True
    )
    expected_extra = {f"model.layers.{i}.attn.D" for i in range(24)}
    assert not info["missing_keys"] and set(info["unexpected_keys"]) == expected_extra
    runner = Runner(model.cuda().eval())

    def encode(text):
        return tokenizer(text, add_special_tokens=False, return_tensors="pt").input_ids.cuda()

    record_ids = [encode(text) for text in RECORDS]
    prefix, suffix = encode(PREFIX), encode(SUFFIX)
    probes = [encode(text) for text in PROBES]
    cache = {}

    def replay(omitted):
        if omitted not in cache:
            chunks = [prefix, *(r for i, r in enumerate(record_ids) if i not in omitted), suffix]
            cache[omitted] = runner.step(torch.cat(chunks, dim=1), None).past_key_values
        return cache[omitted]

    def approximation(omitted, pairwise):
        n = len(omitted)
        singles = tuple(replay((i,)) for i in omitted)
        pairs = tuple(replay(p) for p in combinations(omitted, 2)) if pairwise else ()
        # Inclusion–exclusion up to the desired order. Avoid constructing per-pair delta caches.
        c = len(pairs)

        def combine(base, *others):
            out = base * (1 - n + c)
            for single in others[:n]:
                out.add_(single, alpha=(2 - n if pairwise else 1))
            for pair in others[n:]:
                out.add_(pair)
            return out

        return rebuild(replay(()), combine, *singles, *pairs)

    def error(estimate, exact, base):
        # Recurrence only; convolutions are still carried for logit probes.
        a, e, b = (tuple(t for t in leaves(s) if t.ndim == 4) for s in (estimate, exact, base))
        numerator = sum((x.double() - y).square().sum() for x, y in zip(a, e))
        denominator = sum((x.double() - y).square().sum() for x, y in zip(e, b))
        return float((numerator / denominator.clamp_min(1e-24)).sqrt())

    def logprobs(state):
        return [runner.step(q, state).logits[0, -1].double().log_softmax(-1) for q in probes]

    base = replay(())
    for omitted in SETS:
        reference = replay(omitted)
        true_logits = logprobs(reference)
        result = {"omitted": omitted}
        for label, pairwise in (("independent", False), ("all_pairs", True)):
            approx = approximation(omitted, pairwise)
            residual = error(approx, reference, base)
            kl = [
                float((y.exp() * (y - x)).sum())
                for x, y in zip(logprobs(approx), true_logits)
            ]
            result[label] = {"state_residual": residual, "mean_next_token_kl": sum(kl) / len(kl)}
            if len(omitted) == 1 or (len(omitted) == 2 and pairwise):
                assert residual < 1e-4 and max(abs(k) for k in kl) < 1e-6, result
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
