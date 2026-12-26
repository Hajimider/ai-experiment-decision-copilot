"""Family-wise multiplicity adjustments: Benjamini-Hochberg (BH-FDR) and Holm-Bonferroni."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class MultiplicityResult:
    """Adjusted p-values aligned to the input hypothesis order."""

    bh: tuple[float | None, ...]
    holm: tuple[float | None, ...]
    family_size: int


def adjust_pvalues(p_values: Sequence[float | None]) -> MultiplicityResult:
    """Compute BH-FDR and Holm-Bonferroni adjusted p-values for a pre-registered family.

    Untestable entries (None or NaN) are conservatively filled with 1.0 inside the adjustment
    so family size m is preserved without diluting multiplicity control, while displayed outputs
    for those entries remain None.
    """
    m = len(p_values)
    if m == 0:
        return MultiplicityResult(bh=(), holm=(), family_size=0)

    untestable = [
        (p is None) or (not math.isfinite(p)) or p < 0.0 or p > 1.0 for p in p_values
    ]
    filled = [1.0 if bad else float(p) for p, bad in zip(p_values, untestable, strict=True)]

    # Stable ascending sort by filled p-value
    order = sorted(range(m), key=lambda idx: (filled[idx], idx))
    sorted_p = [filled[idx] for idx in order]

    # BH-FDR: reverse cumulative min of (m * p_(i) / i), capped at 1.0
    bh_sorted = [0.0] * m
    running_min = 1.0
    for rev_pos in range(m - 1, -1, -1):
        rank = rev_pos + 1
        candidate = (m * sorted_p[rev_pos]) / float(rank)
        running_min = min(running_min, candidate, 1.0)
        bh_sorted[rev_pos] = running_min

    # Holm-Bonferroni: forward cumulative max of ((m - i + 1) * p_(i)), capped at 1.0
    holm_sorted = [0.0] * m
    running_max = 0.0
    for pos in range(m):
        candidate = (m - pos) * sorted_p[pos]
        running_max = min(1.0, max(running_max, candidate))
        holm_sorted[pos] = running_max

    bh_out: list[float | None] = [None] * m
    holm_out: list[float | None] = [None] * m
    for sorted_pos, orig_idx in enumerate(order):
        if not untestable[orig_idx]:
            bh_out[orig_idx] = bh_sorted[sorted_pos]
            holm_out[orig_idx] = holm_sorted[sorted_pos]

    return MultiplicityResult(
        bh=tuple(bh_out),
        holm=tuple(holm_out),
        family_size=m,
    )
