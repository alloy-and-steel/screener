"""
Lynch & Graham Stock Screener
==============================
Fetches S&P 500, Dow 30, and Nasdaq-100 constituents dynamically,
pulls fundamentals from yfinance and Finnhub, computes Lynch and
Graham valuation metrics plus a 4-pillar OverallScore (Value/Quality/
Growth/Safety -- ported from upstream's v2.0 methodology expansion,
informational only, does not gate the four independent Azqato/Lynch/
Graham/Wealthmatica verdicts), and writes results to web/public/data/results.json
and web/public/data/stats.json, which the Vite frontend ships as a
same-origin Pages artifact.

Local setup:
    1. Copy .env.example to .env and fill in your API keys.
    2. Run: python stock_screener.py

GitHub Actions setup:
    Add each variable from .env.example as a repository secret
    (Settings → Secrets and variables → Actions).
    The provided workflow file handles injection automatically.
"""

import os
import sys
import json
import math
import re
import time
import logging
import requests
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta, timezone
from fredapi import Fred
from dotenv import load_dotenv
from scipy.optimize import brentq

from azqato import azqato_score_all, pct_of_52w_range, wilder_rsi
import alphapicks
import selections
from saquant import RATINGS as SA_RATINGS, sa_quant_all
from wealthmatica import wealthmatica_profile
from analysts import analyst_profile

# Load .env when running locally; no-op in GitHub Actions (env vars already set)
load_dotenv()

# ─────────────────────────────────────────────
# CONFIGURATION — all values come from env vars
# ─────────────────────────────────────────────
FRED_API_KEY = os.environ["FRED_API_KEY"]
FINNHUB_API_KEY = os.environ["FINNHUB_API_KEY"]

# Screener parameters
GROWTH_CAP = 25.0  # cap 'g' at this % to prevent distortion
GROWTH_FINNHUB_FLOOR = -100.0  # below this, Finnhub epsGrowth5Y is impossible (EPS can't fall >100% from a positive base) -- treat as bad data, not real growth
GRAHAM_NO_GROWTH_PE = 8.5  # Graham's base no-growth P/E (revised 1962 formula)
GRAHAM_GROWTH_CAP = 15.0  # practitioner cap on g inside the Graham formula (NOT Graham's own rule)
GRAHAM_HIST_AAA = 4.4  # Graham's original historical AAA yield constant
FRED_AAA_SERIES = "AAA"  # Moody's AAA corporate bond yield series on FRED
FRED_RISK_FREE_SERIES = "DGS10"  # 10-year Treasury constant maturity rate, for the FCFF DCF's cost of equity

# Graham defensive-investor filter thresholds (canonical -- The Intelligent Investor, Ch. 14)
MIN_MARKET_CAP_B = 2.0  # adequate size: modern market-cap proxy for Graham's sales/assets floor
MIN_CURRENT_RATIO = 2.0  # current assets / current liabilities >= 2
REQUIRED_EPS_YEARS = 10  # earnings stability + 10y growth both span the last 10 fiscal years
MIN_DIV_YEARS = 20  # uninterrupted dividends for at least the last 20 years
MIN_EPS_GROWTH_10Y = 33.0  # cumulative % EPS growth over 10y (3-yr-avg endpoints), ~one-third
MAX_PE_GRAHAM = 15.0  # P/E <= 15 (based on 3-yr avg EPS)
MAX_PB_GRAHAM = 1.5  # P/B <= 1.5
MAX_PE_X_PB = 22.5  # P/E x P/B <= 22.5
DEFENSIVE_PASS_SCORE = 6  # minimum score to be "Pass"
DEFENSIVE_BORDER_SCORE = 4  # minimum score to be "Borderline" (below = Fail)

# Lynch price-band multipliers
LYNCH_PEG_CHEAP = 0.7
LYNCH_PEG_FAIR = 1.0
LYNCH_PEGY_CHEAP = 0.8
LYNCH_PEGY_FAIR = 1.2
LYNCH_LV_STRONG_BUY = 0.7
LYNCH_LV_BUY = 1.0
LYNCH_LV_HOLD = 1.3

# Graham price-band multipliers (fraction of fair value)
GRAHAM_DEEP_BUY = 0.60
GRAHAM_BUY = 0.80
GRAHAM_WATCH = 0.95

# Category-specific Lynch buy discount factors
LYNCH_DISCOUNT = {"Slow": 0.75, "Stalwart": 0.80, "Fast": 0.70}

# Sentinel discount for tickers with negative/zero growth or EPS that breaks the
# Lynch/Graham formulas. The OverallScore engine below maps this to sub-score 0
# (worst). The stock is RETAINED in the output and ranks at the bottom -- it is
# NOT dropped. Distinct from a genuine no-price/no-EPS fetch failure, which
# early-returns as Error.
WORST_DISCOUNT = -999.0

# ─────────────────────────────────────────────────────────────────────────────
# OVERALLSCORE ENGINE CONFIG — SCORE_* / TRAP_* / PILLAR_WEIGHTS / DCF_*
#
# Ported from upstream's v2.0 methodology expansion (VoxMachina1/graham-screener,
# Phases 5-7). OverallScore is a 4-pillar ABSOLUTE composite -- informational,
# alongside (not gating) the four independent Azqato/Lynch/Graham/Wealthmatica verdicts this
# fork's UI treats as the pass/fail signal.
#
# All weights, band thresholds, and winsorization bounds live here as
# version-controlled loud constants. THESE HAVE NO EMPIRICAL ANCHOR YET -- they
# are upstream's first-pass estimates. Distribution is monitored via stats.json
# after real production runs.
#
# Rate-relativized thresholds (discount bands): scaled by live AAA yield /
# SCORE_AAA_REFERENCE at runtime so a 15% discount is less impressive in a
# high-rate environment.
# ─────────────────────────────────────────────────────────────────────────────

SCORE_AAA_REFERENCE = 4.4  # % — Graham's original 1963 reference; DO NOT CHANGE

# ── Value pillar: discount winsorization + bands ──────────────────────────
SCORE_DISC_WIN_LO = -100.0  # floor discount at -100% (2x fair value)
SCORE_DISC_WIN_HI = 60.0  # cap discount at 60% (deep value)
SCORE_DISC_BANDS = [  # [ASSUMED] at AAA=4.4%; scaled by aaa_yield/SCORE_AAA_REFERENCE at runtime
    (-100.0, -30.0, 0, 10),
    (-30.0, 0.0, 10, 40),
    (0.0, 15.0, 40, 70),
    (15.0, 30.0, 70, 90),
    (30.0, 60.0, 90, 100),
]

# ── Quality pillar: DefensiveScore bands (0-8) ───────────────────────────
SCORE_DEF_BANDS = [  # [ASSUMED]
    (0, 2, 0, 20),
    (2, 4, 20, 50),
    (4, 6, 50, 80),
    (6, 8, 80, 100),
]

# ── Quality pillar: Debt/Equity bands (total_debt / equity) ──────────────
SCORE_DE_WIN_HI = 5.0
SCORE_DE_BANDS = [  # [ASSUMED]
    (0.0, 0.5, 100, 90),
    (0.5, 1.0, 90, 70),
    (1.0, 2.0, 70, 40),
    (2.0, 5.0, 40, 0),
]

# ── Quality pillar: Current Ratio bands ──────────────────────────────────
SCORE_CR_WIN_HI = 8.0
SCORE_CR_BANDS = [  # [ASSUMED]
    (0.0, 1.0, 0, 30),
    (1.0, 1.5, 30, 60),
    (1.5, 2.0, 60, 80),
    (2.0, 4.0, 80, 100),
    (4.0, 8.0, 100, 90),
]

# ── Growth pillar: growth-level bands (g, already GROWTH_CAP-capped) ─────
SCORE_G_BANDS = [  # [ASSUMED]
    (0.0, 3.0, 0, 20),
    (3.0, 7.0, 20, 50),
    (7.0, 12.0, 50, 75),
    (12.0, 20.0, 75, 90),
    (20.0, 25.0, 90, 100),
]

# ── Growth pillar: growth-stability bands (fraction of positive-EPS years) ─
SCORE_GSTAB_BANDS = [  # [ASSUMED]
    (0.0, 0.4, 0, 20),
    (0.4, 0.6, 20, 50),
    (0.6, 0.8, 50, 80),
    (0.8, 1.0, 80, 100),
]

# ── Trap gate thresholds — interim value-trap trip-wire, diagnostic-only ──
TRAP_MAX_DE = 2.0  # D/E above this trips the gate
TRAP_MIN_CR = 1.0  # current ratio below this trips the gate

# ── Value sub-group 2: cash/earnings-yield cheapness (ascending bands) ───
SCORE_FCF_YIELD_WIN_LO = 0.0
SCORE_FCF_YIELD_WIN_HI = 15.0
SCORE_FCF_YIELD_BANDS = [  # [ASSUMED]
    (0.0, 2.0, 0, 20),
    (2.0, 5.0, 20, 60),
    (5.0, 8.0, 60, 85),
    (8.0, 15.0, 85, 100),
]

SCORE_EARN_YIELD_WIN_LO = 0.0
SCORE_EARN_YIELD_WIN_HI = 20.0
SCORE_EARN_YIELD_BANDS = [  # [ASSUMED]
    (0.0, 3.0, 0, 20),
    (3.0, 6.0, 20, 50),
    (6.0, 10.0, 50, 80),
    (10.0, 20.0, 80, 100),
]

SCORE_SH_YIELD_WIN_LO = 0.0
SCORE_SH_YIELD_WIN_HI = 12.0
SCORE_SH_YIELD_BANDS = [  # [ASSUMED]
    (0.0, 2.0, 0, 30),
    (2.0, 4.0, 30, 60),
    (4.0, 6.0, 60, 85),
    (6.0, 12.0, 85, 100),
]

# ── Value sub-group 3: price-position (descending — nearer-low scores higher) ──
SCORE_DIST_52W_LOW_WIN_LO = 0.0
SCORE_DIST_52W_LOW_WIN_HI = 200.0
SCORE_DIST_52W_LOW_BANDS = [  # [ASSUMED]
    (0.0, 10.0, 100, 85),
    (10.0, 30.0, 85, 55),
    (30.0, 60.0, 55, 25),
    (60.0, 200.0, 25, 0),
]

SCORE_DIST_52W_HIGH_WIN_LO = 0.0
SCORE_DIST_52W_HIGH_WIN_HI = 100.0
SCORE_DIST_52W_HIGH_BANDS = [  # [ASSUMED] ascending: far from high = 100
    (0.0, 5.0, 0, 10),
    (5.0, 20.0, 10, 50),
    (20.0, 40.0, 50, 80),
    (40.0, 100.0, 80, 100),
]

SCORE_DIST_5Y_LOW_WIN_LO = 0.0
SCORE_DIST_5Y_LOW_WIN_HI = 400.0
SCORE_DIST_5Y_LOW_BANDS = [  # [ASSUMED]
    (0.0, 20.0, 100, 85),
    (20.0, 60.0, 85, 55),
    (60.0, 120.0, 55, 25),
    (120.0, 400.0, 25, 0),
]

SCORE_RECENCY_FLOOR = 0.70  # [ASSUMED] multiplier at weeks_since_low == 0
SCORE_RECENCY_FULL_WK = 26  # [ASSUMED] weeks at which full credit is granted

# ── Quality pillar: ROIC bands ────────────────────────────────────────────
SCORE_ROIC_WIN_LO = 0.0
SCORE_ROIC_WIN_HI = 50.0
SCORE_ROIC_BANDS = [  # [ASSUMED]
    (0.0, 5.0, 0, 20),
    (5.0, 10.0, 20, 50),
    (10.0, 20.0, 50, 85),
    (20.0, 50.0, 85, 100),
]

# ── Pillar weights (renormalized over present pillars at runtime) ────────
PILLAR_WEIGHTS = {
    "value": 0.35,
    "quality": 0.30,
    "growth": 0.20,
    "safety": 0.15,
}

# ── Safety pillar: Piotroski F-Score bands (0-9) ─────────────────────────
SCORE_PIOTROSKI_BANDS = [  # [ASSUMED]
    (0, 2, 0, 20),
    (2, 4, 20, 40),
    (4, 6, 40, 65),
    (6, 8, 65, 85),
    (8, 9, 85, 100),
]

# ── Safety pillar: Altman Z'' bands ──────────────────────────────────────
SCORE_ALTMAN_BANDS = [  # [ASSUMED]
    (-999.0, 1.1, 0, 0),
    (1.1, 2.6, 0, 70),
    (2.6, 10.0, 70, 100),
]

# ── DCF config (screen-grade FCFF/WACC) ───────────────────────────────────
DCF_ERP = 5.5  # [ASSUMED] mature-market equity risk premium %
DCF_TERMINAL_GROWTH_CAP = 3.0  # [ASSUMED] maximum perpetual nominal growth %
DCF_FORECAST_YEARS = 5
DCF_INITIAL_GROWTH_FLOOR = -20.0
DCF_INITIAL_GROWTH_CAP = 15.0
DCF_DEFAULT_TAX_RATE = 0.21
DCF_BETA_FLOOR = 0.50
DCF_BETA_CAP = 2.00
DCF_SENSITIVITY_WACC_STEP = 0.01
DCF_SENSITIVITY_GROWTH_STEP = 0.005
DCF_MIN_WACC_RISK_FREE_SPREAD_PCT = 2.5
DCF_MIN_WACC_TERMINAL_SPREAD_PCT = 4.0
DCF_HIGH_TERMINAL_VALUE_PCT = 85.0
DCF_HIGH_DEBT_WEIGHT = 0.50
DCF_EXCLUDED_SECTORS = {"Financial Services", "Real Estate"}
ALTMAN_EXCLUDED_SECTORS = {"Financial Services"}
# [ASSUMED] Lower bound on the reconciled growth g before it reaches the DCF
# helpers; keeps (1+g) positive. Never applied to the shared g used by Lynch/
# Graham/OverallScore-growth -- only at the DCF call site.
DCF_GROWTH_FLOOR = -50.0

# ── Value pillar: DCF-discount bands ─────────────────────────────────────
# Same numbers as SCORE_DISC_BANDS today, but a SEPARATE table on purpose: the
# Lynch/Graham bands are rate-relativized (scaled by aaa_yield at runtime) and
# are the ones to tune against stats.json, while the DCF discount is already
# rate-aware through its WACC. Sharing one table would silently drag the DCF
# sub-score along with any Lynch/Graham recalibration.
SCORE_DCF_DISCOUNT_WIN_LO = -100.0  # [ASSUMED]
SCORE_DCF_DISCOUNT_WIN_HI = 60.0  # [ASSUMED]
SCORE_DCF_DISCOUNT_BANDS = [  # [ASSUMED] ascending; monitor stats.json before tuning
    (-100.0, -30.0, 0, 10),  # deeply overpriced by DCF
    (-30.0, 0.0, 10, 40),  # modestly overpriced
    (0.0, 15.0, 40, 70),  # near fair value
    (15.0, 30.0, 70, 90),  # meaningful DCF discount
    (30.0, 60.0, 90, 100),  # deep DCF value
]

# yfinance GICS-like sector strings for the cyclical group. NOTE: yfinance
# returns "Basic Materials", not "Materials".
CYCLICAL_SECTORS = {"Energy", "Basic Materials"}

# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
log = logging.getLogger(__name__)


# ═════════════════════════════════════════════
# OVERALLSCORE ENGINE — pure helpers + trap gate
# ═════════════════════════════════════════════
# All functions here are pure: numeric inputs -> numeric outputs, no I/O or
# side effects. Ported from upstream's v2.0 methodology expansion.


def _piecewise_score(value: float, bands: list) -> float:
    """
    Map a raw metric value to [0, 100] via linear interpolation between breakpoints.
    bands: list of (raw_lo, raw_hi, score_lo, score_hi) tuples, sorted ascending by raw_lo.
    Below the first band -> score_lo of the first band. Above the last -> score_hi of the last.
    """
    for raw_lo, raw_hi, score_lo, score_hi in bands:
        if value <= raw_hi:
            if raw_hi == raw_lo:
                return float(score_lo)
            t = (value - raw_lo) / (raw_hi - raw_lo)
            t = max(0.0, min(1.0, t))
            return score_lo + t * (score_hi - score_lo)
    return float(bands[-1][3])


def _winsorize(value: float, lo: float, hi: float) -> float:
    """Clamp value to [lo, hi] -- both-tail winsorization."""
    return max(lo, min(hi, value))


def _avg_present(values: list) -> float | None:
    """Average over non-None values. None when all inputs are absent."""
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present), 2) if present else None


def _recency_multiplier(weeks_since_low: float | None) -> float:
    """Linear ramp SCORE_RECENCY_FLOOR -> 1.0 over SCORE_RECENCY_FULL_WK weeks."""
    if weeks_since_low is None:
        return 1.0
    t = min(1.0, weeks_since_low / SCORE_RECENCY_FULL_WK)
    return SCORE_RECENCY_FLOOR + t * (1.0 - SCORE_RECENCY_FLOOR)


def _trap_reasons(
    debt_equity: float | None,
    current_ratio: float | None,
    eps_stability: int | None,
    fcf_per_share: float | None,
) -> list:
    """Explicit research warnings for each present threshold breach."""
    reasons = []
    if debt_equity is not None and debt_equity > TRAP_MAX_DE:
        reasons.append("High leverage")
    if current_ratio is not None and current_ratio < TRAP_MIN_CR:
        reasons.append("Weak liquidity")
    if eps_stability is not None and eps_stability == 0:
        reasons.append("Unstable earnings")
    if fcf_per_share is not None and fcf_per_share < 0:
        reasons.append("Negative FCF")
    return reasons


def trap_gate(
    debt_equity: float | None,
    current_ratio: float | None,
    eps_stability: int | None,
    fcf_per_share: float | None,
) -> tuple:
    """
    Interim value-trap gate. Returns (is_trap, coverage_fraction).
    is_trap is True if ANY *present* input trips its threshold. Diagnostic
    only (see Trap_Reasons) -- does NOT feed overall_score() or veto a row.
    """
    checks = []
    if debt_equity is not None:
        checks.append(debt_equity > TRAP_MAX_DE)
    if current_ratio is not None:
        checks.append(current_ratio < TRAP_MIN_CR)
    if eps_stability is not None:
        checks.append(eps_stability == 0)
    if fcf_per_share is not None:
        checks.append(fcf_per_share < 0)

    is_trap = bool(_trap_reasons(debt_equity, current_ratio, eps_stability, fcf_per_share))
    coverage_fraction = len(checks) / 4
    return is_trap, coverage_fraction


def _sector_allows(fund: dict, metric: str) -> bool:
    """
    Sector applicability gate. Returns False when the ticker's sector excludes
    `metric` ("dcf" | "altman" | "earnings_yield" | "ev_ebit"), so the caller
    substitutes None (never zero). sector=None/"" means unknown -> no exclusion.
    """
    sector = fund.get("sector") or ""
    if metric == "dcf" and sector in DCF_EXCLUDED_SECTORS:
        return False
    if metric == "altman" and sector in ALTMAN_EXCLUDED_SECTORS:
        return False
    if metric in ("earnings_yield", "ev_ebit") and sector == "Financial Services":
        return False
    return True


