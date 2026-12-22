"""Cohen's kappa: how much two labelers agree, beyond what chance would give.

kappa = (p_o - p_e) / (1 - p_e)
  p_o = share of items where the two labelers gave the same label
  p_e = share expected to match by chance, from each labeler's own label rates
        p_e = sum over labels of (rate_a(label) * rate_b(label))
1.0 = perfect agreement, 0.0 = no better than chance, below 0 = worse than chance.
"""
import random
from collections import Counter


def cohens_kappa(a, b):
    if len(a) != len(b):
        raise ValueError(f"label lists differ in length: {len(a)} vs {len(b)}")
    if not a:
        raise ValueError("no labels to compare")
    n = len(a)
    p_o = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    p_e = sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb))
    if p_e == 1.0:
        # Both labelers used one single, same label for everything. The formula
        # divides by zero. Agreement is total but kappa carries no information,
        # so we call it 1.0 and the caller should treat it with suspicion.
        return 1.0
    return (p_o - p_e) / (1 - p_e)


def agreement_table(a, b):
    """Counts of (label_a, label_b) pairs, for printing a confusion table."""
    return Counter(zip(a, b))


def bootstrap_kappa_ci(a, b, n_boot=2000, seed=0, level=0.95):
    """Percentile bootstrap interval for kappa.
    Resample the (a, b) pairs with replacement n_boot times, compute kappa on each
    resample, and take the middle `level` share. Resamples where both labelers used
    one single label have an undefined kappa (0/0), so they are dropped and counted.
    Returns (low, high, n_used)."""
    if len(a) != len(b) or not a:
        raise ValueError("need two equal-length, non-empty label lists")
    pairs = list(zip(a, b))
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        s = [rng.choice(pairs) for _ in pairs]
        sa, sb = [x for x, _ in s], [y for _, y in s]
        ca, cb = Counter(sa), Counter(sb)
        n = len(s)
        if sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb)) == 1.0:
            continue
        vals.append(cohens_kappa(sa, sb))
    if not vals:
        raise ValueError("every resample was degenerate (one shared label)")
    vals.sort()
    lo = vals[int((1 - level) / 2 * len(vals))]
    hi = vals[min(len(vals) - 1, int((1 + level) / 2 * len(vals)))]
    return lo, hi, len(vals)
