"""
Offline tests for the analyst score (analysts.py) and its path from Yahoo's
`.info` into a results row.

    python tests/test_analysts.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("FRED_API_KEY", "test")
os.environ.setdefault("FINNHUB_API_KEY", "test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysts import WEIGHTS, analyst_profile  # noqa: E402


def profile(**over):
    base = dict(price=100.0, rating=2.0, count=10, target=120.0, mean=125.0, low=90.0, high=174.0)
    base.update(over)
    return analyst_profile(**base)


def test_weighted_score_by_hand():
    # rating 2.0 is halfway from Hold to Strong Buy; +20% is half of +40%;
    # targets spread 84/120 = 70%, halfway from 120% to 20%.
    p = profile()
    assert p["parts"] == {"rating": 50, "upside": 50, "agreement": 50}, p
    assert p["score"] == 50 and p["upsidePct"] == 20.0
    # Move one part at a time: each is worth exactly its weight.
    assert sum(WEIGHTS.values()) == 100
    assert profile(rating=1.0)["score"] == 70
    assert profile(price=80.0)["score"] == 70  # target 50% up, capped at 100
    assert profile(low=115.0, high=125.0)["score"] == 60


def test_micron_2026_12_21():
    # 45 firms, 1.46, median $1,200, but targets from $361 to $3,000.
    p = analyst_profile(price=800.0, rating=1.45833, count=45, target=1200.0, mean=1298.69, low=361.0, high=3000.0)
    assert p["parts"] == {"rating": 77, "upside": 100, "agreement": 0}, p
    assert p["score"] == 71


def test_a_bad_view_scores_zero_not_missing():
    p = profile(rating=3.4, target=80.0, low=20.0, high=160.0)
    assert p["score"] == 0 and p["parts"] == {"rating": 0, "upside": 0, "agreement": 0}
    assert p["upsidePct"] == -20.0


def test_missing_input_is_no_score_never_zero():
    for field in ("price", "rating", "count", "target", "low", "high"):
        p = profile(**{field: None})
        assert p["score"] is None, field
    assert profile(rating=float("nan"))["score"] is None
    assert profile(target=0.0)["target"] is None
    # What is known still shows.
    p = profile(rating=None)
    assert p["target"] == 120.0 and p["upsidePct"] == 20.0 and p["parts"]["rating"] is None


def test_average_target_is_published_beside_the_median_but_never_scored():
    assert profile()["mean"] == 125.0 and profile()["target"] == 120.0
    assert profile(mean=900.0)["score"] == profile()["score"]
    p = profile(mean=None)
    assert p["mean"] is None and p["score"] == 50  # absent, never copied from the median


def test_too_few_firms_is_no_score():
    assert profile(count=2)["score"] is None and profile(count=2)["count"] == 2
    assert profile(count=3)["score"] == 50


def test_info_fields_reach_the_profile():
    import stock_screener as screener

    info = {
        "recommendationMean": 1.45833, "numberOfAnalystOpinions": 45,
        "targetMedianPrice": 1200.0, "targetMeanPrice": 1298.6888,
        "targetLowPrice": 361.0, "targetHighPrice": 3000.0,
    }
    p = screener._analysts_from_info(info, 800.0)
    assert p["score"] == 71 and p["target"] == 1200.0 and p["mean"] == 1298.6888 and p["count"] == 45
    assert screener._analysts_from_info({}, 800.0)["score"] is None


def test_process_ticker_puts_the_profile_on_the_row():
    import stock_screener as screener
    from test_remediation import _SYNTHETIC_LOSS_MAKER

    original = screener.get_combined_data
    try:
        screener.get_combined_data = lambda _ticker, finnhub=None: {**_SYNTHETIC_LOSS_MAKER, "analysts": profile()}
        row = screener.process_ticker("X", aaa_yield=5.0, risk_free_rate=4.0)
    finally:
        screener.get_combined_data = original
    assert row["analysts"] == profile()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
    print(f"OK: {len(tests)} analyst score tests passed")