def overall_score(
    lynch_discount: float | None,
    graham_discount: float | None,
    defensive_score: float | None,
    debt_equity: float | None,
    current_ratio: float | None,
    growth_g: float | None,
    growth_stability: float | None,
    aaa_yield: float,
    fcf_yield: float | None = None,
    earnings_yield: float | None = None,
    shareholder_yield: float | None = None,
    roic: float | None = None,
    dist_52w_low: float | None = None,
    dist_52w_high: float | None = None,
    dist_5y_low: float | None = None,
    weeks_since_52w_low: float | None = None,
    weeks_since_5y_low: float | None = None,
    piotroski_f: int | None = None,
    altman_z: float | None = None,
    dcf_discount_pct: float | None = None,
) -> dict:
    """
    Compute the 4-pillar absolute OverallScore (0-100) and return a breakdown.

    VALUE (0.35)   = avg-present(discount[Lynch+Graham], yield[FCF+earnings+
                      shareholder], price-position[dist-52w-low*recency +
                      dist-52w-high + dist-5y-low*recency], DCF discount)
    QUALITY (0.30) = avg-present(DefensiveScore, debt/equity, current ratio, ROIC)
    GROWTH (0.20)  = avg-present(growth level g, growth stability)
    SAFETY (0.15)  = avg-present(Piotroski, Altman [both neutral-50 when absent],
                      DefensiveScore, debt/equity, current ratio [reused from Quality])

    Present-but-terrible inputs (WORST_DISCOUNT sentinel, negative D/E, non-
    positive growth, negative DCF discount) route to sub-score 0 before
    winsorize. Genuinely-absent inputs are skipped (avg-over-present). Pillars
    are renormalized over whichever pillars are present. Discount bands are
    rate-relativized by aaa_yield / SCORE_AAA_REFERENCE.
    """
    rate_scale = aaa_yield / SCORE_AAA_REFERENCE if aaa_yield > 0 else 1.0

    def _scaled_disc_bands():
        return [(lo * rate_scale, hi * rate_scale, s_lo, s_hi) for (lo, hi, s_lo, s_hi) in SCORE_DISC_BANDS]

    def _score_discount(disc: float | None) -> float | None:
        if disc is None:
            return None
        if disc <= WORST_DISCOUNT + 1.0:
            return 0.0
        w = _winsorize(disc, SCORE_DISC_WIN_LO, SCORE_DISC_WIN_HI)
        return _piecewise_score(w, _scaled_disc_bands())

    lynch_sub = _score_discount(lynch_discount)
    graham_sub = _score_discount(graham_discount)
    discount_group = _avg_present([lynch_sub, graham_sub])

    def _score_yield(v, win_lo, win_hi, bands):
        if v is None:
            return None
        if v <= 0:
            return 0.0
        return _piecewise_score(_winsorize(v, win_lo, win_hi), bands)

    fcf_sub = _score_yield(fcf_yield, SCORE_FCF_YIELD_WIN_LO, SCORE_FCF_YIELD_WIN_HI, SCORE_FCF_YIELD_BANDS)
    earny_sub = _score_yield(earnings_yield, SCORE_EARN_YIELD_WIN_LO, SCORE_EARN_YIELD_WIN_HI, SCORE_EARN_YIELD_BANDS)
    shy_sub = _score_yield(shareholder_yield, SCORE_SH_YIELD_WIN_LO, SCORE_SH_YIELD_WIN_HI, SCORE_SH_YIELD_BANDS)
    yield_group = _avg_present([fcf_sub, earny_sub, shy_sub])

    if dist_52w_low is None:
        s_52w_lo = None
    else:
        raw = _piecewise_score(_winsorize(dist_52w_low, SCORE_DIST_52W_LOW_WIN_LO, SCORE_DIST_52W_LOW_WIN_HI), SCORE_DIST_52W_LOW_BANDS)
        s_52w_lo = raw * _recency_multiplier(weeks_since_52w_low)

    if dist_52w_high is None:
        s_52w_hi = None
    else:
        s_52w_hi = _piecewise_score(_winsorize(dist_52w_high, SCORE_DIST_52W_HIGH_WIN_LO, SCORE_DIST_52W_HIGH_WIN_HI), SCORE_DIST_52W_HIGH_BANDS)

    if dist_5y_low is None:
        s_5y_lo = None
    else:
        raw = _piecewise_score(_winsorize(dist_5y_low, SCORE_DIST_5Y_LOW_WIN_LO, SCORE_DIST_5Y_LOW_WIN_HI), SCORE_DIST_5Y_LOW_BANDS)
        s_5y_lo = raw * _recency_multiplier(weeks_since_5y_low)

    price_group = _avg_present([s_52w_lo, s_52w_hi, s_5y_lo])

    def _score_dcf_discount(d: float | None) -> float | None:
        if d is None:
            return None
        if d < 0:
            return 0.0
        return _piecewise_score(
            _winsorize(d, SCORE_DCF_DISCOUNT_WIN_LO, SCORE_DCF_DISCOUNT_WIN_HI),
            SCORE_DCF_DISCOUNT_BANDS,
        )

    dcf_sub = _score_dcf_discount(dcf_discount_pct)
    dcf_group = _avg_present([dcf_sub])

    score_value = _avg_present([discount_group, yield_group, price_group, dcf_group])

    def _score_defensive(ds: float | None) -> float | None:
        if ds is None:
            return None
        return _piecewise_score(_winsorize(ds, 0.0, 8.0), SCORE_DEF_BANDS)

    def _score_debt_equity(de: float | None) -> float | None:
        if de is None:
            return None
        if de < 0:
            return 0.0
        return _piecewise_score(_winsorize(de, 0.0, SCORE_DE_WIN_HI), SCORE_DE_BANDS)

    def _score_current_ratio(cr: float | None) -> float | None:
        if cr is None:
            return None
        return _piecewise_score(_winsorize(cr, 0.0, SCORE_CR_WIN_HI), SCORE_CR_BANDS)

    def_sub = _score_defensive(defensive_score)
    de_sub = _score_debt_equity(debt_equity)
    cr_sub = _score_current_ratio(current_ratio)

    if roic is None:
        roic_sub = None
    elif roic <= 0:
        roic_sub = 0.0
    else:
        roic_sub = _piecewise_score(_winsorize(roic, SCORE_ROIC_WIN_LO, SCORE_ROIC_WIN_HI), SCORE_ROIC_BANDS)

    score_quality = _avg_present([def_sub, de_sub, cr_sub, roic_sub])

    def _score_growth_g(gg: float | None) -> float | None:
        if gg is None:
            return None
        if gg <= 0:
            return 0.0
        return _piecewise_score(_winsorize(gg, 0.0, GROWTH_CAP), SCORE_G_BANDS)

    def _score_growth_stability(gs: float | None) -> float | None:
        if gs is None:
            return None
        return _piecewise_score(_winsorize(gs, 0.0, 1.0), SCORE_GSTAB_BANDS)

    growth_g_sub = _score_growth_g(growth_g)
    growth_stab_sub = _score_growth_stability(growth_stability)
    score_growth = _avg_present([growth_g_sub, growth_stab_sub])

    # Piotroski/Altman absent -> neutral 50.0 (not avg-over-present skip). This
    # prevents sector-excluded stocks from inheriting artificially high Safety
    # from the remaining, double-used Quality inputs.
    def _score_piotroski(f: int | None) -> float:
        if f is None:
            return 50.0
        return _piecewise_score(float(f), SCORE_PIOTROSKI_BANDS)

    def _score_altman(z: float | None) -> float:
        if z is None:
            return 50.0
        return _piecewise_score(_winsorize(z, -999.0, 10.0), SCORE_ALTMAN_BANDS)

    piotroski_sub = _score_piotroski(piotroski_f)
    altman_sub = _score_altman(altman_z)
    # def_sub/de_sub/cr_sub are intentionally reused from the Quality block —
    # both pillars feed off the same defensive/leverage/liquidity signal.
    score_safety = _avg_present([piotroski_sub, altman_sub, def_sub, de_sub, cr_sub])

    pillars = {"value": score_value, "quality": score_quality, "growth": score_growth, "safety": score_safety}
    total_weight = 0.0
    weighted_sum = 0.0

    all_sub_scores = [
        lynch_sub, graham_sub,
        fcf_sub, earny_sub, shy_sub,
        s_52w_lo, s_52w_hi, s_5y_lo,
        dcf_sub,
        def_sub, de_sub, cr_sub, roic_sub,
        growth_g_sub, growth_stab_sub,
        piotroski_sub, altman_sub,
    ]  # 17 leaves — piotroski_sub/altman_sub always float (D-04), rest may be None
    present_sub_count = sum(1 for s in all_sub_scores if s is not None)
    total_sub_count = len(all_sub_scores)

    for pillar_name, pillar_val in pillars.items():
        if pillar_val is not None:
            w = PILLAR_WEIGHTS[pillar_name]
            weighted_sum += pillar_val * w
            total_weight += w

    overall = round(weighted_sum / total_weight, 2) if total_weight > 0 else None
    coverage_pct = round(present_sub_count / total_sub_count * 100, 1) if total_sub_count > 0 else 0.0

    return {
        "overall": overall,
        "value": round(score_value, 2) if score_value is not None else None,
        "quality": round(score_quality, 2) if score_quality is not None else None,
        "growth": round(score_growth, 2) if score_growth is not None else None,
        "safety": round(score_safety, 2) if score_safety is not None else None,
        "coverage_pct": coverage_pct,
        "value_discount": round(discount_group, 2) if discount_group is not None else None,
        "value_yield": round(yield_group, 2) if yield_group is not None else None,
        "value_price": round(price_group, 2) if price_group is not None else None,
        "value_dcf": round(dcf_group, 2) if dcf_group is not None else None,
        "piotroski": round(piotroski_sub, 2),
        "altman": round(altman_sub, 2),
        "dcf_discount": round(dcf_sub, 2) if dcf_sub is not None else None,
    }


# ═════════════════════════════════════════════
# STEP 1 — FETCH UNIVERSE
# ═════════════════════════════════════════════

# ── Transient-failure policy for every network fetch in this file ────────────
# One flaky TCP reset or a single 429 must never cost a data point (or, for the
# universe/FRED anchors, the whole run). Seams are module-level so the offline
# tests can script responses and capture backoff without touching the network.
RETRY_ATTEMPTS = 3
YF_RETRY_ATTEMPTS = 2  # per-ticker yfinance fields: one retry each, so a systemic outage can't multiply ~10 fetches × 515 names into hours of backoff
RETRY_BASE_DELAY = 2.0  # seconds; doubled each retry
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_AFTER_CAP = 90.0  # ceiling on a server-supplied Retry-After
_HTTP_GET = requests.get
_RETRY_SLEEP = time.sleep


def _http_get_with_retries(url: str, *, what: str, params=None, headers=None, timeout=15, attempts: int = RETRY_ATTEMPTS):
    """
    GET with exponential backoff on connection errors, timeouts, 5xx, and 429
    (honouring Retry-After, capped). Returns the first response with any other
    status — the caller still owns raise_for_status/status handling, so a 404
    stays an immediate, loud failure. When every attempt is retryable, returns
    the last response (if any) or re-raises the last network error.
    """
    last_exc = None
    resp = None
    for attempt in range(attempts):
        try:
            resp = _HTTP_GET(url, params=params, headers=headers, timeout=timeout)
        except requests.RequestException as exc:
            last_exc = exc
            resp = None
            if attempt < attempts - 1:
                delay = RETRY_BASE_DELAY * (2**attempt)
                log.warning(f"{what}: {exc!r}; retrying in {delay:.0f}s ({attempt + 1}/{attempts})")
                _RETRY_SLEEP(delay)
            continue
        if resp.status_code not in RETRY_STATUS_CODES:
            return resp
        if attempt < attempts - 1:
            delay = _safe_float(resp.headers.get("Retry-After")) or RETRY_BASE_DELAY * (2**attempt)
            delay = min(max(delay, 0.0), RETRY_AFTER_CAP)  # a buggy negative Retry-After must not reach time.sleep
            log.warning(f"{what}: HTTP {resp.status_code}; retrying in {delay:.0f}s ({attempt + 1}/{attempts})")
            _RETRY_SLEEP(delay)
    if resp is not None:
        return resp
    raise last_exc


def _call_with_retries(fn, *, what: str, attempts: int = RETRY_ATTEMPTS):
    """
    Call `fn()` with exponential backoff on ANY exception; re-raises the last.
    For non-requests clients (fredapi, yfinance) where there is no response
    object to inspect — the failure mode is a raised exception either way.
    """
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as exc:
            if attempt == attempts - 1:
                raise
            delay = RETRY_BASE_DELAY * (2**attempt)
            log.warning(f"{what}: {exc!r}; retrying in {delay:.0f}s ({attempt + 1}/{attempts})")
            _RETRY_SLEEP(delay)


# Wikipedia blocks requests that don't include a browser-like User-Agent.
# We fetch the HTML ourselves with requests, then pass it to pd.read_html().
WIKI_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
}


def _wiki_tables(url: str) -> list:
    """Fetch a Wikipedia page and return all HTML tables as a list of DataFrames."""
    from io import StringIO

    resp = _http_get_with_retries(url, what=f"Wikipedia {url}", headers=WIKI_HEADERS, timeout=15)
    resp.raise_for_status()
    return pd.read_html(StringIO(resp.text))


