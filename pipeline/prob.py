"""De-vigging and margin-to-probability maths. The formulas are written out in model_spec.md."""
from __future__ import annotations
import math
from functools import lru_cache
from .common import cdf, implied


def devig(a: int, b: int, method: str = "multiplicative") -> float:
    """Fair probability of side a from a two-way American price."""
    x, y = implied(a), implied(b)
    s = x + y
    if method == "multiplicative" or s <= 1:
        return x / s
    if method != "shin":
        raise ValueError(f"unknown devig_method {method}")
    # Two-way Shin has a closed form for z, the share of informed money.
    d = x - y
    z = (s - 1) * (d * d - s) / (s * (d * d - 1))
    return (math.sqrt(z * z + 4 * (1 - z) * x * x / s) - z) / (2 * (1 - z))


@lru_cache(maxsize=20000)
def pmf(mu: float, sd: float, keys: tuple = ()) -> tuple:
    """Probability of each whole-number result, with key-number weights applied and rescaled to 1."""
    k = dict(keys)
    lo = math.floor(mu - 6 * sd)
    w = [(m, (cdf((m + 0.5 - mu) / sd) - cdf((m - 0.5 - mu) / sd)) * k.get(abs(m), 1.0)) for m in range(lo, math.ceil(mu + 6 * sd) + 1)]
    t = sum(x for _, x in w)
    return tuple((m, x / t) for m, x in w)


def cover(mu: float, point: float, sd: float, keys: dict | None = None) -> float:
    """P(result + point > 0), given that the bet does not push."""
    win = push = 0.0
    for m, p in pmf(round(mu, 3), sd, tuple(sorted((int(a), b) for a, b in (keys or {}).items()))):
        if m + point > 0: win += p
        elif m + point == 0: push += p
    return win / (1 - push)


def solve_mu(point: float, p: float, sd: float, keys: dict | None = None) -> float:
    """The expected result that makes cover(mu, point) equal p."""
    lo, hi = -point - 3 * sd, -point + 3 * sd
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cover(mid, point, sd, keys) < p else (lo, mid)
    return (lo + hi) / 2
