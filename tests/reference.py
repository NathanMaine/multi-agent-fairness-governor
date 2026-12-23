"""Exact fair shares, computed independently of ``src`` to check it against."""

from fractions import Fraction
from typing import List, Optional


def capped_shares(weights: List[int], capacities: List[Optional[int]], total: int) -> List[Fraction]:
    """Solve ``sum(min(capacity, level * weight)) == total`` and return each share.

    *total* must be at least 1 and no more than the agents can hold.
    """
    pairs = list(zip(weights, capacities))

    def shares(level: Fraction) -> List[Fraction]:
        return [level * w if c is None else min(Fraction(c), level * w) for w, c in pairs]

    low, high = Fraction(0), None
    for point in sorted({Fraction(c, w) for w, c in pairs if c is not None}):
        if sum(shares(point)) >= total:
            high = point
            break
        low = point
    if high is None:
        high = low + 1
    # The total held rises in a straight line between two neighbouring breakpoints.
    held_low = sum(shares(low))
    slope = (sum(shares(high)) - held_low) / (high - low)
    return shares(low + (total - held_low) / slope)