def fetch_sp500() -> set:
    """Scrape current S&P 500 constituents from Wikipedia."""
    log.info("Fetching S&P 500 constituents from Wikipedia...")
    tables = _wiki_tables("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
    tickers = set(tables[0]["Symbol"].str.replace(".", "-", regex=False).tolist())
    log.info(f"  → {len(tickers)} S&P 500 tickers")
    return tickers


def fetch_dow30() -> set:
    """
    Scrape current Dow 30 constituents from Wikipedia.

    Uses the dedicated component-list page: the main "Dow Jones Industrial
    Average" article no longer carries a components table (only a navbox), so
    the old URL matched nothing and every run quietly fell back to the last
    published roster -- the same move the Nasdaq-100 fetch already made.
    """
    log.info("Fetching Dow 30 constituents from Wikipedia...")
    tables = _wiki_tables("https://en.wikipedia.org/wiki/List_of_Dow_Jones_Industrial_Average_companies")
    for t in tables:
        if "Symbol" in t.columns:
            tickers = set(t["Symbol"].str.replace(".", "-", regex=False).tolist())
            log.info(f"  → {len(tickers)} Dow 30 tickers")
            return tickers
    raise ValueError("Could not find Dow 30 constituents table on Wikipedia.")


def fetch_nasdaq100() -> set:
    """Scrape current Nasdaq-100 constituents from Wikipedia."""
    log.info("Fetching Nasdaq-100 constituents from Wikipedia...")
    tables = _wiki_tables("https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies")
    for t in tables:
        if "Ticker" in t.columns:
            tickers = set(t["Ticker"].str.replace(".", "-", regex=False).tolist())
            log.info(f"  → {len(tickers)} Nasdaq-100 tickers")
            return tickers
    raise ValueError("Could not find Nasdaq-100 constituents table on Wikipedia.")


# ── Vanguard-ETF-derived pools (azqato's Growth/Value/Dividend 100, Total US) ─
# Same source his update_etf_constituents.py uses: the holdings endpoint
# Vanguard's own portfolio-composition component calls. Growth/Value/Dividend
# are the top 100 by portfolio weight after collapsing dual share classes; the
# Total US market is every VTI holding with a listed symbol. Each raw count band
# is a guard so a truncated response can never quietly shrink a pool. The
# previous /investment-products/etfs/profile/api/ path was retired after
# 2026-08-08 and now redirects to the site's HTML shell.
VANGUARD_HOLDINGS_API = "https://investor.vanguard.com/irr/funds/profile/{fund}-AdditionalFundData"
VANGUARD_HEADERS = {**WIKI_HEADERS, "Accept": "application/json"}
VANGUARD_TOP_N = 100
VANGUARD_RAW_MIN, VANGUARD_RAW_MAX = 110, 500
# VTI: ~3,500 equity rows; measured 2026-10-01, 3,507 rows of which 3,465
# carried a listed symbol. Bands are azqato's (wide for reconstitution, narrow
# enough that a half-empty response aborts).
TOTAL_MARKET_RAW_MIN, TOTAL_MARKET_RAW_MAX = 2500, 5000
TOTAL_MARKET_MIN, TOTAL_MARKET_MAX = 2800, 4200
# The Total US pool admits a name only at >= $1B market cap (Finnhub
# marketCapitalization, $M: the figure the card shows), checked in run_screener
# before the expensive yfinance fetch. It gates entry through that pool alone:
# a curated pool's member is screened whatever its size.
TOTAL_MARKET_MIN_CAP_M = 1000.0
TOTAL_MARKET_POOL = "TotalUS"
# A listed symbol in the dash convention; anything else (a CVR's "2223637D")
# aborts a top-100 pool and is dropped from the Total US market, as azqato's
# sync does.
VANGUARD_SYMBOL_RE = re.compile(r"^[A-Z][A-Z-]{0,5}$")
# Drop the duplicate share class only when the kept sibling is also present.
# Keys/values use this repo's dash convention (BRK-B), not Vanguard's slashes.
DUAL_CLASS_DROP = {
    "GOOG": "GOOGL",
    "FOX": "FOXA",
    "NWS": "NWSA",
    "BF-B": "BF-A",
    "HEI-A": "HEI",
    "BRK-A": "BRK-B",
    "LEN-B": "LEN",
}


def _fetch_vanguard_holdings(fund: str, raw_min: int, raw_max: int) -> list[tuple[float | None, str]]:
    """Every equity row of a Vanguard ETF as (weight %, symbol); blank symbols dropped."""
    resp = _http_get_with_retries(VANGUARD_HOLDINGS_API.format(fund=fund), what=f"Vanguard {fund} holdings", headers=VANGUARD_HEADERS, timeout=90)
    resp.raise_for_status()
    # Vanguard answers both a bot check and a retired path with a 200 text/html
    # app shell; name that plainly instead of letting .json() die on
    # "Expecting value: line 1".
    content_type = str(resp.headers.get("content-type") or "")
    if "json" not in content_type.lower():
        raise ValueError(f"{fund}: Vanguard returned non-JSON (HTTP {resp.status_code}, content-type {content_type or 'unknown'}) — a bot challenge, or the endpoint moved again")
    try:
        entities = list(resp.json()["holdingDetails"]["equityHoldings"])
    except (KeyError, TypeError) as exc:
        raise ValueError(f"{fund}: Vanguard JSON has no holdingDetails.equityHoldings list ({type(exc).__name__}: {exc}) — the endpoint changed shape") from exc
    if not (raw_min <= len(entities) <= raw_max):
        raise ValueError(f"{fund}: unexpected raw holdings count {len(entities)} (expected {raw_min}-{raw_max})")

    holdings = []
    for entity in entities:
        # Share classes arrive as "BRK/B", weights as "13.61%" (or null).
        symbol = str(entity.get("ticker") or "").strip().upper().replace(" ", "").replace("/", "-").replace(".", "-")
        weight = _safe_float(str(entity.get("marketValuePercentage") or "").replace("%", ""))
        if symbol:
            holdings.append((weight, symbol))
    return holdings


def _fetch_vanguard_top_holdings(fund: str) -> set:
    """Top `VANGUARD_TOP_N` holdings of a Vanguard ETF, by portfolio weight."""
    weighted = [(weight, symbol) for weight, symbol in _fetch_vanguard_holdings(fund, VANGUARD_RAW_MIN, VANGUARD_RAW_MAX) if weight is not None]
    weighted.sort(key=lambda pair: -pair[0])

    present = {symbol for _, symbol in weighted}
    picked: list[str] = []
    for _, symbol in weighted:
        if DUAL_CLASS_DROP.get(symbol) in present:
            continue
        if symbol not in picked:
            picked.append(symbol)
        if len(picked) == VANGUARD_TOP_N:
            break
    if len(picked) < VANGUARD_TOP_N:
        raise ValueError(f"{fund}: resolved only {len(picked)} of {VANGUARD_TOP_N} holdings")
    suspicious = [symbol for symbol in picked if not VANGUARD_SYMBOL_RE.match(symbol)]
    if suspicious:
        raise ValueError(f"{fund}: suspicious tickers in the top {VANGUARD_TOP_N}: {suspicious}")
    return set(picked)


def fetch_total_market() -> set:
    """Every US-listed VTI holding — azqato's "Total US market" (his Domestic).

    No top-N cut and no share-class collapse: VTI genuinely holds GOOG and
    GOOGL, and a whole-market pool that dropped one would be wrong.
    """
    log.info("Fetching Total US market (every VTI holding) from Vanguard...")
    tickers = {symbol for _, symbol in _fetch_vanguard_holdings("VTI", TOTAL_MARKET_RAW_MIN, TOTAL_MARKET_RAW_MAX) if VANGUARD_SYMBOL_RE.match(symbol)}
    if not (TOTAL_MARKET_MIN <= len(tickers) <= TOTAL_MARKET_MAX):
        raise ValueError(f"VTI: {len(tickers)} listed holdings (expected {TOTAL_MARKET_MIN}-{TOTAL_MARKET_MAX})")
    log.info(f"  → {len(tickers)} Total US market tickers")
    return tickers


def fetch_growth100() -> set:
    """Top 100 VUG (Vanguard Growth ETF) holdings — azqato's "Growth 100"."""
    log.info("Fetching Growth 100 (top VUG holdings) from Vanguard...")
    tickers = _fetch_vanguard_top_holdings("VUG")
    log.info(f"  → {len(tickers)} Growth 100 tickers")
    return tickers


def fetch_value100() -> set:
    """Top 100 VTV (Vanguard Value ETF) holdings — azqato's "Value 100"."""
    log.info("Fetching Value 100 (top VTV holdings) from Vanguard...")
    tickers = _fetch_vanguard_top_holdings("VTV")
    log.info(f"  → {len(tickers)} Value 100 tickers")
    return tickers


def fetch_dividend100() -> set:
    """Top 100 VIG (Dividend Appreciation ETF) holdings — azqato's "Dividend 100"."""
    log.info("Fetching Dividend 100 (top VIG holdings) from Vanguard...")
    tickers = _fetch_vanguard_top_holdings("VIG")
    log.info(f"  → {len(tickers)} Dividend 100 tickers")
    return tickers


def _cached_index_members(index_name: str) -> set:
    """
    Return the last published members for one index, or an empty set.

    Reads the previous run's OUTPUT_PATH. On master that file is absent (it is
    gitignored and lives only on the `data` branch), so screen.yml seeds it from
    origin/data before running the screener -- see the "Seed previous results"
    step there. No seed, no fallback: this returns an empty set and the caller
    re-raises the live fetch error.
    """
    try:
        payload = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        members = {
            str(row.get("Ticker", "")).strip()
            for row in payload.get("rows", [])
            if index_name in {part.strip() for part in str(row.get("Indexes", "")).split(",")}
        }
        return {ticker for ticker in members if ticker}
    except (OSError, ValueError, TypeError):
        return set()


def _fetch_index_with_fallback(index_name: str, fetcher) -> set:
    """
    Fetch current members, falling back to the last published membership.

    A Wikipedia outage or a renamed constituents table otherwise aborts the whole
    run. Membership changes slowly, so a one-run-stale roster is a far better
    outcome than no screen at all -- and it is logged loudly, not silent.
    """
    try:
        return fetcher()
    except Exception as exc:
        cached = _cached_index_members(index_name)
        if cached:
            log.warning(
                f"{index_name} live constituent fetch failed ({exc}); "
                f"using {len(cached)} cached members from the last published dataset"
            )
            return cached
        raise


# Every pool the screener covers, in the order membership is listed. Each is a
# universe azqato's own screener ranks separately, and all but Total US are
# also re-scored as their own cross-section for the scorecard (see
# run_screener). Total US is his "Domestic" list floored at $1B
# (TOTAL_MARKET_MIN_CAP_M). NOT ported: his ETFs list (a different, technicals-only scoring
# model with no EPS for Lynch/Graham to value) and his International list
# (local-exchange listings that the Finnhub free tier does not cover, so two of
# this screener's systems would have nothing to score them with).
INDEX_FETCHERS = (
    ("S&P500", fetch_sp500),
    ("Dow30", fetch_dow30),
    ("Nasdaq100", fetch_nasdaq100),
    ("Growth100", fetch_growth100),
    ("Value100", fetch_value100),
    ("Dividend100", fetch_dividend100),
    (TOTAL_MARKET_POOL, fetch_total_market),
)
INDEX_NAMES = tuple(name for name, _ in INDEX_FETCHERS)


def _row_indexes(value) -> set:
    """Parse a row's comma-joined `Indexes` string into a set of pool names."""
    return {part.strip() for part in str(value or "").split(",") if part.strip()}


def get_universe() -> pd.DataFrame:
    """Return a deduplicated DataFrame with columns: ticker, indexes."""
    members = {name: _fetch_index_with_fallback(name, fetcher) for name, fetcher in INDEX_FETCHERS}
    all_tickers = set().union(*members.values())

    rows = [
        {"ticker": t, "indexes": ", ".join(name for name in INDEX_NAMES if t in members[name])}
        for t in sorted(all_tickers)
    ]

    df = pd.DataFrame(rows)
    log.info(f"Total deduplicated universe: {len(df)} tickers across {len(INDEX_NAMES)} pools")
    return df


# ═════════════════════════════════════════════
# STEP 2 — FETCH MARKET DISCOUNT-RATE ANCHORS FROM FRED
# ═════════════════════════════════════════════


def fetch_aaa_yield() -> float:
    """Fetch the latest Moody's AAA corporate bond yield from FRED."""
    log.info("Fetching AAA yield from FRED...")
    fred = Fred(api_key=FRED_API_KEY)
    series = _call_with_retries(lambda: fred.get_series(FRED_AAA_SERIES), what="FRED AAA yield")
    yield_val = float(series.dropna().iloc[-1])
    log.info(f"  → AAA yield: {yield_val:.2f}%")
    return yield_val


def fetch_risk_free_rate() -> float:
    """Fetch the latest 10-year Treasury constant-maturity rate from FRED (FCFF DCF cost of equity)."""
    log.info("Fetching 10-year Treasury rate from FRED...")
    fred = Fred(api_key=FRED_API_KEY)
    series = _call_with_retries(lambda: fred.get_series(FRED_RISK_FREE_SERIES), what="FRED 10Y Treasury")
    rate = float(series.dropna().iloc[-1])
    log.info(f"  → 10-year Treasury rate: {rate:.2f}%")
    return rate


# ═════════════════════════════════════════════
# STEP 3 — FETCH FUNDAMENTALS
# ═════════════════════════════════════════════
# Data sources:
#   yfinance  → price (fast_info), EPS history for defensive checks, dividends,
#               sector/beta/currency, 5y weekly history, cashflow/income/balance
#               sheet for the Phase 6 factors and Phase 7 distress/DCF inputs
#   Finnhub   → EPS (current + growth), balance sheet ratios, market cap, BVPS
#
# Finnhub provides pre-calculated 5Y EPS CAGR and clean current-year values,
# which are more reliable than computing CAGR from 4-5 years of yfinance data.
# yfinance is kept for price (fastest) and historical EPS for defensive checks.

import yfinance as yf

FINNHUB_BASE = "https://finnhub.io/api/v1"
# The free tier allows 60 calls/min. yfinance latency used to space the calls;
# a name dropped by the Total US size floor costs a Finnhub call and nothing
# else, so the spacing is explicit now.
FINNHUB_MIN_INTERVAL = 1.1  # seconds between call starts
_FINNHUB_SLEEP = time.sleep
_CLOCK = time.monotonic
_finnhub_last_call: float | None = None


def _finnhub_throttle() -> None:
    global _finnhub_last_call
    now = _CLOCK()
    if _finnhub_last_call is not None:
        wait = FINNHUB_MIN_INTERVAL - (now - _finnhub_last_call)
        if wait > 0:
            _FINNHUB_SLEEP(wait)
            now += wait
    _finnhub_last_call = now


def get_finnhub_metrics(ticker: str) -> dict:
    """
    Fetch the full metric bundle from Finnhub stock/metric endpoint.
    Returns the raw metric dict, or empty dict on failure.
    """
    _finnhub_throttle()
    try:
        r = _http_get_with_retries(
            f"{FINNHUB_BASE}/stock/metric",
            what=f"Finnhub {ticker}",
            params={"symbol": ticker, "metric": "all", "token": FINNHUB_API_KEY},
            timeout=15,
        )
        if r.status_code == 200:
            return r.json().get("metric", {})
        log.warning(f"Finnhub {r.status_code} for {ticker}")
    except Exception as e:
        log.warning(f"Finnhub error for {ticker}: {e}")
    return {}


def _validate_finnhub_access() -> None:
    """Fail before the universe run when Finnhub cannot return a normal metric bundle."""
    log.info("Validating Finnhub access...")
    metrics = get_finnhub_metrics("AAPL")
    if not metrics:
        raise RuntimeError("Finnhub preflight returned no metrics for AAPL; refusing to run with silently degraded provider coverage")
    log.info("  → Finnhub access validated")


def _safe_float(v) -> float | None:
    """Return a FINITE float, else None (rejects None, np.nan, and ±inf)."""
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


# ── Phase 6 yfinance candidate label lists (module-level constants) ────────

OCF_LABELS = [
    "Operating Cash Flow",
    "Total Cash From Operating Activities",
    "Cash Flow From Operations",
    "Cash From Operating Activities",
]
CAPEX_LABELS = [
    "Capital Expenditure",
    "Capital Expenditures",
    "Purchase Of Property Plant And Equipment",
    "Acquisition Of Property Plant Equipment And Software",
]
EBIT_LABELS = ["EBIT", "Operating Income", "Ebit", "Total Operating Income As Reported"]
INTEREST_EXPENSE_LABELS = ["Interest Expense Non Operating", "Interest Expense", "Interest And Debt Expense"]
TAX_PROVISION_LABELS = ["Tax Provision", "Income Tax Expense"]
PRETAX_INCOME_LABELS = ["Pretax Income", "Income Before Tax"]
TOTAL_DEBT_LABELS = ["Total Debt"]
CURRENT_DEBT_LABELS = ["Current Debt", "Current Portion Of Long Term Debt", "Short Long Term Debt"]
CASH_LABELS = ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments", "Cash And Short Term Investments"]
EQUITY_LABELS = ["Stockholders Equity", "Total Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest"]
SHARES_LABELS = ["Ordinary Shares Number", "Share Issued", "Common Stock Shares Outstanding"]
DILUTED_SHARES_LABELS = ["Diluted Average Shares", "Diluted Average Shares Outstanding"]

# ── Phase 7 yfinance candidate label lists ─────────────────────────────────
# Piotroski's ROA is income before extraordinary items (Compustat IB), which
# also excludes discontinued operations; fall back to total net income.
NET_INCOME_LABELS = [
    "Net Income From Continuing Operation Net Minority Interest",
    "Net Income", "Net Income Common Stockholders", "Net Income Including Noncontrolling Interests",
]
TOTAL_ASSETS_LABELS = ["Total Assets"]
GROSS_PROFIT_LABELS = ["Gross Profit"]
REVENUE_LABELS = ["Total Revenue", "Revenue", "Operating Revenue"]
CURRENT_ASSETS_LABELS = ["Current Assets", "Total Current Assets"]
CURRENT_LIABILITIES_LABELS = ["Current Liabilities", "Total Current Liabilities", "Current Liabilities Net Minority Interest"]
LONG_TERM_DEBT_LABELS = ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"]
RETAINED_EARNINGS_LABELS = ["Retained Earnings", "Retained Earnings Deficit"]
TOTAL_LIABILITIES_LABELS = ["Total Liabilities Net Minority Interest", "Total Liabilities"]


# ── Phase 6/7 pure helpers ───────────────────────────────────────────────


def _yf_row(df, labels) -> float | None:
    """Most-recent annual value for the first matching label (newest column = index 0), or None."""
    if df is None or df.empty:
        return None
    for label in labels:
        if label in df.index:
            return _safe_float(df.loc[label, df.columns[0]])
    return None


def _yf_row_prev(df, labels) -> float | None:
    """Prior-year (second column) value for the first matching label, or None."""
    if df is None or df.empty or df.shape[1] < 2:
        return None
    for label in labels:
        if label in df.index:
            return _safe_float(df.loc[label, df.columns[1]])
    return None


def _extract_total_debt(balance_sheet) -> float | None:
    """Use aggregate total debt when present; otherwise sum current and long-term debt."""
    aggregate = _yf_row(balance_sheet, TOTAL_DEBT_LABELS)
    if aggregate is not None:
        return aggregate
    long_term = _yf_row(balance_sheet, LONG_TERM_DEBT_LABELS)
    current = _yf_row(balance_sheet, CURRENT_DEBT_LABELS)
    if long_term is None and current is None:
        return None
    return (long_term or 0.0) + (current or 0.0)


def _extract_total_debt_prev(balance_sheet) -> float | None:
    """Prior-year counterpart to _extract_total_debt."""
    aggregate = _yf_row_prev(balance_sheet, TOTAL_DEBT_LABELS)
    if aggregate is not None:
        return aggregate
    long_term = _yf_row_prev(balance_sheet, LONG_TERM_DEBT_LABELS)
    current = _yf_row_prev(balance_sheet, CURRENT_DEBT_LABELS)
    if long_term is None and current is None:
        return None
    return (long_term or 0.0) + (current or 0.0)


# Wealthmatica checklist rows. Operating income, not EBIT: EBIT adds back
# non-operating items, and the check is about the operating margin trend.
OPERATING_INCOME_LABELS = ["Operating Income", "Total Operating Income As Reported"]
EPS_DILUTED_LABELS = ["Diluted EPS", "Basic EPS"]
FCF_LABELS = ["Free Cash Flow"]
SBC_LABELS = ["Stock Based Compensation"]
WEALTHMATICA_YEARS = 3  # two growth rates need three years


def _yf_series(df, labels, n: int = WEALTHMATICA_YEARS) -> list | None:
    """The first matching row's newest `n` annual values (None per missing year), or None if no row matches."""
    if df is None or df.empty:
        return None
    for label in labels:
        if label in df.index:
            return [_safe_float(v) for v in df.loc[label].iloc[:n]]
    return None


def _fcf_series(cf) -> list | None:
    """Reported free cash flow, else operating cash flow + capex (capex is negative in yfinance) year by year.
    A year missing either side stays None -- capex is never assumed to be zero."""
    reported = _yf_series(cf, FCF_LABELS)
    if reported is not None:
        return reported
    ocf, capex = _yf_series(cf, OCF_LABELS), _yf_series(cf, CAPEX_LABELS)
    if ocf is None or capex is None:
        return None
    return [o + c if o is not None and c is not None else None for o, c in zip(ocf, capex)]


def _wealthmatica_from_statements(inc, cf) -> dict:
    """The Wealthmatica checklist on the annual statements get_yf_price_and_history already fetched."""
    return wealthmatica_profile(
        revenue=_yf_series(inc, REVENUE_LABELS),
        gross_profit=_yf_series(inc, GROSS_PROFIT_LABELS),
        operating_income=_yf_series(inc, OPERATING_INCOME_LABELS),
        eps=_yf_series(inc, EPS_DILUTED_LABELS),
        fcf=_fcf_series(cf),
        sbc=_yf_series(cf, SBC_LABELS),
    )


def _analysts_from_info(info: dict, price: float | None) -> dict:
    """The analyst score (analysts.py) on the consensus in Yahoo's `.info`."""
    return analyst_profile(
        price=price,
        rating=info.get("recommendationMean"),
        count=info.get("numberOfAnalystOpinions"),
        target=info.get("targetMedianPrice"),
        mean=info.get("targetMeanPrice"),
        low=info.get("targetLowPrice"),
        high=info.get("targetHighPrice"),
    )


EBITDA_LABELS = ["EBITDA", "Normalized EBITDA"]
SA_MOMENTUM_WINDOWS = {"ret3m": 63, "ret6m": 126, "ret9m": 189}  # trading days back
SA_MIN_12M_CLOSES = 240  # the 1y history is ~251 closes; fewer -> no 12-month return


def _pct_change(now, base) -> float | None:
    """(now - base) / |base| in percent; None when either is missing or base is 0."""
    if now is None or base is None or base == 0:
        return None
    return (now - base) / abs(base) * 100.0


def _ratio(num, den) -> float | None:
    """num / den; None when either is missing or den is 0. A negative result is kept
    (a loss-maker's multiple) -- saquant ranks it worst."""
    if num is None or den is None or den == 0:
        return None
    return num / den


def _growth(now, prev) -> float | None:
    """YoY growth in percent; None unless the base year is positive (growth off a
    loss or a zero has no meaning)."""
    if now is None or prev is None or prev <= 0:
        return None
    return (now - prev) / prev * 100.0


def _momentum_returns(closes: list) -> dict:
    """SA's Momentum inputs -- 3/6/9/12-month price change, no skip-month (the
    Guo-Jame paper's reading of SA). Nominal closes, split-adjusted by Yahoo."""
    series = [c for c in closes if c is not None and c == c and c > 0]
    out = {k: (_pct_change(series[-1], series[-1 - n]) if len(series) > n else None) for k, n in SA_MOMENTUM_WINDOWS.items()}
    out["ret12m"] = _pct_change(series[-1], series[0]) if len(series) >= SA_MIN_12M_CLOSES else None
    return out


def _saquant_inputs(fund: dict, div_yield_pct: float | None) -> dict:
    """The metric dict saquant.sa_quant_all ranks, from data already fetched.
    Value multiples use Yahoo's market cap / debt / cash snapshot (the same one
    azqato reads); with price and statements in different currencies (ADRs)
    the multiples mix units and are left out."""
    inc, bs, cf = fund.get("income_stmt_df"), fund.get("balance_sheet_df"), fund.get("cashflow_df")
    revenue, revenue_prev = _yf_row(inc, REVENUE_LABELS), _yf_row_prev(inc, REVENUE_LABELS)
    gross = _yf_row(inc, GROSS_PROFIT_LABELS)
    ebit = _yf_row(inc, EBIT_LABELS)
    ebitda, ebitda_prev = _yf_row(inc, EBITDA_LABELS), _yf_row_prev(inc, EBITDA_LABELS)
    net_income = _yf_row(inc, NET_INCOME_LABELS)
    assets = _yf_row(bs, TOTAL_ASSETS_LABELS)
    equity = fund.get("equity")
    ocf, ocf_prev = _yf_row(cf, OCF_LABELS), _yf_row_prev(cf, OCF_LABELS)
    fcf_series = _fcf_series(cf) or []
    fcf = fcf_series[0] if len(fcf_series) >= 1 else None
    fcf_prev = fcf_series[1] if len(fcf_series) >= 2 else None

    cap, debt, cash = fund.get("az_market_cap"), fund.get("az_debt"), fund.get("az_cash")
    same_units = not _currency_mismatch(fund.get("price_currency"), fund.get("financial_currency"))
    ev = cap + debt - cash if None not in (cap, debt, cash) else None

    def multiple(num, den):
        return _ratio(num, den) if same_units else None

    metrics = {
        "peFwd": fund.get("az_pe_fwd"),
        "pegFwd": fund.get("az_peg_fwd"),
        "pb": fund.get("pb_ratio"),
        "evEbit": multiple(ev, ebit),
        "evEbitda": multiple(ev, ebitda),
        "evSales": multiple(ev, revenue) if revenue is not None and revenue > 0 else None,
        "ps": multiple(cap, revenue) if revenue is not None and revenue > 0 else None,
        "pcf": multiple(cap, ocf),
        "divYield": div_yield_pct,
        "revTTM": fund.get("az_rev_ttm"),
        "revFwd": fund.get("az_rev_fwd"),
        "epsTTM": fund.get("az_eps_ttm"),
        "epsFwd": fund.get("az_eps_fwd"),
        "ebitdaYoY": _growth(ebitda, ebitda_prev),
        "ocfYoY": _growth(ocf, ocf_prev),
        "fcfYoY": _growth(fcf, fcf_prev),
        "roic": fund.get("roic"),
        "epsTrend0y": fund.get("sa_eps_trend_0y"),
        "epsTrend1y": fund.get("sa_eps_trend_1y"),
        "netRevisions0y": fund.get("sa_net_revisions_0y"),
    }
    # Margins and turnover need positive revenue; returns need a positive base.
    positive_revenue = revenue is not None and revenue > 0
    for key, num in (("grossMargin", gross), ("ebitMargin", ebit), ("ebitdaMargin", ebitda), ("netMargin", net_income), ("fcfMargin", fcf)):
        metrics[key] = _ratio(num, revenue) if positive_revenue else None
    metrics["roe"] = _ratio(net_income, equity) if equity is not None and equity > 0 else None
    metrics["roa"] = _ratio(net_income, assets) if assets is not None and assets > 0 else None
    metrics["assetTurnover"] = _ratio(revenue, assets) if positive_revenue and assets is not None and assets > 0 else None
    metrics.update(_momentum_returns(fund.get("closes") or []))
    return metrics


def _effective_tax_rate(income_statement) -> float:
    """Derive a bounded effective tax rate; fall back to the configured rate."""
    tax = _yf_row(income_statement, TAX_PROVISION_LABELS)
    pretax = _yf_row(income_statement, PRETAX_INCOME_LABELS)
    if tax is None or pretax is None or pretax <= 0:
        return DCF_DEFAULT_TAX_RATE
    return _winsorize(tax / pretax, 0.0, 0.35)


def _currency_mismatch(price_currency, financial_currency) -> bool:
    """True when quoted price and reported financials use different currencies (e.g. ADRs)."""
    if not price_currency or not financial_currency:
        return False
    return str(price_currency).strip().upper() != str(financial_currency).strip().upper()


def _compute_price_signals(closes, price) -> dict:
    """
    Five distance/recency signals from a pandas Close series (oldest->newest)
    and the current price: dist_52w_high, dist_52w_low, dist_5y_low,
    weeks_since_52w_low, weeks_since_5y_low, short_history.
    """
    none_result = {
        "dist_52w_high": None,
        "dist_52w_low": None,
        "dist_5y_low": None,
        "weeks_since_52w_low": None,
        "weeks_since_5y_low": None,
        "short_history": False,
    }
    if closes is None or len(closes) == 0:
        return none_result

    n = len(closes)
    if n < 8:
        return none_result

    short_history = n < 52
    w52 = closes.iloc[-min(n, 52):]
    high_52w = w52.max()
    low_52w = w52.min()
    low_5y = closes.min()

    if high_52w == 0 or low_52w == 0 or low_5y == 0:
        return {
            "dist_52w_high": None if high_52w == 0 else max(0.0, (high_52w - price) / high_52w * 100),
            "dist_52w_low": None if low_52w == 0 else max(0.0, (price - low_52w) / low_52w * 100),
            "dist_5y_low": None if low_5y == 0 else max(0.0, (price - low_5y) / low_5y * 100),
            "weeks_since_52w_low": len(w52) - 1 - int(w52.values.argmin()),
            "weeks_since_5y_low": len(closes) - 1 - int(closes.values.argmin()),
            "short_history": short_history,
        }

    return {
        "dist_52w_high": max(0.0, (high_52w - price) / high_52w * 100),
        "dist_52w_low": max(0.0, (price - low_52w) / low_52w * 100),
        "dist_5y_low": max(0.0, (price - low_5y) / low_5y * 100),
        "weeks_since_52w_low": len(w52) - 1 - int(w52.values.argmin()),
        "weeks_since_5y_low": len(closes) - 1 - int(closes.values.argmin()),
        "short_history": short_history,
    }


def _compute_fcf_yield(ocf, capex, market_cap) -> float | None:
    """FCF yield as a whole-number percent. FCF = ocf + capex (capex negative in yfinance)."""
    if ocf is None:
        return None
    fcf = ocf + capex if capex is not None else ocf
    if not market_cap:
        return None
    return fcf / market_cap * 100


def _compute_ev_ebit(ebit, total_debt, cash, market_cap) -> tuple:
    """(EV/EBIT, EBIT/EV*100); both None unless ebit>0 and EV>0. market_cap None -> (None, None)."""
    if market_cap is None:
        return (None, None)
    td = total_debt if total_debt is not None else 0
    cash = cash if cash is not None else 0
    ev = market_cap + td - cash
    if ebit is None or ebit <= 0 or ev <= 0:
        return (None, None)
    return (ev / ebit, ebit / ev * 100)


def _compute_roic(ebit, total_debt, equity, cash) -> float | None:
    """ROIC = EBIT*(1-0.21) / (total_debt + equity - cash) * 100. invested<=0 -> None (data anomaly)."""
    if ebit is None or total_debt is None or equity is None:
        return None
    c = cash if cash is not None else 0
    invested = total_debt + equity - c
    if invested <= 0:
        return None
    return ebit * (1 - 0.21) / invested * 100


def _compute_shareholder_yield(div_yield, shares_now, shares_prev) -> tuple:
    """(shareholder_yield, partial_flag). div_yield already a whole-number percent."""
    net_buyback = None
    if shares_now is not None and shares_prev is not None and shares_prev > 0:
        net_buyback = (shares_prev - shares_now) / shares_prev * 100
    partial_flag = net_buyback is None
    total = (div_yield or 0.0) + (net_buyback if net_buyback is not None else 0.0)
    return (total, partial_flag)


def _compute_piotroski(inc_df, bs_df, cf_df) -> int | None:
    """
    Piotroski F-Score (0-9) as defined in Piotroski (2000), "Value Investing",
    JAR 38 supplement, section 2.3 and table 1 notes. Takes the newest-first
    annual frames whole: column 0 is year t, column 1 is t-1, and the balance
    sheet's column 2 is t-2.

    - ROA, CFO and asset turnover are scaled by BEGINNING-of-year total assets,
      so year t divides by TA(t-1) and year t-1 by TA(t-2).
    - Leverage is long-term debt over AVERAGE total assets, in both years.
    - Net income is before discontinued operations where yfinance reports it,
      the closest row to the paper's "before extraordinary items".

    Returns None unless every one of the nine signals can be computed, as in
    the paper -- a partial count read out of 9 would mark a firm weak for
    missing a statement line (banks have no gross profit or current assets).
    None routes to the neutral-50 Safety fallback in overall_score.

    Kept from the paper only approximately:
    - EQ_OFFER is "share count did not rise"; buybacks can mask an issuance.
    - Long-term debt excludes its current portion; yfinance doesn't split it
      out of "Current Debt", which also holds commercial paper.
    - Every name is scored, not only the high book-to-market quintile the
      paper studied: here the score is a health signal, not a return bet.
    """
    def _row(df, labels, years):
        # First labelled row with a value in each of the newest `years` columns,
        # so both years come from the same line and a blank row falls through.
        if df is None or df.empty or df.shape[1] < years:
            return None
        for label in labels:
            if label in df.index:
                values = [_safe_float(v) for v in df.loc[label].iloc[:years]]
                if None not in values:
                    return values
        return None

    rows = (
        _row(bs_df, TOTAL_ASSETS_LABELS, 3),
        _row(inc_df, NET_INCOME_LABELS, 2),
        _row(inc_df, REVENUE_LABELS, 2),
        _row(inc_df, GROSS_PROFIT_LABELS, 2),
        _row(bs_df, CURRENT_ASSETS_LABELS, 2),
        _row(bs_df, CURRENT_LIABILITIES_LABELS, 2),
        _row(bs_df, LONG_TERM_DEBT_LABELS, 2),
        _row(bs_df, SHARES_LABELS, 2),
        _row(cf_df, OCF_LABELS, 1),
    )
    if any(r is None for r in rows):
        return None
    ((ta_t, ta_t1, ta_t2), (ni_t, ni_t1), (rev_t, rev_t1), (gp_t, gp_t1), (ca_t, ca_t1),
     (cl_t, cl_t1), (ltd_t, ltd_t1), (shares_t, shares_t1), (cfo_t,)) = rows
    if min(ta_t, ta_t1, ta_t2, rev_t, rev_t1, cl_t, cl_t1) <= 0:
        return None

    # A tie scores 0 except F7: the paper credits a ratio that "fell" or
    # "improved", and EQ_OFFER is "did not issue".
    roa_t, roa_t1 = ni_t / ta_t1, ni_t1 / ta_t2
    signals = (
        roa_t > 0,                                                  # F1 ROA
        cfo_t > 0,                                                  # F2 CFO
        roa_t > roa_t1,                                             # F3 ΔROA
        cfo_t / ta_t1 > roa_t,                                      # F4 accrual
        ltd_t / ((ta_t + ta_t1) / 2) < ltd_t1 / ((ta_t1 + ta_t2) / 2),  # F5 ΔLEVER
        ca_t / cl_t > ca_t1 / cl_t1,                                # F6 ΔLIQUID
        shares_t <= shares_t1,                                      # F7 EQ_OFFER
        gp_t / rev_t > gp_t1 / rev_t1,                              # F8 ΔMARGIN
        rev_t / ta_t1 > rev_t1 / ta_t2,                             # F9 ΔTURN
    )
    return sum(signals)


def _compute_altman_z(bs_curr, inc_curr) -> float | None:
    """
    Altman Z'' for non-financial/non-manufacturer firms.
    Z'' = 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4
      X1 = Working Capital / Total Assets     X2 = Retained Earnings / Total Assets
      X3 = EBIT / Total Assets                X4 = Book Equity / Total Liabilities
    None if total_assets/total_liabilities/any required numerator is absent.
    Negative Z'' returned as-is (band table starts at -999.0).
    """
    if bs_curr is None or bs_curr.empty:
        return None

    def _get(df, labels):
        if df is None or df.empty or df.shape[1] < 1:
            return None
        for label in labels:
            if label in df.index:
                return _safe_float(df.loc[label, df.columns[0]])
        return None

    total_assets = _get(bs_curr, TOTAL_ASSETS_LABELS)
    if not total_assets:
        return None
    total_liabilities = _get(bs_curr, TOTAL_LIABILITIES_LABELS)
    if not total_liabilities:
        return None

    current_assets = _get(bs_curr, CURRENT_ASSETS_LABELS)
    current_liabilities = _get(bs_curr, CURRENT_LIABILITIES_LABELS)
    retained_earnings = _get(bs_curr, RETAINED_EARNINGS_LABELS)
    equity = _get(bs_curr, EQUITY_LABELS)
    ebit = _get(inc_curr, EBIT_LABELS) if inc_curr is not None else None

    if current_assets is None or current_liabilities is None:
        return None
    wc = current_assets - current_liabilities
    X1 = wc / total_assets

    if retained_earnings is None:
        return None
    X2 = retained_earnings / total_assets

    if ebit is None:
        return None
    X3 = ebit / total_assets

    if equity is None:
        return None
    X4 = equity / total_liabilities

    return 6.56 * X1 + 3.26 * X2 + 6.72 * X3 + 1.05 * X4


# ── FCFF/WACC DCF stack (screen-grade) ──────────────────────────────────


def _apply_screen_wacc_guardrail(calculated_wacc, risk_free_rate_pct, terminal_growth_pct) -> dict:
    """Transparent screen-level floors on unstable low-WACC estimates."""
    risk_free_floor = (risk_free_rate_pct + DCF_MIN_WACC_RISK_FREE_SPREAD_PCT) / 100.0
    terminal_floor = (terminal_growth_pct + DCF_MIN_WACC_TERMINAL_SPREAD_PCT) / 100.0
    floor = max(risk_free_floor, terminal_floor)
    guarded_wacc = max(calculated_wacc, floor)
    return {
        "wacc": guarded_wacc,
        "unfloored_wacc": calculated_wacc,
        "wacc_floor": floor,
        "floor_applied": guarded_wacc > calculated_wacc + 1e-12,
    }


def _compute_base_fcff(ocf, capex, interest_expense, tax_rate) -> float | None:
    """FCFF = OCF - |capex| + |interest_expense| * (1 - tax_rate)."""
    if ocf is None or capex is None:
        return None
    interest = abs(interest_expense) if interest_expense is not None else 0.0
    capex_outflow = abs(capex)
    return ocf - capex_outflow + interest * (1.0 - tax_rate)


def _estimate_screen_wacc(risk_free_rate_pct, aaa_yield_pct, beta, market_cap, total_debt, prior_total_debt, interest_expense, tax_rate) -> dict | None:
    """Transparent screen-grade WACC and its component assumptions."""
    if risk_free_rate_pct is None or aaa_yield_pct is None or market_cap is None or market_cap <= 0 or total_debt is None or total_debt < 0:
        return None

    beta_used = _winsorize(beta if beta is not None and beta > 0 else 1.0, DCF_BETA_FLOOR, DCF_BETA_CAP)
    cost_of_equity = (risk_free_rate_pct + beta_used * DCF_ERP) / 100.0

    observed_cost = None
    debt_base = total_debt
    if prior_total_debt is not None and prior_total_debt >= 0:
        debt_base = (total_debt + prior_total_debt) / 2.0
    if interest_expense is not None and debt_base > 0:
        observed_cost = abs(interest_expense) / debt_base
        if observed_cost <= 0 or observed_cost > 0.30:
            observed_cost = None

    aaa_cost = max(0.0, aaa_yield_pct / 100.0)
    pre_tax_cost_of_debt = max(aaa_cost, observed_cost or 0.0)
    after_tax_cost_of_debt = pre_tax_cost_of_debt * (1.0 - tax_rate)

    total_capital = market_cap + total_debt
    equity_weight = market_cap / total_capital
    debt_weight = total_debt / total_capital
    wacc = equity_weight * cost_of_equity + debt_weight * after_tax_cost_of_debt

    return {
        "wacc": wacc,
        "beta": beta_used,
        "cost_of_equity": cost_of_equity,
        "pre_tax_cost_of_debt": pre_tax_cost_of_debt,
        "equity_weight": equity_weight,
        "debt_weight": debt_weight,
        "observed_cost_of_debt": observed_cost,
    }


def _project_fcff_enterprise_value(base_fcff, initial_growth_pct, wacc, terminal_growth_pct, years=DCF_FORECAST_YEARS) -> tuple:
    """Project FCFF with a linear growth fade; return (enterprise_value, terminal_share_pct)."""
    if base_fcff is None or base_fcff <= 0 or years < 1:
        return (None, None)

    terminal_growth = terminal_growth_pct / 100.0
    if wacc <= terminal_growth:
        raise ValueError(f"FCFF DCF requires WACC ({wacc:.4f}) above terminal growth ({terminal_growth:.4f})")

    initial_growth = initial_growth_pct / 100.0
    fcff_t = base_fcff
    pv_explicit = 0.0
    for year in range(1, years + 1):
        fade = (year - 1) / max(1, years - 1)
        growth_t = initial_growth + (terminal_growth - initial_growth) * fade
        fcff_t *= 1.0 + growth_t
        pv_explicit += fcff_t / (1.0 + wacc) ** year

    terminal_value = fcff_t * (1.0 + terminal_growth) / (wacc - terminal_growth)
    pv_terminal = terminal_value / (1.0 + wacc) ** years
    enterprise_value = pv_explicit + pv_terminal
    if enterprise_value <= 0:
        return (None, None)
    terminal_share_pct = pv_terminal / enterprise_value * 100.0
    return (enterprise_value, terminal_share_pct)


def _fcff_value_per_share(base_fcff, initial_growth_pct, wacc, terminal_growth_pct, cash, total_debt, diluted_shares) -> tuple:
    """Bridge projected enterprise value to common-equity value per share."""
    if cash is None or total_debt is None or diluted_shares is None or diluted_shares <= 0:
        return (None, None, None)

    enterprise_value, terminal_share_pct = _project_fcff_enterprise_value(base_fcff, initial_growth_pct, wacc, terminal_growth_pct)
    if enterprise_value is None:
        return (None, None, None)

    equity_value = enterprise_value + cash - total_debt
    if equity_value <= 0:
        # Common equity has limited liability: an EV bridge below net debt is
        # economically a zero-value outcome, not a missing calculation.
        return (0.0, enterprise_value, terminal_share_pct)
    return (equity_value / diluted_shares, enterprise_value, terminal_share_pct)


def _compute_fcff_dcf(base_fcff, initial_growth_pct, wacc, terminal_growth_pct, cash, total_debt, diluted_shares, price) -> dict | None:
    """Screen-grade FCFF DCF: intrinsic value, discount %, EV bridge, and a paired sensitivity range."""
    if initial_growth_pct is None or price is None or price <= 0:
        return None

    growth_used = _winsorize(initial_growth_pct, DCF_INITIAL_GROWTH_FLOOR, DCF_INITIAL_GROWTH_CAP)
    value, enterprise_value, terminal_share_pct = _fcff_value_per_share(base_fcff, growth_used, wacc, terminal_growth_pct, cash, total_debt, diluted_shares)
    if value is None or value <= 0:
        return None

    low_value, _, _ = _fcff_value_per_share(
        base_fcff,
        max(DCF_INITIAL_GROWTH_FLOOR, growth_used - 2.0),
        wacc + DCF_SENSITIVITY_WACC_STEP,
        max(0.0, terminal_growth_pct - DCF_SENSITIVITY_GROWTH_STEP * 100.0),
        cash, total_debt, diluted_shares,
    )
    high_wacc = wacc - DCF_SENSITIVITY_WACC_STEP
    high_terminal_growth = min(DCF_TERMINAL_GROWTH_CAP, terminal_growth_pct + DCF_SENSITIVITY_GROWTH_STEP * 100.0)
    if high_wacc <= high_terminal_growth / 100.0:
        high_value = None
    else:
        high_value, _, _ = _fcff_value_per_share(
            base_fcff,
            min(DCF_INITIAL_GROWTH_CAP, growth_used + 2.0),
            high_wacc, high_terminal_growth,
            cash, total_debt, diluted_shares,
        )

    return {
        "intrinsic_value": value,
        "discount_pct": (1.0 - price / value) * 100.0,
        "enterprise_value": enterprise_value,
        "terminal_value_pct": terminal_share_pct,
        "growth_used_pct": growth_used,
        "value_low": low_value,
        "value_high": high_value,
    }


def _compute_fcff_reverse_dcf(price, base_fcff, wacc, terminal_growth_pct, cash, total_debt, diluted_shares) -> tuple:
    """Solve for the initial FCFF growth rate implied by the current equity price (scipy.optimize.brentq)."""
    if price is None or price <= 0 or base_fcff is None or base_fcff <= 0 or cash is None or total_debt is None or diluted_shares is None or diluted_shares <= 0:
        return (None, False)

    target_enterprise_value = price * diluted_shares + total_debt - cash
    if target_enterprise_value <= 0:
        return (None, False)

    def objective(growth_pct: float) -> float:
        enterprise_value, _ = _project_fcff_enterprise_value(base_fcff, growth_pct, wacc, terminal_growth_pct)
        if enterprise_value is None:
            return -target_enterprise_value
        return enterprise_value - target_enterprise_value

    try:
        lo, hi = -50.0, 50.0
        if objective(lo) * objective(hi) > 0:
            return (None, False)
        root = brentq(objective, lo, hi, xtol=1e-4, maxiter=100)
        return (round(root, 2), True)
    except (ValueError, RuntimeError):
        return (None, False)


LONG_TERM_DEBT_BS_ROWS = LONG_TERM_DEBT_LABELS
CURRENT_ASSETS_BS_ROWS = CURRENT_ASSETS_LABELS
CURRENT_LIABILITIES_BS_ROWS = CURRENT_LIABILITIES_LABELS


def _bs_lookup(bs, col, candidate_rows: tuple) -> float | None:
    """First matching balance-sheet row value for `col`, or None if none match."""
    for row_name in candidate_rows:
        if row_name in bs.index:
            return _safe_float(bs.loc[row_name, col])
    return None


def get_yf_price_and_history(ticker: str) -> dict:
    """
    Fetch from yfinance: price, historical EPS (defensive checks), dividends,
    1y daily closes (RSI + 52-week range), Graham working-capital rows, the
    azqato scoring-model inputs, sector/beta/currency, 5y weekly history (Phase
    6 price-distance signals), and raw cashflow/income/balance-sheet components
    for the Phase 6 factor helpers and Phase 7 distress/DCF inputs.
    Each fetch is independently guarded so one failure does not lose the others.
    """
    result = {
        "price": None,
        "annual_eps": [],
        "annual_dividends": [],
        "closes": [],
        "high_52w": None,
        "low_52w": None,
        "long_term_debt": None,
        "current_assets": None,
        "current_liabilities": None,
        "az_rev_ttm": None,
        "az_rev_fwd": None,
        "az_eps_ttm": None,
        "az_eps_fwd": None,
        "az_pe_fwd": None,
        "az_peg_fwd": None,
        "az_cash": None,
        "az_debt": None,
        "az_market_cap": None,
        # Phase 6 additions
        "name": None,
        "sector": None,
        "beta": None,
        "price_currency": None,
        "financial_currency": None,
        "dist_52w_high": None,
        "dist_52w_low": None,
        "dist_5y_low": None,
        "weeks_since_52w_low": None,
        "weeks_since_5y_low": None,
        "short_history": False,
        "ocf": None,
        "capex": None,
        "ebit": None,
        "interest_expense": None,
        "tax_rate": DCF_DEFAULT_TAX_RATE,
        "total_debt": None,
        "prior_total_debt": None,
        "cash": None,
        "equity": None,
        "shares_now": None,
        "shares_prev": None,
        "diluted_shares": None,
        # SA-style quant (saquant.py): analyst coverage + EPS Revisions inputs
        "industry": None,
        "sa_covered": False,
        "sa_eps_trend_0y": None,
        "sa_eps_trend_1y": None,
        "sa_net_revisions_0y": None,
        # Analyst score (analysts.py)
        "analysts": None,
        # Phase 7 additions: raw DataFrames for Piotroski/Altman (newest-first columns)
        "income_stmt_df": None,
        "balance_sheet_df": None,
        "cashflow_df": None,
    }
    t = yf.Ticker(ticker)

    def _yf_fetch(what: str, fn, attempts: int = YF_RETRY_ATTEMPTS):
        """
        One retried yfinance access. A still-failing fetch logs and yields None
        so every other field survives — the fields really are independent now
        (the old umbrella try chained four fetches, so one transient failure
        lost everything after it). A crash while PARSING a fetched frame is not
        caught here: that means our shape assumptions broke, and the loud
        per-ticker crash guard in run_screener is the honest place for it.
        """
        try:
            return _call_with_retries(fn, what=f"yfinance {what} {ticker}", attempts=attempts)
        except Exception as e:
            log.warning(f"yfinance {what} error for {ticker}: {e}")
            return None

    # ── Price — retried hardest: no price turns the whole row into an error
    #    row, so this is the one field a transient failure must not lose.
    #    Fresh Ticker per attempt: yfinance caches a failed fast_info on the
    #    instance, so re-reading the same property can't recover. Cost: a
    #    genuinely delisted name burns the full backoff once per run.
    def _fetch_price():
        nonlocal t
        t = yf.Ticker(ticker)
        price = _safe_float(getattr(t.fast_info, "last_price", None))
        if price is None:
            raise ValueError("no last_price in fast_info")
        return price

    result["price"] = _yf_fetch("price", _fetch_price, attempts=RETRY_ATTEMPTS)

    # ── .info — fetched ONCE for both the sector/beta/currency fields and the
    #    azqato inputs below (it used to be pulled twice; a transient failure
    #    on this single call would zero every azqato metric, i.e. tier F) ────
    info = _yf_fetch("info", lambda: t.info) or {}
    result["name"] = info.get("longName") or info.get("shortName")
    result["sector"] = info.get("sector")
    result["industry"] = info.get("industry")
    result["analysts"] = _analysts_from_info(info, result["price"])
    result["beta"] = _safe_float(info.get("beta"))
    result["price_currency"] = info.get("currency")
    result["financial_currency"] = info.get("financialCurrency")

    # ── Historical EPS (for 10yr defensive checks) + EBIT/interest/tax ──
    inc = _yf_fetch("income statement", lambda: t.income_stmt)
    if inc is not None and not inc.empty:
        inc_sorted = inc.sort_index(axis=1)  # oldest→newest
        for label in ["Basic EPS", "Diluted EPS", "Basic Eps", "Diluted Eps"]:
            if label in inc_sorted.index:
                result["annual_eps"] = [_safe_float(v) for v in inc_sorted.loc[label].values]
                break
        # EBIT/interest/tax/diluted-shares from the RAW (newest-first) frame.
        result["ebit"] = _yf_row(inc, EBIT_LABELS)
        result["interest_expense"] = _yf_row(inc, INTEREST_EXPENSE_LABELS)
        result["tax_rate"] = _effective_tax_rate(inc)
        result["diluted_shares"] = _yf_row(inc, DILUTED_SHARES_LABELS)

    # ── Dividend history ────────────────────────────────────────────
    # Keep up to 25 years so the Graham defensive check can test the full
    # 20-year uninterrupted record. resample("YE") fills a gap year inside the
    # span with 0, so an interruption surfaces as a zero bin (not dropped).
    divs = _yf_fetch("dividends", lambda: t.dividends)
    if divs is not None and not divs.empty:
        divs.index = divs.index.tz_localize(None) if divs.index.tz else divs.index
        annual_divs = divs.resample("YE").sum()
        result["annual_dividends"] = [float(v) for v in annual_divs.values[-25:]]

    # ── 5-year weekly history → Phase 6 price distance/recency signals ──
    hist_5y = _yf_fetch("5y history", lambda: t.history(period="5y", interval="1wk"))
    if hist_5y is not None and not hist_5y.empty and "Close" in hist_5y.columns and result["price"]:
        signals = _compute_price_signals(hist_5y["Close"], result["price"])
        result["dist_52w_high"] = signals["dist_52w_high"]
        result["dist_52w_low"] = signals["dist_52w_low"]
        result["dist_5y_low"] = signals["dist_5y_low"]
        result["weeks_since_52w_low"] = signals["weeks_since_52w_low"]
        result["weeks_since_5y_low"] = signals["weeks_since_5y_low"]
        result["short_history"] = signals["short_history"]

    # ── Cashflow statement — OCF and capex (Phase 6/7) ───────────────
    cf = _yf_fetch("cashflow", lambda: t.cashflow)
    if cf is not None and not cf.empty:
        result["ocf"] = _yf_row(cf, OCF_LABELS)
        result["capex"] = _yf_row(cf, CAPEX_LABELS)

    # ── 1y daily bars → RSI(14) from closes + 52-week range from intraday
    #    High/Low. auto_adjust=False keeps NOMINAL prices, matching the raw
    #    fast_info last price and the Finviz/azqato nominal 52-week convention ──
    hist = _yf_fetch("1y history", lambda: t.history(period="1y", auto_adjust=False))
    if hist is not None and not hist.empty and "Close" in hist.columns:
        result["closes"] = [float(c) for c in hist["Close"].dropna().tolist()]
        if "High" in hist.columns and not hist["High"].dropna().empty:
            result["high_52w"] = float(hist["High"].dropna().max())
        if "Low" in hist.columns and not hist["Low"].dropna().empty:
            result["low_52w"] = float(hist["Low"].dropna().min())

    # ── Graham working-capital rows + Phase 6/7 balance-sheet fields ────
    # Best-effort: any gap leaves None so the check is unevaluable rather than
    # fabricated (financial-integrity rule).
    bs = _yf_fetch("balance sheet", lambda: t.balance_sheet)
    if bs is not None and not bs.empty:
        recent = bs.columns[0]  # most recent period
        result["long_term_debt"] = _bs_lookup(bs, recent, LONG_TERM_DEBT_BS_ROWS)
        result["current_assets"] = _bs_lookup(bs, recent, CURRENT_ASSETS_BS_ROWS)
        result["current_liabilities"] = _bs_lookup(bs, recent, CURRENT_LIABILITIES_BS_ROWS)
        result["total_debt"] = _extract_total_debt(bs)
        result["prior_total_debt"] = _extract_total_debt_prev(bs)
        result["cash"] = _yf_row(bs, CASH_LABELS)
        result["equity"] = _yf_row(bs, EQUITY_LABELS)
        for label in SHARES_LABELS:
            if label in bs.index:
                shares_row = bs.loc[label]
                result["shares_now"] = _safe_float(shares_row.iloc[0]) if len(shares_row) >= 1 else None
                result["shares_prev"] = _safe_float(shares_row.iloc[1]) if len(shares_row) >= 2 else None
                break

    # ── Phase 7: store the raw (newest-first) frames for Piotroski / Altman ──
    # Reuses the `inc`/`bs`/`cf` frames already fetched above (NOT the
    # oldest→newest `inc_sorted` local — Piotroski/Altman read columns[0] as
    # current year and Piotroski columns[1..2] as the two before, which
    # requires the raw newest-first frame).
    result["income_stmt_df"] = inc
    result["balance_sheet_df"] = bs
    result["cashflow_df"] = cf

    # ── Azqato scoring-model inputs ──────────────────────────────────────
    # Definitions match azqato's own feed generator (Azqato/stocks
    # scripts/fetch_screener_data.py) field for field, so our scores rank the
    # same quantities his live screener ranks:
    #   revTTM/epsTTM  = Yahoo info revenueGrowth / earningsGrowth (as percent)
    #   cash/debt      = Yahoo info totalCash / totalDebt (absolute dollars)
    #   FWD figures    = CURRENT fiscal-year ("0y") analyst consensus, matching
    #                    Seeking Alpha's "FWD" convention — NOT forwardEps/"+1y",
    #                    which look a year further out and read too low
    #   peFwd          = priceEpsCurrentYear, falling back to price / 0y EPS
    #                    estimate, then forwardPE
    #   pegFwd         = Yahoo pegRatio (tracks SA's long-term-growth PEG),
    #                    falling back to trailingPegRatio, then peFwd / epsFwd
    # Any gap leaves None so the metric is unevaluable rather than fabricated.
    # Reads the retried `info` dict fetched once above.
    rg = _safe_float(info.get("revenueGrowth"))
    result["az_rev_ttm"] = rg * 100.0 if rg is not None else None
    eg = _safe_float(info.get("earningsGrowth"))
    result["az_eps_ttm"] = eg * 100.0 if eg is not None else None
    result["az_cash"] = _safe_float(info.get("totalCash"))
    result["az_debt"] = _safe_float(info.get("totalDebt"))
    # Yahoo's own marketCap, NOT the Finnhub figure used elsewhere in this
    # file: net cash / market cap only means anything if the numerator and
    # denominator come from the same snapshot, and upstream's feed reads
    # info.marketCap right beside totalCash/totalDebt.
    result["az_market_cap"] = _safe_float(info.get("marketCap"))

    earn_est = _yf_fetch("earnings estimate", lambda: t.earnings_estimate)
    rev_est = _yf_fetch("revenue estimate", lambda: t.revenue_estimate)

    def _cell(df, period, col) -> float | None:
        try:
            return _safe_float(df.loc[period, col])
        except Exception:
            return None

    def _estimate(df, col) -> float | None:
        return _cell(df, "0y", col)

    eg_fwd = _estimate(earn_est, "growth")
    result["az_eps_fwd"] = eg_fwd * 100.0 if eg_fwd is not None else None
    rg_fwd = _estimate(rev_est, "growth")
    result["az_rev_fwd"] = rg_fwd * 100.0 if rg_fwd is not None else None

    price = result["price"]
    pe = _safe_float(info.get("priceEpsCurrentYear"))
    if pe is None:
        eps_cur = _estimate(earn_est, "avg")
        if price is not None and eps_cur is not None and eps_cur > 0:
            pe = price / eps_cur
        else:
            pe = _safe_float(info.get("forwardPE"))
    result["az_pe_fwd"] = pe

    peg = _safe_float(info.get("pegRatio"))
    if peg is None or peg == 0:
        peg = _safe_float(info.get("trailingPegRatio"))
    if (peg is None or peg == 0) and pe is not None and result["az_eps_fwd"] is not None and result["az_eps_fwd"] > 0:
        peg = pe / result["az_eps_fwd"]
    result["az_peg_fwd"] = peg

    # ── SA-style EPS Revisions inputs (saquant.py). eps_trend / eps_revisions
    #    read the same earningsTrend payload as earnings_estimate above, which
    #    yfinance caches per Ticker, so they cost no further request. SA rates
    #    no stock without analyst coverage: no current-year EPS estimate here
    #    means not covered. ──
    result["sa_covered"] = _estimate(earn_est, "avg") is not None
    trend = _yf_fetch("eps trend", lambda: t.eps_trend)
    revisions = _yf_fetch("eps revisions", lambda: t.eps_revisions)
    result["sa_eps_trend_0y"] = _pct_change(_cell(trend, "0y", "current"), _cell(trend, "0y", "90daysAgo"))
    result["sa_eps_trend_1y"] = _pct_change(_cell(trend, "+1y", "current"), _cell(trend, "+1y", "90daysAgo"))
    up, down = _cell(revisions, "0y", "upLast30days"), _cell(revisions, "0y", "downLast30days")
    analysts = _estimate(earn_est, "numberOfAnalysts")
    if up is not None and down is not None and analysts:
        result["sa_net_revisions_0y"] = (up - down) / analysts

    return result


def get_combined_data(ticker: str, finnhub: dict | None = None) -> dict:
    """
    Merge yfinance (price, EPS history, Phase 6/7 statement components) and
    Finnhub (current fundamentals). Finnhub values take precedence for current
    EPS, growth, and balance sheet. Falls back to yfinance values where Finnhub
    is missing.

    Returns a unified dict with all fields downstream code expects:
        price, market_cap_b, annual_eps, annual_dividends,
        ttm_eps, ttm_dps, growth_pct,
        current_ratio, book_value_ps,
        closes, high_52w, low_52w,
        long_term_debt, current_assets, current_liabilities,
        az_rev_ttm, az_rev_fwd, az_eps_ttm, az_eps_fwd,
        az_pe_fwd, az_peg_fwd, az_cash, az_debt, az_market_cap,
        sector, beta, price_currency, financial_currency,
        dist_52w_high, dist_52w_low, dist_5y_low,
        weeks_since_52w_low, weeks_since_5y_low, short_history,
        ocf, capex, interest_expense, tax_rate,
        total_debt, prior_total_debt, cash, equity,
        shares_now, shares_prev, diluted_shares,
        debt_equity, fcf_yield, ev_ebit, earnings_yield, roic,
        shareholder_yield, shareholder_yield_partial,
        income_stmt_df, balance_sheet_df, cashflow_df
    """
    yf_data = get_yf_price_and_history(ticker)
    # `finnhub` is the bundle run_screener already fetched for the size floor.
    fh = finnhub if finnhub is not None else get_finnhub_metrics(ticker)

    # ── Price (yfinance is fastest) ─────────────────────────────────
    price = yf_data["price"]

    # ── Current EPS — Finnhub first, yfinance history as fallback ───
    eps_annual = fh.get("epsAnnual")
    ttm_eps = _safe_float(eps_annual if eps_annual is not None else fh.get("epsBasicExclExtraItemsAnnual"))
    # BRK-B: Finnhub returns Class A equivalent EPS; scale to Class B before falling back.
    # yfinance already reports per-Class-B-share EPS, so the fallback needs no scaling.
    if ticker in ("BRK-B", "BRK.B") and ttm_eps is not None:
        ttm_eps = ttm_eps / 1500.0
    # Fall back to yfinance history when Finnhub EPS is missing OR non-positive —
    # a stale/negative Finnhub value should not block a usable trailing EPS.
    if (ttm_eps is None or ttm_eps <= 0) and yf_data["annual_eps"]:
        valid = [e for e in yf_data["annual_eps"] if e is not None and e == e]
        ttm_eps = valid[-1] if valid else ttm_eps

    # ── EPS growth — Finnhub pre-calculated CAGR ────────────────────
    # Prefer 5Y, fall back to 3Y, then compute from history
    # Finnhub /stock/metric returns these as whole-number percents (e.g. 11.79 ==
    # 11.79%), NOT decimal fractions — do NOT rescale by 100 (verified live: AAPL
    # epsGrowth5Y=17.91, KO=11.14, NVDA=95.27 — a *100 rescale would be absurd).
    # Explicit None check so a genuine 0.0 (flat earnings) is not discarded in
    # favour of the 3Y value.
    growth_5y = fh.get("epsGrowth5Y")
    growth_pct = _safe_float(growth_5y if growth_5y is not None else fh.get("epsGrowth3Y"))
    if growth_pct is not None:
        growth_pct = round(growth_pct, 2)

    # ── Dividends per share ─────────────────────────────────────────
    # Explicit None check so a genuine 0.0 in the annual field is not replaced by
    # the TTM field. A truly missing value (None) defaults to 0.0 — the common
    # non-payer case (a dividend payer with a Finnhub data gap is rare).
    dps_annual = fh.get("dividendPerShareAnnual")
    ttm_dps = _safe_float(dps_annual if dps_annual is not None else fh.get("dividendPerShareTTM")) or 0.0

    # ── Market cap ──────────────────────────────────────────────────
    # Finnhub returns marketCapitalization in $millions
    mkt_cap_b = None
    fh_mktcap = _safe_float(fh.get("marketCapitalization"))
    if fh_mktcap:
        mkt_cap_b = fh_mktcap / 1000.0  # millions → billions
    mkt_cap = mkt_cap_b * 1e9 if mkt_cap_b is not None else None

    # ── Balance sheet ratios (Finnhub direct) ───────────────────────
    # Graham's financial-condition test uses long-term debt vs working capital
    # (absolute dollars from the yfinance balance sheet), not a debt/equity ratio,
    # so no Finnhub leverage ratio is pulled here for the defensive check.
    current_ratio = _safe_float(fh.get("currentRatioAnnual") or fh.get("currentRatioQuarterly"))
    book_value_ps = _safe_float(fh.get("bookValuePerShareAnnual") or fh.get("bookValuePerShareQuarterly"))
    pb_ratio = _safe_float(fh.get("pb"))

    # ── Debt/equity — Phase 6/7 OverallScore Quality/Safety input only
    # (separate from the canonical Graham long-term-debt-vs-working-capital
    # defensive check above; total_debt/equity come from the yfinance balance
    # sheet fetched in get_yf_price_and_history). Negative equity -> negative
    # D/E, handled by overall_score()'s D-01 negative-routing path.
    total_debt = yf_data["total_debt"]
    equity = yf_data["equity"]
    debt_equity = (total_debt / equity) if (total_debt is not None and equity) else None

    # ── FCF per share — Finnhub bundle (Plan 02 trap gate fallback) ──
    fcf_per_share = _safe_float(fh.get("freeCashFlowPerShareTTM") or fh.get("freeCashFlowPerShareAnnual"))

    # ── Phase 6 factor computations from yfinance statement components ──
    fcf_yield = _compute_fcf_yield(ocf=yf_data["ocf"], capex=yf_data["capex"], market_cap=mkt_cap)
    ev_ebit, earnings_yield = _compute_ev_ebit(ebit=yf_data["ebit"], total_debt=total_debt, cash=yf_data["cash"], market_cap=mkt_cap)
    roic = _compute_roic(ebit=yf_data["ebit"], total_debt=total_debt, equity=equity, cash=yf_data["cash"])
    div_yield_pct = (float(ttm_dps) / float(price) * 100.0) if (price and ttm_dps) else 0.0
    shareholder_yield, sh_partial = _compute_shareholder_yield(div_yield=div_yield_pct, shares_now=yf_data["shares_now"], shares_prev=yf_data["shares_prev"])

    return {
        "price": price,
        "finnhub_ok": bool(fh),
        "market_cap_b": mkt_cap_b,
        "annual_eps": yf_data["annual_eps"],  # historical list for defensive checks
        "annual_dividends": yf_data["annual_dividends"],
        "ttm_eps": ttm_eps,
        "ttm_dps": ttm_dps,
        "growth_pct": growth_pct,  # Finnhub 5Y CAGR
        "current_ratio": current_ratio,
        "book_value_ps": book_value_ps,
        "pb_ratio": pb_ratio,
        # ── Graham defensive working-capital inputs (yfinance balance sheet) ──
        "long_term_debt": yf_data["long_term_debt"],
        "current_assets": yf_data["current_assets"],
        "current_liabilities": yf_data["current_liabilities"],
        # ── Azqato scoring-model inputs + scorecard timing display ──
        "closes": yf_data["closes"],  # 1y daily closes (RSI)
        "high_52w": yf_data["high_52w"],
        "low_52w": yf_data["low_52w"],
        "az_rev_ttm": yf_data["az_rev_ttm"],
        "az_rev_fwd": yf_data["az_rev_fwd"],
        "az_eps_ttm": yf_data["az_eps_ttm"],
        "az_eps_fwd": yf_data["az_eps_fwd"],
        "az_pe_fwd": yf_data["az_pe_fwd"],
        "az_peg_fwd": yf_data["az_peg_fwd"],
        "az_cash": yf_data["az_cash"],
        "az_debt": yf_data["az_debt"],
        "az_market_cap": yf_data["az_market_cap"],
        # ── Phase 6/7 additions — sector/beta/currency, price signals, factors ──
        "name": yf_data["name"],
        "sector": yf_data["sector"],
        "industry": yf_data["industry"],
        "sa_covered": yf_data["sa_covered"],
        "sa_eps_trend_0y": yf_data["sa_eps_trend_0y"],
        "sa_eps_trend_1y": yf_data["sa_eps_trend_1y"],
        "sa_net_revisions_0y": yf_data["sa_net_revisions_0y"],
        "analysts": yf_data["analysts"],
        "beta": yf_data["beta"],
        "price_currency": yf_data["price_currency"],
        "financial_currency": yf_data["financial_currency"],
        "dist_52w_high": yf_data["dist_52w_high"],
        "dist_52w_low": yf_data["dist_52w_low"],
        "dist_5y_low": yf_data["dist_5y_low"],
        "weeks_since_52w_low": yf_data["weeks_since_52w_low"],
        "weeks_since_5y_low": yf_data["weeks_since_5y_low"],
        "short_history": yf_data["short_history"],
        "ocf": yf_data["ocf"],
        "capex": yf_data["capex"],
        "interest_expense": yf_data["interest_expense"],
        "tax_rate": yf_data["tax_rate"],
        "total_debt": total_debt,
        "prior_total_debt": yf_data["prior_total_debt"],
        "cash": yf_data["cash"],
        "equity": equity,
        "shares_now": yf_data["shares_now"],
        "shares_prev": yf_data["shares_prev"],
        "diluted_shares": yf_data["diluted_shares"],
        "debt_equity": debt_equity,
        "fcf_per_share": fcf_per_share,
        "fcf_yield": fcf_yield,
        "ev_ebit": ev_ebit,
        "earnings_yield": earnings_yield,
        "roic": roic,
        "shareholder_yield": shareholder_yield,
        "shareholder_yield_partial": sh_partial,
        "income_stmt_df": yf_data["income_stmt_df"],
        "balance_sheet_df": yf_data["balance_sheet_df"],
        "cashflow_df": yf_data["cashflow_df"],
    }


# ═════════════════════════════════════════════
# STEP 4 — COMPUTE METRICS
# ═════════════════════════════════════════════


def compute_growth_5yr_cagr(annual_eps: list) -> float | None:
    """
    EPS CAGR using the longest available window up to 5 years.
    yfinance typically returns 4-5 years of annual data, so we use
    whatever span is available rather than requiring exactly 6 points.
    Minimum 2 data points required.
    Returns growth as a whole-number percent, capped at GROWTH_CAP.
    Returns None if data insufficient or base EPS is negative/zero.
    """
    eps = [e for e in annual_eps if e is not None and e == e]  # e == e filters np.nan
    if len(eps) < 2:
        return None
    eps_now = eps[-1]
    eps_base = eps[0]  # oldest available
    years = len(eps) - 1
    if eps_base <= 0 or eps_now <= 0:
        return None
    cagr = ((eps_now / eps_base) ** (1 / years) - 1) * 100
    return min(round(cagr, 2), GROWTH_CAP)


def _reconcile_growth(g_finnhub: float | None, g_cagr: float | None) -> float | None:
    """
    Reconcile Finnhub's reported 5Y EPS growth against the realized CAGR from
    EPS history. Finnhub free-tier epsGrowth5Y is occasionally inflated for
    flat/declining-EPS names — left unchecked it inflates Lynch/Graham fair
    values. When a realized CAGR exists, take the lower (reality-anchored)
    value; otherwise fall back to whichever single value is present.

    Finnhub values below GROWTH_FINNHUB_FLOOR are mathematically impossible
    (EPS can't drop >100% from a positive base) and are discarded before
    reconciliation — taking min() with them would only make the inflation
    guard worse (a wildly negative Finnhub value would win over a sane CAGR
    just for being lower).
    """
    if g_finnhub is not None and g_finnhub < GROWTH_FINNHUB_FLOOR:
        g_finnhub = None
    if g_finnhub is None:
        return g_cagr
    if g_cagr is None:
        return g_finnhub
    return min(g_finnhub, g_cagr)


def _eps_stable_for_gate(annual_eps: list) -> int | None:
    """
    Window-appropriate EPS-stability signal for the value-trap gate. The
    defensive EPS_Stability criterion needs 8-of-10 years, but yfinance
    supplies only ~4 years, so that field is structurally 0 for every
    ticker and useless as a gate input. Judge stability over the *available*
    window instead: stable (1) only if every available year had positive
    EPS; unstable (0) if any year was <= 0; None when too few years to judge.
    """
    eps = [e for e in annual_eps if e is not None and e == e]  # e == e filters np.nan
    if len(eps) < 2:
        return None
    return 1 if all(e > 0 for e in eps) else 0


def lynch_metrics(price: float, eps: float, g: float, dy: float) -> dict:
    """
    Compute all Lynch valuation metrics.
    g and dy are whole-number percentages (e.g. 15.0 for 15%).
    """
    m = {}

    if eps <= 0 or g <= 0:
        return {"error": "Non-positive EPS or growth"}

    pe = price / eps
    m["PE"] = round(pe, 2)
    m["PEG"] = round(pe / g, 3)
    m["PEGY"] = round(pe / (g + dy), 3) if (g + dy) > 0 else None
    m["Lynch_Score"] = round((g + dy) / pe, 3) if pe > 0 else None  # inverse PEGY

    # Fair values
    m["FV_PEG"] = round(eps * g, 2)  # PEG=1 fair value
    m["FV_PEG_Con"] = round(eps * 0.8 * g, 2)  # conservative (PEG=0.8)
    m["FV_GplusD"] = round(eps * (g + dy), 2)  # G+D method

    # Category — Lynch's Slow / Stalwart / Fast tiers (One Up on Wall Street, Ch. 8).
    # The exact cutoffs are a house quantization: Lynch pegs stalwarts at ~10-12%
    # and fast growers at ~20-25%, leaving 13-19% undefined; we fold that gap into
    # Stalwart (10-20) so it lands in the more conservative bucket.
    if g < 10:
        cat = "Slow"
    elif g <= 20:
        cat = "Stalwart"
    else:
        cat = "Fast"
    m["Lynch_Category"] = cat
    m["Lynch_BuyPrice"] = round(m["FV_GplusD"] * LYNCH_DISCOUNT[cat], 2)

    # PEG status
    if m["PEG"] < LYNCH_PEG_CHEAP:
        m["PEG_Status"] = "Cheap"
    elif m["PEG"] <= LYNCH_PEG_FAIR:
        m["PEG_Status"] = "Reasonable"
    else:
        m["PEG_Status"] = "Rich"

    # PEGY status
    if m["PEGY"] is not None:
        if m["PEGY"] < LYNCH_PEGY_CHEAP:
            m["PEGY_Status"] = "Cheap"
        elif m["PEGY"] <= LYNCH_PEGY_FAIR:
            m["PEGY_Status"] = "Reasonable"
        else:
            m["PEGY_Status"] = "Rich"

    # Lynch value ratio (G+D method)
    lv = price / m["FV_GplusD"] if m["FV_GplusD"] > 0 else None
    m["LV_Ratio"] = round(lv, 3) if lv else None
    if lv is not None:
        if lv <= LYNCH_LV_STRONG_BUY:
            m["Lynch_Status"] = "Strong Buy"
        elif lv <= LYNCH_LV_BUY:
            m["Lynch_Status"] = "Buy"
        elif lv <= LYNCH_LV_HOLD:
            m["Lynch_Status"] = "Hold"
        else:
            m["Lynch_Status"] = "Avoid"

    # Price band status (PEG-based)
    fv_con = m["FV_PEG_Con"]
    fv = m["FV_PEG"]
    if price <= 0.7 * fv_con:
        m["Lynch_PEG_Band"] = "Strong Buy"
    elif price <= fv_con:
        m["Lynch_PEG_Band"] = "Buy"
    elif price <= fv:
        m["Lynch_PEG_Band"] = "Hold"
    else:
        m["Lynch_PEG_Band"] = "Avoid"

    # Discount to Lynch buy price
    m["Lynch_Discount_Pct"] = round((1 - price / m["Lynch_BuyPrice"]) * 100, 1) if m["Lynch_BuyPrice"] > 0 else None

    return m


def graham_metrics(price: float, eps: float, g: float, aaa_yield: float) -> dict:
    """
    Compute Graham's rate-adjusted intrinsic value and price bands.
    g is a whole-number percent, capped upstream.
    """
    m = {}

    if eps <= 0 or aaa_yield <= 0:
        return {"error": "Non-positive EPS or AAA yield"}

    g_capped = min(g, GRAHAM_GROWTH_CAP)  # practitioner cap (not Graham's), see constant

    # Graham's revised intrinsic value (The Intelligent Investor, Ch. 11):
    #   V = EPS x (8.5 + 2g) x 4.4 / current AAA corporate-bond yield.
    m["Graham_FV"] = round(eps * (GRAHAM_NO_GROWTH_PE + 2 * g_capped) * GRAHAM_HIST_AAA / aaa_yield, 2)

    # Price band
    fv = m["Graham_FV"]
    if fv > 0:
        if price <= GRAHAM_DEEP_BUY * fv:
            m["Graham_Status"] = "Deep Buy"
        elif price <= GRAHAM_BUY * fv:
            m["Graham_Status"] = "Buy"
        elif price <= GRAHAM_WATCH * fv:
            m["Graham_Status"] = "Watch"
        else:
            m["Graham_Status"] = "Avoid"
        m["Graham_Discount_Pct"] = round((1 - price / fv) * 100, 1)
    else:
        m["Graham_Status"] = "N/A"
        m["Graham_Discount_Pct"] = None

    return m


def graham_defensive_score(
    market_cap_b: float | None,
    current_ratio: float | None,
    long_term_debt: float | None,
    current_assets: float | None,
    current_liabilities: float | None,
    annual_eps: list,
    annual_dividends: list,
    price: float,
    eps_3yr_avg: float | None,
    pb: float | None,
) -> dict:
    """
    Score each Graham defensive-investor criterion (0 or 1 per check).
    Returns score, breakdown, and Pass/Borderline/Fail label.

    A criterion whose inputs are missing scores 0 (cannot confirm safety) --
    consistent with the rest of the defensive screen. The 10-year EPS criteria
    require a full 10 fiscal years of data; the free yfinance income statement
    usually supplies fewer, so those two checks rarely fire on this data source.
    """
    checks = {}

    # 1) Size
    checks["Size_OK"] = int(market_cap_b is not None and market_cap_b >= MIN_MARKET_CAP_B)

    # 2) Current ratio
    checks["CurrRatio_OK"] = int(current_ratio is not None and current_ratio >= MIN_CURRENT_RATIO)

    # 3) Financial condition — Graham: long-term debt must not exceed net current
    #    assets (working capital = current assets - current liabilities).
    if long_term_debt is not None and current_assets is not None and current_liabilities is not None:
        working_capital = current_assets - current_liabilities
        checks["LTDebt_OK"] = int(working_capital > 0 and long_term_debt <= working_capital)
    else:
        checks["LTDebt_OK"] = 0

    # 4) Earnings stability — positive EPS in EACH of the last 10 years
    valid_eps = [e for e in annual_eps if e is not None and e == e]  # e == e filters np.nan
    recent_eps = valid_eps[-REQUIRED_EPS_YEARS:]
    checks["EPS_Stability"] = int(len(recent_eps) >= REQUIRED_EPS_YEARS and all(e > 0 for e in recent_eps))

    # 5) Dividend record — uninterrupted dividends for at least the last 20 years
    recent_divs = annual_dividends[-MIN_DIV_YEARS:]
    checks["Div_Record"] = int(len(recent_divs) >= MIN_DIV_YEARS and all(d is not None and d > 0 for d in recent_divs))

    # 6) 10-year EPS growth >= 33% cumulative, using 3-year averages at the
    #    beginning (years 1-3) and end (years 8-10) of the 10-year span.
    if len(valid_eps) >= REQUIRED_EPS_YEARS:
        window = valid_eps[-REQUIRED_EPS_YEARS:]
        begin_avg = sum(window[:3]) / 3
        end_avg = sum(window[-3:]) / 3
        if begin_avg > 0:
            cum_growth = (end_avg / begin_avg - 1) * 100
            checks["EPS_Growth10Y"] = int(cum_growth >= MIN_EPS_GROWTH_10Y)
        else:
            checks["EPS_Growth10Y"] = 0
    else:
        checks["EPS_Growth10Y"] = 0

    # 7) P/E <= 15 (based on 3-yr avg EPS)
    if eps_3yr_avg and eps_3yr_avg > 0:
        pe_3yr = price / eps_3yr_avg
        checks["PE_Limit"] = int(pe_3yr <= MAX_PE_GRAHAM)
    else:
        checks["PE_Limit"] = 0

    # 8) P/B ≤ 1.5 OR P/E × P/B ≤ 22.5. The P/E×P/B leg needs a POSITIVE current
    # EPS — a loss-maker's negative P/E makes the product negative and would
    # trivially satisfy the ≤ test, awarding the point it should fail.
    if pb and pb > 0:
        cur_eps = valid_eps[-1] if valid_eps else None
        if cur_eps is not None and cur_eps > 0:
            pe_cur = price / cur_eps
            checks["PB_Limit"] = int(pb <= MAX_PB_GRAHAM or (pe_cur * pb) <= MAX_PE_X_PB)
        else:
            checks["PB_Limit"] = int(pb <= MAX_PB_GRAHAM)
    else:
        checks["PB_Limit"] = 0

    score = sum(checks.values())

    if score >= DEFENSIVE_PASS_SCORE:
        label = "Pass"
    elif score >= DEFENSIVE_BORDER_SCORE:
        label = "Borderline"
    else:
        label = "Fail"

    return {"DefensiveScore": score, "DefensiveLabel": label, **checks}


def combined_score(lynch_discount: float | None, graham_discount: float | None) -> float | None:
    """
    Blended price score (higher = cheaper). Averages ONLY the legs that are
    present — a missing (None) framework is excluded, never counted as a real 0%
    discount. Each present discount is clipped to [0, 60]% (overvalued floors at 0).
    """
    legs = [d for d in (lynch_discount, graham_discount) if d is not None]
    if not legs:
        return None
    clipped = [min(max(d, 0), 60) for d in legs]
    return round(sum(clipped) / len(clipped), 1)


# ═════════════════════════════════════════════
# STEP 5 — PROCESS ALL TICKERS
# ═════════════════════════════════════════════


def process_ticker(ticker: str, aaa_yield: float, risk_free_rate: float | None = None, finnhub: dict | None = None) -> dict:
    """Run the full pipeline for one ticker. Returns a flat result dict."""
    # Error defaults to None (not omitted) so the column always exists in the
    # output DataFrame even on a run where every ticker succeeds --
    # _validate_output_dataframe requires it as a structural guarantee.
    row = {"Ticker": ticker, "Error": None}

    def _r2(value):
        return round(float(value), 2) if value is not None else None

    # --- Fetch all data (yfinance price + history, Finnhub fundamentals) ---
    fund = get_combined_data(ticker, finnhub=finnhub)
    row["Provider_Finnhub_OK"] = bool(fund.get("finnhub_ok"))

    # ── Price ───────────────────────────────────────────────────────
    price = fund["price"]
    if not price:
        log.warning(f"{ticker}: no price data")
        row["Error"] = "No price"
        return row
    row["Price"] = round(float(price), 2)
    mkt_cap_b = fund["market_cap_b"]

    # ── EPS ─────────────────────────────────────────────────────────
    # A name with no usable (positive) trailing EPS stays VISIBLE: Lynch/Graham
    # need positive earnings and are marked N/A, but the azqato relative model
    # deliberately ranks unprofitable names (worst on valuation) instead of
    # dropping them — matching his live screener, which scores every listed name.
    eps = fund["ttm_eps"]
    usable_eps = eps is not None and eps > 0
    if usable_eps:
        row["EPS_TTM"] = round(float(eps), 4)
    row["EPS_Annual"] = str([round(e, 2) for e in fund["annual_eps"] if e is not None and e == e])

    # ── Dividend yield ───────────────────────────────────────────────
    dps = fund["ttm_dps"] or 0.0
    dy = round((float(dps) / float(price)) * 100, 4) if price and float(dps) > 0 else 0.0
    row["DivYield_Pct"] = round(dy, 2)

    # ── Growth — Finnhub 5Y CAGR reconciled against realized EPS CAGR ───
    # (fixes Finnhub occasionally over-reporting growth for flat/declining names;
    # never floors or fabricates a positive rate — non-positive growth is
    # present-but-terrible and routes to WORST_DISCOUNT below, not dropped).
    g = _reconcile_growth(fund["growth_pct"], compute_growth_5yr_cagr(fund["annual_eps"]))
    if g is not None:
        g = min(g, GROWTH_CAP)
    row["Growth_g_Pct"] = round(g, 2) if g is not None else None
    row["AAA_Yield"] = aaa_yield
    row["MarketCap_B"] = round(mkt_cap_b, 2) if mkt_cap_b else None

    # Lynch/Graham valuation needs POSITIVE EPS and POSITIVE growth. For a
    # loss-making, contracting (g <= 0), or growth-unknown name the row stays
    # VISIBLE — valuation is marked N/A and only the earnings-independent
    # signals (Graham defensive, the azqato model) are computed. We never
    # fabricate an EPS or a growth rate.
    can_value = usable_eps and g is not None and g > 0

    # Machine-readable reason a valuation is missing, so the UI can explain the
    # N/A instead of leaving a bare dash. Every applicable cause is recorded,
    # not just the first: a loss-maker can also have unknown growth.
    valuation_warnings = []
    if not usable_eps:
        valuation_warnings.append("Non-positive EPS" if eps is not None else "EPS unavailable")
    if g is None:
        valuation_warnings.append("Growth unavailable")
    elif g <= 0:
        valuation_warnings.append(f"Non-positive growth ({g:.1f}%)")
    row["Valuation_Input_Warning"] = "; ".join(valuation_warnings) or None

    # ── P/B ratio — Finnhub direct, or compute from BVPS ────────────
    pb = fund["pb_ratio"]
    if pb is None:
        bvps = fund["book_value_ps"]
        pb = round(float(price) / float(bvps), 2) if bvps and float(bvps) > 0 else None
    row["PB_Ratio"] = pb

    # ── 3-yr avg EPS for Graham P/E check ───────────────────────────
    valid_eps = [e for e in fund["annual_eps"] if e is not None and e == e]
    eps_3yr_avg = sum(valid_eps[-3:]) / len(valid_eps[-3:]) if len(valid_eps) >= 3 else None

    # ── Lynch + Graham valuation (positive growth only) ─────────────
    # D-01 (OverallScore engine): a name that CANNOT be valued (non-positive
    # EPS/growth) routes to WORST_DISCOUNT so OverallScore ranks it at the
    # bottom instead of silently excluding it from the Value pillar average.
    lm: dict = {}
    gm: dict = {}
    if can_value:
        lm = lynch_metrics(price, eps, g, dy)
        row.update({f"Lynch_{k}": v for k, v in lm.items()})
        gm = graham_metrics(price, eps, g, aaa_yield)
        row.update({f"Graham_{k}": v for k, v in gm.items()})
    else:
        log.info(f"{ticker}: {row['Valuation_Input_Warning']} — valuation N/A (kept visible)")
        row["Lynch_Lynch_Status"] = "N/A"
        row["Graham_Graham_Status"] = "N/A"
        lm = {"Lynch_Discount_Pct": WORST_DISCOUNT}
        gm = {"Graham_Discount_Pct": WORST_DISCOUNT}

    # ── Graham defensive score ───────────────────────────────────────
    ds = graham_defensive_score(
        market_cap_b=mkt_cap_b,
        current_ratio=fund["current_ratio"],
        long_term_debt=fund["long_term_debt"],
        current_assets=fund["current_assets"],
        current_liabilities=fund["current_liabilities"],
        annual_eps=fund["annual_eps"],
        annual_dividends=fund["annual_dividends"],
        price=price,
        eps_3yr_avg=eps_3yr_avg,
        pb=pb,
    )
    row.update(ds)

    # ── Combined score ───────────────────────────────────────────────
    row["CombinedScore"] = combined_score(
        lm.get("Lynch_Discount_Pct") if can_value else None,
        gm.get("Graham_Discount_Pct") if can_value else None,
    )

    # ── Show? — at least one Buy signal ─────────────────────────────
    buy_signals = {"Strong Buy", "Buy", "Deep Buy"}
    lynch_buy = lm.get("Lynch_Status") in buy_signals or lm.get("Lynch_PEG_Band") in buy_signals
    graham_buy = gm.get("Graham_Status") in buy_signals
    row["Show"] = lynch_buy or graham_buy

    # ── Azqato scoring-model inputs (no AI) ─────────────────────────
    # Metric values only here; the score/tier are RELATIVE (percentile rank vs
    # the whole universe), so they are computed in one cross-sectional pass in
    # run_screener once every ticker is fetched. RSI and the 52-week position
    # are scorecard display only — the model does not score them.
    closes = fund.get("closes") or []
    row["azqato"] = {
        "revTTM": fund["az_rev_ttm"],
        "revFwd": fund["az_rev_fwd"],
        "epsTTM": fund["az_eps_ttm"],
        "epsFwd": fund["az_eps_fwd"],
        "peFwd": fund["az_pe_fwd"],
        "pegFwd": fund["az_peg_fwd"],
        "cash": fund["az_cash"],
        "debt": fund["az_debt"],
        "marketCap": fund["az_market_cap"],
        "rsi": wilder_rsi(closes),
        "pos_52w_pct": pct_of_52w_range(price, fund.get("low_52w"), fund.get("high_52w")),
    }

    # ── Wealthmatica checklist (4th gating system) — absolute, per ticker ──
    row["wealthmatica"] = _wealthmatica_from_statements(fund.get("income_stmt_df"), fund.get("cashflow_df"))

    # ── Analyst score (informational) — absolute, from the consensus in .info ──
    row["analysts"] = fund.get("analysts")

    # ── SA-style quant inputs (informational) — the rating is sector-relative,
    #    so run_screener grades them in one pass and drops this private key ──
    row["Industry"] = fund.get("industry")
    row["_saq"] = {"sector": fund.get("sector"), "covered": fund.get("sa_covered"), "metrics": _saquant_inputs(fund, row.get("DivYield_Pct"))}

    # ── Growth stability — fraction of years with positive EPS ───────
    # None when fewer than 3 years available (genuinely unknown, not zero).
    if len(valid_eps) >= 3:
        growth_stability = sum(1 for e in valid_eps if e > 0) / len(valid_eps)
    else:
        growth_stability = None

    # ── Trap gate (diagnostic-only value-trap trip-wire) ─────────────
    eps_stab_for_gate = _eps_stable_for_gate(fund["annual_eps"])
    trap_fcf_metric = fund["fcf_yield"] if fund.get("fcf_yield") is not None else fund["fcf_per_share"]
    is_trap, _cov_fraction = trap_gate(
        debt_equity=fund["debt_equity"],
        current_ratio=fund["current_ratio"],
        eps_stability=eps_stab_for_gate,
        fcf_per_share=trap_fcf_metric,
    )
    trap_reasons = _trap_reasons(fund["debt_equity"], fund["current_ratio"], eps_stab_for_gate, trap_fcf_metric)

    # ── Distress signals (Piotroski / Altman) ─────────────────────────
    inc_df = fund.get("income_stmt_df")
    bs_df = fund.get("balance_sheet_df")
    cf_df = fund.get("cashflow_df")
    piotroski_f = _compute_piotroski(inc_df, bs_df, cf_df)
    altman_z = _compute_altman_z(bs_df, inc_df) if _sector_allows(fund, "altman") else None

    # ── Screen-grade FCFF/WACC DCF ────────────────────────────────────
    dcf_result = None
    dcf_implied_growth = None
    dcf_reverse_converged = False
    dcf_growth_gap = None
    dcf_wacc = None
    wacc_detail = None
    wacc_guard = None
    dcf_terminal_growth = None
    dcf_price_currency = fund.get("price_currency")
    dcf_financial_currency = fund.get("financial_currency")
    dcf_currency_mismatch = _currency_mismatch(dcf_price_currency, dcf_financial_currency)
    dcf_base_fcff = _compute_base_fcff(fund.get("ocf"), fund.get("capex"), fund.get("interest_expense"), fund.get("tax_rate", DCF_DEFAULT_TAX_RATE))
    dcf_missing_inputs = []
    dcf_assumption_warnings = []

    if _sector_allows(fund, "dcf") and g is not None and not dcf_currency_mismatch:
        market_cap = mkt_cap_b * 1e9 if mkt_cap_b is not None else None
        diluted_shares = fund.get("diluted_shares") or fund.get("shares_now")
        if diluted_shares is None and market_cap is not None and price > 0:
            diluted_shares = market_cap / price

        wacc_inputs = {
            "risk-free rate": risk_free_rate,
            "market cap": market_cap,
            "total debt": fund.get("total_debt"),
            "cash": fund.get("cash"),
            "diluted shares": diluted_shares,
            "base FCFF": dcf_base_fcff,
        }
        dcf_missing_inputs = [name for name, value in wacc_inputs.items() if value is None]
        if not dcf_price_currency or not dcf_financial_currency:
            dcf_assumption_warnings.append("Currency metadata incomplete")
        if dcf_base_fcff is not None and dcf_base_fcff <= 0:
            dcf_assumption_warnings.append("Non-positive base FCFF")
        if fund.get("beta") is None:
            dcf_assumption_warnings.append("Beta unavailable; defaulted to 1.0")
        if fund.get("interest_expense") is None and (fund.get("total_debt") or 0) > 0:
            dcf_assumption_warnings.append("Interest expense unavailable; AAA debt cost used")

        wacc_detail = _estimate_screen_wacc(
            risk_free_rate_pct=risk_free_rate,
            aaa_yield_pct=aaa_yield,
            beta=fund.get("beta"),
            market_cap=market_cap,
            total_debt=fund.get("total_debt"),
            prior_total_debt=fund.get("prior_total_debt"),
            interest_expense=fund.get("interest_expense"),
            tax_rate=fund.get("tax_rate", DCF_DEFAULT_TAX_RATE),
        )
        if not dcf_missing_inputs and wacc_detail is not None:
            dcf_terminal_growth = max(0.0, min(g, DCF_TERMINAL_GROWTH_CAP))
            wacc_guard = _apply_screen_wacc_guardrail(
                calculated_wacc=wacc_detail["wacc"],
                risk_free_rate_pct=risk_free_rate,
                terminal_growth_pct=dcf_terminal_growth,
            )
            dcf_wacc = wacc_guard["wacc"]
            if wacc_guard["floor_applied"]:
                dcf_assumption_warnings.append(f"WACC guardrail applied ({wacc_guard['unfloored_wacc'] * 100.0:.2f}% to {dcf_wacc * 100.0:.2f}%)")
            if wacc_detail["debt_weight"] > DCF_HIGH_DEBT_WEIGHT:
                dcf_assumption_warnings.append("High leverage makes DCF equity value highly sensitive")
            try:
                dcf_g = max(g, DCF_GROWTH_FLOOR)
                dcf_result = _compute_fcff_dcf(
                    base_fcff=dcf_base_fcff,
                    initial_growth_pct=dcf_g,
                    wacc=dcf_wacc,
                    terminal_growth_pct=dcf_terminal_growth,
                    cash=fund["cash"],
                    total_debt=fund["total_debt"],
                    diluted_shares=diluted_shares,
                    price=price,
                )
                dcf_implied_growth, dcf_reverse_converged = _compute_fcff_reverse_dcf(
                    price=price,
                    base_fcff=dcf_base_fcff,
                    wacc=dcf_wacc,
                    terminal_growth_pct=dcf_terminal_growth,
                    cash=fund["cash"],
                    total_debt=fund["total_debt"],
                    diluted_shares=diluted_shares,
                )
                if dcf_implied_growth is not None and dcf_result is not None:
                    dcf_growth_gap = dcf_result["growth_used_pct"] - dcf_implied_growth
                if dcf_result is not None and dcf_result["value_low"] == 0:
                    dcf_assumption_warnings.append("Stressed DCF case implies zero common-equity value")
                if dcf_result is not None and dcf_result["terminal_value_pct"] > DCF_HIGH_TERMINAL_VALUE_PCT:
                    dcf_assumption_warnings.append(f"Terminal value exceeds {DCF_HIGH_TERMINAL_VALUE_PCT:.0f}% of EV")
            except ValueError as exc:
                log.warning(f"FCFF DCF error for {ticker}: {exc}")
    elif dcf_currency_mismatch:
        dcf_missing_inputs.append("compatible price and financial currencies")
        dcf_assumption_warnings.append(f"Currency mismatch ({dcf_price_currency} price vs {dcf_financial_currency} financials); DCF excluded")

    dcf_intrinsic = dcf_result["intrinsic_value"] if dcf_result else None
    dcf_discount_pct = dcf_result["discount_pct"] if dcf_result else None
    dcf_cyclical_flag = (fund.get("sector") in CYCLICAL_SECTORS) and _sector_allows(fund, "dcf")

    # Financial Services excluded from EV/EBIT + earnings yield (None, never zero)
    earnings_yield = fund.get("earnings_yield") if _sector_allows(fund, "earnings_yield") else None
    ev_ebit = fund.get("ev_ebit") if _sector_allows(fund, "ev_ebit") else None

    # ── OverallScore — 4-pillar informational composite ───────────────
    # Uses the already sentinel-routed Lynch/Graham discounts (WORST_DISCOUNT
    # for non-valuable names above), so those names reach here and score 0 on
    # the Value pillar's discount sub-group rather than being silently skipped.
    scores = overall_score(
        lynch_discount=lm.get("Lynch_Discount_Pct"),
        graham_discount=gm.get("Graham_Discount_Pct"),
        defensive_score=ds.get("DefensiveScore"),
        debt_equity=fund["debt_equity"],
        current_ratio=fund["current_ratio"],
        growth_g=g,
        growth_stability=growth_stability,
        aaa_yield=aaa_yield,
        fcf_yield=fund.get("fcf_yield"),
        earnings_yield=earnings_yield,
        shareholder_yield=fund.get("shareholder_yield"),
        roic=fund.get("roic"),
        dist_52w_low=fund.get("dist_52w_low"),
        dist_52w_high=fund.get("dist_52w_high"),
        dist_5y_low=fund.get("dist_5y_low"),
        weeks_since_52w_low=fund.get("weeks_since_52w_low"),
        weeks_since_5y_low=fund.get("weeks_since_5y_low"),
        piotroski_f=piotroski_f,
        altman_z=altman_z,
        dcf_discount_pct=dcf_discount_pct,
    )

    row["OverallScore"] = scores["overall"]
    row["score_value"] = scores["value"]
    row["score_value_discount"] = scores["value_discount"]
    row["score_value_yield"] = scores["value_yield"]
    row["score_value_price"] = scores["value_price"]
    row["score_quality"] = scores["quality"]
    row["score_growth"] = scores["growth"]
    row["score_safety"] = scores["safety"]
    row["coverage_pct"] = scores["coverage_pct"]
    row["Trap_Reasons"] = "; ".join(trap_reasons) or None

    # ── Distress signals + DCF — additive diagnostic/scoring columns ──
    row["Piotroski_F"] = piotroski_f  # int | None (no rounding)
    row["Altman_Z"] = round(float(altman_z), 2) if altman_z is not None else None
    row["DCF_Intrinsic_Value"] = round(float(dcf_intrinsic), 2) if dcf_intrinsic is not None else None
    row["DCF_Value_Low"] = _r2(dcf_result["value_low"]) if dcf_result else None
    row["DCF_Value_High"] = _r2(dcf_result["value_high"]) if dcf_result else None
    row["DCF_Discount_Pct"] = round(float(dcf_discount_pct), 2) if dcf_discount_pct is not None else None
    row["DCF_Implied_Growth"] = round(float(dcf_implied_growth), 2) if dcf_implied_growth is not None else None
    row["DCF_Growth_Used_Pct"] = _r2(dcf_result["growth_used_pct"]) if dcf_result else None
    row["DCF_Growth_Gap_Pct"] = round(float(dcf_growth_gap), 2) if dcf_growth_gap is not None else None
    row["DCF_WACC_Pct"] = round(dcf_wacc * 100.0, 2) if dcf_wacc is not None else None
    row["DCF_WACC_Unfloored_Pct"] = _r2(wacc_guard["unfloored_wacc"] * 100.0) if wacc_guard else None
    row["DCF_WACC_Floor_Applied"] = wacc_guard["floor_applied"] if wacc_guard else False
    row["DCF_Beta"] = _r2(wacc_detail["beta"]) if wacc_detail else None
    row["DCF_Cost_Equity_Pct"] = _r2(wacc_detail["cost_of_equity"] * 100.0) if wacc_detail else None
    row["DCF_PreTax_Cost_Debt_Pct"] = _r2(wacc_detail["pre_tax_cost_of_debt"] * 100.0) if wacc_detail else None
    row["DCF_Debt_Weight_Pct"] = _r2(wacc_detail["debt_weight"] * 100.0) if wacc_detail else None
    row["DCF_Terminal_Growth_Pct"] = _r2(dcf_terminal_growth)
    row["DCF_Terminal_Value_Pct"] = _r2(dcf_result["terminal_value_pct"]) if dcf_result else None
    row["DCF_Base_FCFF_B"] = _r2(dcf_base_fcff / 1e9) if dcf_base_fcff is not None else None
    row["DCF_Price_Currency"] = dcf_price_currency
    row["DCF_Financial_Currency"] = dcf_financial_currency
    row["DCF_Currency_Mismatch"] = dcf_currency_mismatch
    row["DCF_Method"] = "FCFF screen-grade" if dcf_result else None
    row["DCF_Data_Warning"] = "; ".join((["Missing " + ", ".join(dcf_missing_inputs)] if dcf_missing_inputs else []) + dcf_assumption_warnings) or None
    row["dcf_reverse_converged"] = dcf_reverse_converged
    row["DCF_Cyclical_Flag"] = dcf_cyclical_flag
    row["score_piotroski_sub"] = scores["piotroski"]
    row["score_altman_sub"] = scores["altman"]
    row["score_dcf_discount_sub"] = scores["dcf_discount"]

    # ── Sector + price signals + fundamental factors ──────────────────
    row["Name"] = fund.get("name")
    row["Sector"] = fund["sector"]
    row["Dist_52w_High_Pct"] = _r2(fund["dist_52w_high"])
    row["Dist_52w_Low_Pct"] = _r2(fund["dist_52w_low"])
    row["Dist_5y_Low_Pct"] = _r2(fund["dist_5y_low"])
    row["Weeks_Since_52w_Low"] = _r2(fund["weeks_since_52w_low"])
    row["Weeks_Since_5y_Low"] = _r2(fund["weeks_since_5y_low"])
    row["short_history"] = fund["short_history"]
    row["FCF_Yield_Pct"] = _r2(fund["fcf_yield"])
    row["EV_EBIT"] = _r2(ev_ebit)
    row["Earnings_Yield_Pct"] = _r2(earnings_yield)
    row["ROIC_Pct"] = _r2(fund["roic"])
    row["Shareholder_Yield_Pct"] = _r2(fund["shareholder_yield"])
    row["shareholder_yield_partial"] = fund["shareholder_yield_partial"]

    # ── Nested scores block (mirrors row["azqato"] — dict-valued DataFrame
    #    column, serializes cleanly via df.to_json(orient="records")) ──────
    row["scores"] = {
        "overall": scores["overall"],
        "value": scores["value"],
        "value_discount": scores["value_discount"],
        "value_yield": scores["value_yield"],
        "value_price": scores["value_price"],
        "quality": scores["quality"],
        "growth": scores["growth"],
        "safety": scores["safety"],
        "coverage_pct": scores["coverage_pct"],
        "trap": is_trap,
        "piotroski": scores["piotroski"],
        "altman": scores["altman"],
        "dcf_discount": scores["dcf_discount"],
    }

    return row


def run_screener(universe: pd.DataFrame, aaa_yield: float, risk_free_rate: float | None = None) -> pd.DataFrame:
    results = []
    below_floor = 0
    total = len(universe)
    for i, row in universe.iterrows():
        ticker = row["ticker"]
        log.info(f"[{i + 1}/{total}] Processing {ticker}...")
        # The Total US size floor, for names that pool alone brought in. An
        # unknown cap is not a small one: that name is screened.
        finnhub = None
        if _row_indexes(row["indexes"]) == {TOTAL_MARKET_POOL}:
            finnhub = get_finnhub_metrics(ticker)
            cap_m = _safe_float(finnhub.get("marketCapitalization"))
            if cap_m is not None and cap_m < TOTAL_MARKET_MIN_CAP_M:
                below_floor += 1
                continue
        # One name with a surprise data shape must not abort the others:
        # it becomes a visible error row, and the write_json publish guards
        # still abort the run if such rows are widespread.
        try:
            result = process_ticker(ticker, aaa_yield, risk_free_rate, finnhub=finnhub)
        except Exception as exc:
            log.exception(f"{ticker}: processing failed")
            result = {
                "Ticker": ticker,
                "Error": f"Processing failed: {type(exc).__name__}: {exc}",
                # Asserted, not observed — conservative: the crash row counts
                # AGAINST the Finnhub-coverage publish guard, never for it.
                "Provider_Finnhub_OK": False,
            }
        result["Indexes"] = row["indexes"]
        results.append(result)
    log.info(f"Total US size floor: {below_floor} names under ${TOTAL_MARKET_MIN_CAP_M / 1000:g}B skipped; {len(results)} screened")

    # ── Azqato relative scoring — one cross-sectional pass ──────────────
    # The model ranks every metric against the loaded peers, so it can only run
    # once the whole universe is fetched. Error rows (no price) carry no azqato
    # block and are excluded from the peer pool; loss-makers stay in and rank.
    scorable = {r["Ticker"]: r["azqato"] for r in results if "azqato" in r}
    scored = azqato_score_all(scorable)
    for r in results:
        if "azqato" in r:
            r["azqato"].update(scored[r["Ticker"]])
    tier_counts = pd.Series([s["tier"] for s in scored.values()]).value_counts().to_dict()
    log.info(f"Azqato tiers over {len(scorable)} names: {tier_counts}")

    # ── Per-pool cross-sections — SCORECARD DISPLAY ONLY ────────────────
    # The model is relative, so a stock's score depends on who it is ranked
    # against: azqato's own screener loads ONE pool at a time, which is why the
    # same name scores differently in his Nasdaq 100 view than in his S&P 500
    # view. The grid, the tier, and the four-system pass gate all stay on the
    # pooled cross-section above (this fork screens one merged universe by
    # design); these per-pool scores exist so a name can be reconciled against
    # whichever of his views it appears in. Deliberately lean — score and tier
    # only, no parts/pctiles, so the extra cross-sections cost little JSON.
    # Not Total US: the merged cross-section above is that pool plus a handful
    # of curated names, so its own rank would repeat the tier.
    for name in INDEX_NAMES:
        if name == TOTAL_MARKET_POOL:
            continue
        members = {r["Ticker"]: r["azqato"] for r in results if "azqato" in r and name in _row_indexes(r.get("Indexes"))}
        if not members:
            log.warning(f"Azqato per-pool scoring: no scorable members for {name}")
            continue
        pool_scored = azqato_score_all(members)
        for r in results:
            pool = pool_scored.get(r["Ticker"])
            if pool is not None:
                r["azqato"].setdefault("byIndex", {})[name] = {"score": pool["score"], "tier": pool["tier"]}
        log.info(f"  → {name}: re-scored {len(members)} names as their own cross-section")

    # ── SA-style quant rating (saquant.py) — INFORMATIONAL, never gated ──
    # Sector-relative like Seeking Alpha's own, so one cross-sectional pass.
    # Feeds the Alpha Picks emulator ledger (write_json) and a Scorecard panel.
    sa_inputs = {r["Ticker"]: r.pop("_saq") for r in results if "_saq" in r}
    sa_rated = sa_quant_all(sa_inputs)
    for r in results:
        q = sa_rated.get(r["Ticker"])
        if q is not None:
            q.pop("metricPctiles")
            r["saQuant"] = q
    rating_counts = pd.Series([q["rating"] for q in sa_rated.values()]).value_counts(dropna=False).to_dict()
    log.info(f"SA-style ratings over {len(sa_rated)} names: {rating_counts}")

    df = pd.DataFrame(results)
    # Sort by OverallScore descending (best opportunities first); fall back to
    # the legacy CombinedScore sort for any row the new engine couldn't score.
    if "OverallScore" in df.columns:
        df = df.sort_values("OverallScore", ascending=False, na_position="last")
    elif "CombinedScore" in df.columns:
        df = df.sort_values("CombinedScore", ascending=False, na_position="last")
    return df


# ═════════════════════════════════════════════
# MAIN
# ═════════════════════════════════════════════

OUTPUT_PATH = Path("web/public/data/results.json")
STATS_PATH = Path("web/public/data/stats.json")
SELECTIONS_PATH = Path("web/public/data/picks.json")  # selections.py ledger v3 (selections.json was v2)
ALPHAPICKS_PATH = Path("web/public/data/alphapicks.json")  # alphapicks.py emulator ledger
SNAPSHOTS_DIR = Path("web/public/data/snapshots")
SNAPSHOTS_INDEX = SNAPSHOTS_DIR / "index.json"

MIN_VALID_ROWS = 100  # abort the publish if fewer real (non-error) rows than this
MIN_VALID_FRACTION = 0.60  # ... or if fewer than this fraction of rows are valid
MIN_FINNHUB_VALID_FRACTION = 0.60  # ... or if fewer than this fraction have live Finnhub data
MIN_DCF_ROWS = 100  # ... or if fewer than this many rows carry a complete FCFF DCF
MIN_SAQUANT_ROWS = 100  # below this many SA-style ratings the Alpha Picks emulator is not advanced (an estimates outage would end every streak)
MIN_WEALTHMATICA_ROWS = 100  # ... or if fewer than this many rows carry a Wealthmatica verdict (a statements outage)

# [ASSUMED] — no empirical anchor; low_safety_count flags rows the Safety
# pillar considers distressed, surfaced in stats.json for monitoring.
LOW_SAFETY_THRESHOLD = 30.0


def _is_first_weekday_of_month(day) -> bool:
    """True only for the first Monday-Friday date in `day`'s month (monthly snapshot gate)."""
    first = day.replace(day=1)
    weekend_offset = 7 - first.weekday() if first.weekday() > 4 else 0
    return day == first + timedelta(days=weekend_offset)


def _compute_stats(df: pd.DataFrame) -> dict:
    """
    Universe-level aggregate stats for a future stats page. Pure DataFrame
    transform -- no I/O. Columns not present in `df` (e.g. in unit-test
    fixtures populating only a subset of fields) are treated as entirely
    absent rather than raising.
    """
    universe_count = len(df)

    show_col = df["Show"] if "Show" in df.columns else None
    buy_signal_count = int(show_col.fillna(False).astype(bool).sum()) if show_col is not None else 0

    safety_col = df["score_safety"] if "score_safety" in df.columns else None
    low_safety_count = int((safety_col.dropna() < LOW_SAFETY_THRESHOLD).sum()) if safety_col is not None else 0

    buckets = {"0_20": 0, "20_40": 0, "40_60": 0, "60_80": 0, "80_100": 0}
    overall_col = df["OverallScore"] if "OverallScore" in df.columns else None
    if overall_col is not None:
        for v in overall_col.dropna():
            if v < 20:
                buckets["0_20"] += 1
            elif v < 40:
                buckets["20_40"] += 1
            elif v < 60:
                buckets["40_60"] += 1
            elif v < 80:
                buckets["60_80"] += 1
            else:
                buckets["80_100"] += 1

    pillar_averages = {}
    for pillar, col_name in (("value", "score_value"), ("quality", "score_quality"), ("growth", "score_growth"), ("safety", "score_safety")):
        col = df[col_name] if col_name in df.columns else None
        vals = col.dropna() if col is not None else None
        pillar_averages[pillar] = round(float(vals.mean()), 2) if vals is not None and len(vals) > 0 else None

    breakdown = []
    if "Sector" in df.columns:
        tmp = df.copy()
        tmp["_sector"] = tmp["Sector"].fillna("Unknown").replace("", "Unknown")
        for sector_name, group in tmp.groupby("_sector"):
            overall_vals = group["OverallScore"].dropna() if "OverallScore" in group.columns else None
            avg_score = round(float(overall_vals.mean()), 2) if overall_vals is not None and len(overall_vals) > 0 else None
            buy_count = int(group["Show"].fillna(False).astype(bool).sum()) if "Show" in group.columns else 0
            breakdown.append({"sector": sector_name, "count": int(len(group)), "avg_score": avg_score, "buy_signal_count": buy_count})
        breakdown.sort(key=lambda b: b["count"], reverse=True)

    cov_col = df["coverage_pct"] if "coverage_pct" in df.columns else None
    cov_vals = cov_col.dropna() if cov_col is not None else None
    coverage_stats = {"avg_coverage_pct": round(float(cov_vals.mean()), 2) if cov_vals is not None and len(cov_vals) > 0 else None}
    finnhub_col = df["Provider_Finnhub_OK"] if "Provider_Finnhub_OK" in df.columns else None
    finnhub_ok_rows = int(finnhub_col.fillna(False).astype(bool).sum()) if finnhub_col is not None else 0
    coverage_stats["finnhub_ok_rows"] = finnhub_ok_rows
    coverage_stats["finnhub_coverage_pct"] = round(finnhub_ok_rows / len(df) * 100.0, 2) if len(df) else None
    for key, col_name in (
        ("tickers_with_piotroski", "Piotroski_F"),
        ("tickers_with_altman", "Altman_Z"),
        ("tickers_with_dcf", "DCF_Intrinsic_Value"),
        ("tickers_with_fcf_yield", "FCF_Yield_Pct"),
    ):
        col = df[col_name] if col_name in df.columns else None
        coverage_stats[key] = int(col.notna().sum()) if col is not None else 0
    wm_col = df["wealthmatica"] if "wealthmatica" in df.columns else None
    wm_verdicts = [wm.get("pass") for wm in wm_col if isinstance(wm, dict)] if wm_col is not None else []
    coverage_stats["tickers_with_wealthmatica_verdict"] = sum(1 for v in wm_verdicts if v is not None)
    coverage_stats["wealthmatica_pass_count"] = sum(1 for v in wm_verdicts if v is True)
    an_col = df["analysts"] if "analysts" in df.columns else None
    coverage_stats["tickers_with_analyst_score"] = (
        sum(1 for a in an_col if isinstance(a, dict) and a.get("score") is not None) if an_col is not None else 0
    )
    saq_col = df["saQuant"] if "saQuant" in df.columns else None
    saq_ratings = [q.get("rating") for q in saq_col if isinstance(q, dict)] if saq_col is not None else []
    coverage_stats["saquant_rating_counts"] = {k: saq_ratings.count(k) for k in SA_RATINGS}
    coverage_stats["saquant_unrated"] = sum(1 for v in saq_ratings if v is None)

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "universe_count": universe_count,
        "buy_signal_count": buy_signal_count,
        "low_safety_count": low_safety_count,
        "score_distribution": buckets,
        "pillar_averages": pillar_averages,
        "sector_breakdown": breakdown,
        "coverage_stats": coverage_stats,
    }


