"""
Analyst score -- what Wall Street says, as one absolute 0-100 number.

INFORMATIONAL: never part of the pass gate. Built from the consensus Yahoo
publishes in `.info` (the average rating, and the median / high / low 12-month
price target over every firm that covers the stock), which the screener has
already fetched. It cannot weigh one firm against another: Yahoo's per-firm list
(`upgrades_downgrades`) stopped updating on 2026-11-12, and the sites with a
current one do not allow scripted collection.

    rating     40  average rating, 1 = Strong Buy .. 5 = Strong Sell
    upside     40  median target vs the price in the same row
    agreement  20  how close together the highest and lowest targets sit

Sell-side ratings crowd at Buy (sampled median 1.9, 90% better than 2.75), so
Hold already scores 0. Every weight and band is [ASSUMED], set 2026-12-22 on 228
sampled names so that scores spread over the range (median 58, top tenth 83+).

The median target is scored, not the mean: one $3,000 target on an $800 stock
moves a mean. The mean is published beside it for display only. Fewer than MIN_ANALYSTS firms, or any input missing, means no
score -- None, never 0.

Pure: no I/O, no network.
"""

from __future__ import annotations

import math

WEIGHTS = {"rating": 40, "upside": 40, "agreement": 20}
MIN_ANALYSTS = 3

# (value that scores 0, value that scores 100); linear between, clamped outside.
RATING_BAND = (3.0, 1.0)
UPSIDE_BAND_PCT = (0.0, 40.0)
SPREAD_BAND_PCT = (120.0, 20.0)  # (high - low) / median


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _positive(v) -> float | None:
    f = _num(v)
    return f if f is not None and f > 0 else None


def _band(value: float, band: tuple[float, float]) -> float:
    zero, full = band
    return max(0.0, min(100.0, (value - zero) / (full - zero) * 100.0))


def analyst_profile(price, rating, count, target, mean, low, high) -> dict:
    """The consensus as published, each part's 0-100, and the weighted score.
    Raw inputs are kept even where there is no score, for display."""
    price, rating, target, mean, low, high = (_positive(v) for v in (price, rating, target, mean, low, high))
    n = _num(count)
    n = int(n) if n is not None else None
    upside = (target / price - 1.0) * 100.0 if target is not None and price is not None else None

    parts = {
        "rating": _band(rating, RATING_BAND) if rating is not None else None,
        "upside": _band(upside, UPSIDE_BAND_PCT) if upside is not None else None,
        "agreement": (
            _band((high - low) / target * 100.0, SPREAD_BAND_PCT)
            if target is not None and low is not None and high is not None and high >= low
            else None
        ),
    }
    scored = n is not None and n >= MIN_ANALYSTS and all(p is not None for p in parts.values())
    return {
        "score": round(sum(WEIGHTS[k] * p for k, p in parts.items()) / 100.0) if scored else None,
        "parts": {k: round(p) if p is not None else None for k, p in parts.items()},
        "rating": round(rating, 2) if rating is not None else None,
        "count": n,
        "target": target,
        "mean": mean,
        "low": low,
        "high": high,
        "upsidePct": round(upside, 2) if upside is not None else None,
    }
