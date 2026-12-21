"""Small analog memory experiment; no LMs, no live data.

Tests full-vector readout, not natural-language intent or preference recall.
Run: python -B scoped_fast_weight_probe.py
"""
import json

import numpy as np


def update(state, key, value):
    """Exact normalized delta update along one key, with no global decay."""
    return state + np.outer(value - state @ key, key)


def choose(key, vectors):
    return int(np.argmax(vectors @ key))


def generate(rng, dim, overlap, noise):
    basis, _ = np.linalg.qr(rng.normal(size=(dim, 3)))
    key, other, off_span = basis.T
    query_noise = rng.normal() * other + rng.normal() * off_span
    other = overlap * key + np.sqrt(1 - overlap**2) * other
    near_query = key + noise * query_noise
    values = np.eye(4, dtype=float)
    return key, other, near_query, values


def trial(rng, overlap, noise):
    key, other, query, values = generate(rng, 16, overlap, noise)
    regular, side_initial, temporary, updated = values
    base = update(update(np.zeros((4, 16)), other, side_initial), key, regular)
    delta = np.outer(temporary - base @ key, key)
    overwritten = base + delta
    retained_base = update(base, other, updated)
    merged_after_update = update(overwritten, other, updated)
    # Original write's inverse applied after a noncommuting, unrelated write.
    naive_revert = merged_after_update - delta
    # Strong symbolic reference: scoped override + explicit expiry, oracle
    # IDs and exact lookup, retains online permanent updates.
    symbolic_before = {"primary": regular, "other": side_initial}
    symbolic_override = {"primary": temporary}
    symbolic_during = dict(symbolic_before, **symbolic_override)
    symbolic_before["other"] = updated
    # Assist each latent method with the same oracle IDs for routing. Scoped
    # residual is recomputed from the live base, not simply checkpointed.
    read_with_overlay = retained_base @ query + (temporary - retained_base @ key) * (key @ query)
    return {
        "scoped_symbolic_oracle": (
            symbolic_during["primary"], symbolic_before["primary"], symbolic_before["other"]
        ),
        "destructive_stale_inverse": (
            merged_after_update @ query, naive_revert @ query, naive_revert @ other
        ),
        "separate_scoped_residual": (read_with_overlay, retained_base @ query, retained_base @ other),
        "restore_checkpoint": (merged_after_update @ query, base @ query, base @ other),
    }


def run():
    output = {}
    for overlap in (0.0, 0.5, 0.9):
        rng = np.random.default_rng(20261211)
        results = {}
        for _ in range(64):
            for method, reads in trial(rng, overlap, 0.25).items():
                results.setdefault(method, []).append([choose(x, np.eye(4)) for x in reads])
        expected = np.array([2, 0, 3])
        output[str(overlap)] = {
            method: ({
                label: float(value) for label, value in zip(
                    ("exception_hit", "base_restored", "concurrent_write_retained"),
                    np.mean(np.array(reads) == expected, axis=0),
                )
            } | {"n": len(reads)})
            for method, reads in results.items()
        }
    assert all(
        row["scoped_symbolic_oracle"] == {
            "n": 64, "exception_hit": 1.0, "base_restored": 1.0, "concurrent_write_retained": 1.0
        }
        for row in output.values()
    )
    assert output["0.0"]["destructive_stale_inverse"]["base_restored"] == 1.0
    assert output["0.9"]["destructive_stale_inverse"]["exception_hit"] < 0.25
    assert output["0.9"]["separate_scoped_residual"]["base_restored"] == 0.0
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