def _validate_output_dataframe(df: pd.DataFrame) -> dict:
    """Reject structurally complete-looking output that is not decision-useful."""
    total_rows = len(df)
    if total_rows < MIN_VALID_ROWS:
        raise ValueError(f"Only {total_rows} rows produced; minimum total is {MIN_VALID_ROWS}")

    required_columns = {
        "Ticker", "Price", "OverallScore", "Error", "Provider_Finnhub_OK",
        "DCF_Intrinsic_Value", "DCF_Value_Low", "DCF_Value_High",
        "DCF_WACC_Pct", "DCF_Terminal_Growth_Pct", "DCF_Terminal_Value_Pct",
        "wealthmatica",
    }
    missing_columns = sorted(required_columns - set(df.columns))
    if missing_columns:
        raise ValueError(f"Output is missing required columns: {', '.join(missing_columns)}")

    ticker_values = df["Ticker"].fillna("").astype(str).str.strip()
    missing_ticker_count = int(ticker_values.eq("").sum())
    if missing_ticker_count:
        raise ValueError(f"Output contains {missing_ticker_count} blank ticker rows")

    duplicate_count = int(ticker_values.duplicated().sum())
    if duplicate_count:
        raise ValueError(f"Output contains {duplicate_count} duplicate ticker rows")

    error_col = df["Error"] if "Error" in df.columns else pd.Series([None] * total_rows)
    valid_mask = error_col.isna() & df["OverallScore"].notna()
    valid_rows = int(valid_mask.sum())
    valid_fraction = valid_rows / total_rows if total_rows else 0.0
    if valid_rows < MIN_VALID_ROWS:
        raise ValueError(f"Only {valid_rows} valid scored rows produced; minimum is {MIN_VALID_ROWS}")
    if valid_fraction < MIN_VALID_FRACTION:
        raise ValueError(f"Only {valid_fraction:.1%} of rows are valid and scored; minimum is {MIN_VALID_FRACTION:.0%}")

    finnhub_rows = int(df["Provider_Finnhub_OK"].eq(True).sum())
    finnhub_fraction = finnhub_rows / total_rows if total_rows else 0.0
    if finnhub_fraction < MIN_FINNHUB_VALID_FRACTION:
        raise ValueError(f"Only {finnhub_fraction:.1%} of rows have valid Finnhub data; minimum is {MIN_FINNHUB_VALID_FRACTION:.0%}")

    dcf_rows = df[error_col.isna() & df["DCF_Intrinsic_Value"].notna()].copy()
    dcf_count = len(dcf_rows)
    if dcf_count < MIN_DCF_ROWS:
        raise ValueError(f"Only {dcf_count} valid FCFF DCF rows produced; minimum is {MIN_DCF_ROWS}")
    if bool((dcf_rows["DCF_Intrinsic_Value"] <= 0).any()):
        raise ValueError("FCFF DCF output contains non-positive intrinsic values")

    range_columns = ["DCF_Value_Low", "DCF_Intrinsic_Value", "DCF_Value_High"]
    missing_range_count = int(dcf_rows[range_columns].isna().any(axis=1).sum())
    if missing_range_count:
        raise ValueError(f"FCFF DCF output contains {missing_range_count} incomplete ranges")
    invalid_range_count = int(((dcf_rows["DCF_Value_Low"] > dcf_rows["DCF_Intrinsic_Value"]) | (dcf_rows["DCF_Value_High"] < dcf_rows["DCF_Intrinsic_Value"])).sum())
    if invalid_range_count:
        raise ValueError(f"FCFF DCF output contains {invalid_range_count} misordered ranges")

    invalid_rate_count = int((dcf_rows["DCF_WACC_Pct"] <= dcf_rows["DCF_Terminal_Growth_Pct"]).sum())
    if invalid_rate_count:
        raise ValueError(f"FCFF DCF output contains {invalid_rate_count} rows with WACC at or below terminal growth")
    invalid_terminal_count = int(((dcf_rows["DCF_Terminal_Value_Pct"] < 0) | (dcf_rows["DCF_Terminal_Value_Pct"] > 100)).sum())
    if invalid_terminal_count:
        raise ValueError(f"FCFF DCF output contains {invalid_terminal_count} invalid terminal-value shares")

    # A verdict needs enough statement lines (wealthmatica.MIN_APPLICABLE). A
    # statements outage leaves every row without one, which would fail the
    # whole universe on the 4th screen and wipe out "passes 4 of 4".
    wealthmatica_rows = int(sum(
        1 for err, wm in zip(error_col, df["wealthmatica"])
        if pd.isna(err) and isinstance(wm, dict) and wm.get("pass") is not None
    ))
    if wealthmatica_rows < MIN_WEALTHMATICA_ROWS:
        raise ValueError(f"Only {wealthmatica_rows} rows carry a Wealthmatica verdict; minimum is {MIN_WEALTHMATICA_ROWS}")

    return {
        "total_rows": total_rows,
        "valid_rows": valid_rows,
        "valid_fraction": valid_fraction,
        "finnhub_rows": finnhub_rows,
        "finnhub_fraction": finnhub_fraction,
        "dcf_rows": dcf_count,
        "wealthmatica_rows": wealthmatica_rows,
    }


def write_json(df: pd.DataFrame, spy_price: float | None = None) -> None:
    # Two independent legacy publish guards (row-count based) plus the richer
    # _validate_output_dataframe checks (required columns, blank/duplicate
    # tickers, Finnhub coverage fraction, FCFF DCF row-quality) below --
    # together they catch a total fetch outage, a growth-feed outage that
    # leaves every name visible-but-N/A, AND a degraded/malformed DCF run.
    n_valid = int(df["Error"].isna().sum()) if "Error" in df.columns else len(df)
    n_valued = int((df["Lynch_Lynch_Status"].fillna("N/A") != "N/A").sum()) if "Lynch_Lynch_Status" in df.columns else 0
    if n_valid < MIN_VALID_ROWS or n_valued < MIN_VALID_ROWS:
        log.error(
            f"Degraded run — {n_valid} non-error rows, {n_valued} with a valuation, "
            f"of {len(df)} processed (minimum {MIN_VALID_ROWS} each) — aborting JSON write"
        )
        sys.exit(1)

    try:
        validation = _validate_output_dataframe(df)
    except ValueError as exc:
        log.error(f"Aborting JSON write: {exc}")
        sys.exit(1)
    log.info(
        f"Output validation passed: {validation['valid_rows']}/{validation['total_rows']} valid scored rows "
        f"({validation['valid_fraction']:.1%}); Finnhub {validation['finnhub_fraction']:.1%}; "
        f"FCFF DCF {validation['dcf_rows']} rows; Wealthmatica verdicts {validation['wealthmatica_rows']} rows"
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    rows = json.loads(df.to_json(orient="records"))
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Selection ledger: record the price of every name's first run at each pass
    # level (exactly 1, 2, 3, 4 screens), then attach its picks to its row.
    # screen.yml seeds the previous ledger from the data branch; with none
    # there, this run starts it.
    try:
        ledger = selections.load_ledger(SELECTIONS_PATH)
        if ledger is None:
            log.warning(f"No selection ledger at {SELECTIONS_PATH} -- starting a new one with this run")
            ledger = selections.empty_ledger()
        ledger = selections.update_ledger(ledger, rows, generated_at)
    except ValueError as exc:
        log.error(f"Aborting JSON write: selection ledger: {exc}")
        sys.exit(1)
    selections.annotate_rows(rows, ledger)

    # Alpha Picks emulator: SA's published pick rules applied to the SA-style
    # rating, carried run to run on the data branch like the selection ledger.
    # A run where the rating mostly failed (an estimates outage) leaves it
    # untouched rather than ending every Strong Buy streak.
    try:
        ap_ledger = alphapicks.load_ledger(ALPHAPICKS_PATH)
        if ap_ledger is None:
            log.warning(f"No Alpha Picks emulator ledger at {ALPHAPICKS_PATH} -- starting a new one with this run")
            ap_ledger = alphapicks.empty_ledger()
        rated = sum(1 for r in rows if (r.get("saQuant") or {}).get("rating"))
        if rated >= MIN_SAQUANT_ROWS:
            ap_ledger = alphapicks.update_ledger(ap_ledger, rows, generated_at, spy_price)
        else:
            log.error(f"Only {rated} rows carry an SA-style rating (minimum {MIN_SAQUANT_ROWS}) -- Alpha Picks emulator not advanced this run")
    except ValueError as exc:
        log.error(f"Aborting JSON write: Alpha Picks emulator ledger: {exc}")
        sys.exit(1)
    alphapicks.annotate_rows(rows, ap_ledger, generated_at)

    payload = {
        "generated_at": generated_at,
        "rows": rows,
        "alphaPicks": alphapicks.summary(ap_ledger, rows, spy_price),
    }
    OUTPUT_PATH.write_text(
        json.dumps(payload, separators=(",", ":")),
        encoding="utf-8",
    )
    log.info(f"Results written to {OUTPUT_PATH} ({len(rows)} rows)")
    selections.save_ledger(SELECTIONS_PATH, ledger)
    log.info(f"Selection ledger written to {SELECTIONS_PATH} ({len(ledger['tickers'])} names ever picked)")
    alphapicks.save_ledger(ALPHAPICKS_PATH, ap_ledger)
    log.info(f"Alpha Picks emulator written to {ALPHAPICKS_PATH} ({len(ap_ledger['open'])} open, {len(ap_ledger['closed'])} closed)")

    stats = _compute_stats(df)
    STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATS_PATH.write_text(json.dumps(stats, separators=(",", ":")), encoding="utf-8")
    log.info(f"Stats written to {STATS_PATH}")


def update_snapshot_manifest(filename: str) -> None:
    """
    Append `filename` to the snapshots/index.json manifest. Ensures
    SNAPSHOTS_DIR exists, loads the existing manifest (or starts a fresh
    {"snapshots": []} one), appends `filename` if not already present, sorts,
    writes back compact.

    NOT called during normal screener runs — snapshots are monthly, driven by
    the "first weekday of month" check in .github/workflows/screen.yml, which
    invokes this only when that condition is met, and only after restoring any
    prior snapshot files from the `data` branch into this working tree first
    (the `data` branch is force-pushed as a single flat commit each run, so
    snapshots must ride forward as files inside that commit, not as branch
    history).
    """
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    if SNAPSHOTS_INDEX.exists():
        manifest = json.loads(SNAPSHOTS_INDEX.read_text(encoding="utf-8"))
    else:
        manifest = {"snapshots": []}
    if filename not in manifest["snapshots"]:
        manifest["snapshots"].append(filename)
    manifest["snapshots"].sort()
    SNAPSHOTS_INDEX.write_text(
        json.dumps(manifest, separators=(",", ":")),
        encoding="utf-8",
    )
    log.info(f"Snapshot manifest updated: {filename} ({SNAPSHOTS_INDEX})")


BENCHMARK_TICKER = "SPY"  # the Alpha Picks benchmark (SA: "an equal amount of SPY")


def fetch_benchmark_price() -> float | None:
    """SPY's last price for the Alpha Picks emulator's benchmark lots. None on
    failure, logged: the emulator then defers that run's pick (a lot with no
    benchmark could never be compared) instead of the whole publish failing."""
    def _fetch():
        price = _safe_float(getattr(yf.Ticker(BENCHMARK_TICKER).fast_info, "last_price", None))
        if price is None:
            raise ValueError("no last_price in fast_info")
        return price
    try:
        return _call_with_retries(_fetch, what=f"yfinance price {BENCHMARK_TICKER}")
    except Exception as exc:
        log.error(f"{BENCHMARK_TICKER} price unavailable -- the Alpha Picks emulator makes no pick this run: {exc}")
        return None


def main():
    log.info("═══ Lynch & Graham Screener Starting ═══")

    # 1. Build universe
    universe = get_universe()

    # 2. Fetch market discount-rate anchors + preflight Finnhub access
    aaa_yield = fetch_aaa_yield()
    risk_free_rate = fetch_risk_free_rate()
    _validate_finnhub_access()

    # 3. Process all tickers
    results_df = run_screener(universe, aaa_yield, risk_free_rate)

    # 4. Write JSON output
    write_json(results_df, fetch_benchmark_price())

    log.info("═══ Done ═══")
    log.info(f"Total tickers processed: {len(results_df)}")
    if "Show" in results_df.columns:
        log.info(f"Rows with Buy signals:   {results_df['Show'].astype(str).eq('True').sum()}")
    else:
        log.info("Rows with Buy signals:   0 (no tickers passed valuation filters)")


if __name__ == "__main__":
    main()
