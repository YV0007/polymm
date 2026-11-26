"""The frozen evaluation contract of the fair-value harness (Notion "Phase 1 plan — the harness", D-054).

Everything the judge depends on lives here as a constant, and `config_hash()` is written into every
output. Why a hash: a feature batch is accepted only against the judge it was promised; a run scored
under a different contract must refuse to compare itself with an earlier one (E18).

Units: seconds for time, log-odds for the mid, basis points for BTC moves, cents for prices.
"""
from __future__ import annotations

import hashlib
import json
import math

FREEZE_DATE = "2026-11-20"

# ---- clock and horizons (A1, A3) ----------------------------------------------------------------
STEP_S = 0.1  # the receive-clock grid of the event table (S0 clock, D-044)
HORIZONS_S = (0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 30.0, 60.0)
HORIZON_STEPS = tuple(int(round(h / STEP_S)) for h in HORIZONS_S)
QUOTE_HORIZONS_S = (0.25, 1.0)  # where the acceptance rule and the D13 check look (D14)

# ---- the event table (A1, A2, A4) ---------------------------------------------------------------
WINDOW_S = 900  # btc_15m contract length
EDGE_S = (30, 60)  # first 30 s of a window excluded; last 60 s kept out of the fit and scored apart (D10)
BOOK_MAX_AGE_S = 10.0  # a book quote older than this is "unknown", not stale-but-usable
SPOT_MAX_AGE_S = 2.0  # same for the BTC reference quote, perp or spot (S0: p50 staleness is ~130 ms; 2 s is a pipe incident)
# Why the BTC source is a frozen constant (D-066): every feature and the Kalman benchmark are built from lnB, so a run
# on another reference series is another contract and must not compare itself with an earlier one (E18, the hash).
# "perp" = Binance USDT-M futures bookTicker (feeds/tables/binance_perp_bbo; co-leads price discovery, D-048);
# "spot" = Binance spot bookTicker (spot/spot_quotes; the only series back to 11-07, follows the perp by ~25 ms).
# "composite" = the equal-weight composite of the Binance, OKX and Bybit perps' 100 ms increments (D-070, composite.py):
# the source since D-071 (2026-11-26); the perp is the control (`--btc-source perp`, scored on the same jump rows).
BTC_SOURCE = "composite"
_BTC_SOURCES = ("perp", "spot", "composite")
# The composite's own settings. Why outside `frozen()` unless the source is the composite: adding a constant changes
# every hash, and the perp and spot contracts (f3ac9ff9dd79, 7698048c702f) must keep theirs; under the composite the
# settings enter the hash as COMPOSITE, so equal and precision weights, or two and three venues, are different contracts.
# Why equal weights (D-071): the noise variances differ by 1.5–1.6× at most, so precision weights could cut the composite's
# noise by ~4 % at best, and weights fitted on yesterday miss by about that; equal won 9/9 vs 8/9 days. To revisit (Daily plan).
_COMPOSITE = {"venues": ("binance_perp_bbo", "okx_bbo", "bybit_book"), "weights": "equal", "stale_s": 0.7, "noise_floor": 0.02}
_COMPOSITE_WEIGHTS = ("equal", "precision")
# The series the jump rows (|1 s move| ≥ JUMP_ROW_BP) and the jump days (most 1 s moves ≥ JUMP_DAY_BP) are selected on.
# Why separate from the BTC source (2026-11-26, research/fv_composite.md caveat 1): a block selected on the candidate's own
# series is a different row set per candidate (the composite flags 2–6 % fewer rows than the perp, because less venue noise
# crosses 1 bp), so jump-block errors of two sources were not comparable. "same" keeps the old behaviour and the old hashes;
# a series name fixes the selection to that series for every source and enters the hash as JUMP_REF (with COMPOSITE when
# it is the composite), so a run says which rows it was scored on. Only the selection moves: lnB and every feature stay
# on the BTC source. A reference equal to the source is the same contract as "same" (same rows, same hash). Production
# rule (D-071): the composite is the reference for every run, so a perp control is scored on the composite's jump rows.
_JUMP_REF = "composite"
_JUMP_REFS = ("same", "perp", "composite")
RECONNECT_WARMUP_S = 2.0  # rows within 2 s after a connection change are catch-up frames (grid.py WARMUP_S)
P_CLIP = 1e-3  # log-odds of 0 or 1 is infinite; the venue's own range is [0.001, 0.999]
FIT_P_BAND = (0.05, 0.95)  # rows enter the FIT only with the mid inside this band; the judge scores every valid row
QUIET_KEEP = 1.0  # A4: fraction of quiet rows (|2 s BTC move| < QUIET_BP) kept, weight 1/QUIET_KEEP; 1.0 = keep all
QUIET_BP = 0.5
PRE_DAY_S = 1200  # seconds of the previous day loaded for the σ warm-up and the gap window

# ---- the gap (B5) -------------------------------------------------------------------------------
GAP_WINDOW_S = 2.0  # W: BTC's move over the last W seconds minus the book's own move (research/fv_gap_feature.md §3.4)
GAP_WINDOW_SENSITIVITY_S = (1.0, 2.0, 5.0)
SIGMA_WINDOW_S = 900  # trailing realized-variance window of 1 s BTC log returns (placeholder, volatility work later)
SIGMA_MIN_OBS = 450
TWAP_D = 3  # the settlement TWAP averages Chainlink [T − d − 59, T − d] (D-049)
TWAP_LEN = 60

# ---- the fitting machine (C6, C7) ---------------------------------------------------------------
SPEEDS_S = (0.1, 0.3, 1.0, 5.0, 30.0)  # θ_k of the relaxation blocks φ_k(h) = 1 − exp(−h/θ_k)
HUBER_C = 1.345
LAMBDA_GRID = (0.0, 1e-4, 1e-3, 1e-2, 1e-1, 1.0)  # per unit of total row weight, on standardised features
PRELIM_LAMBDA = 1e-3  # the ridge that produces the residuals for the one-step Huber weights
FREE_FIT_LAMBDA = 1e-4

# ---- the judge (D10–D14) ------------------------------------------------------------------------
MIN_TRAIN_DAYS = 2
JUMP_ROW_BP = 1.0  # a row is a jump row if |BTC log return over the last 1 s| ≥ 1 bp (the S1 event)
JUMP_DAY_BP = 5.0  # jump days: the JUMP_DAYS_N days with the most 1 s BTC moves ≥ 5 bp
JUMP_DAYS_N = 3
MOVE_BUCKETS_BP = (0.0, 0.5, 1.0, 2.0, 5.0, math.inf)  # |1 s BTC move| buckets for the breakdowns
TAU_BUCKETS_S = ((60, 120), (120, 300), (300, 600), (600, 870))  # time to expiry
SESSIONS_UTC = (("asia", 0, 8), ("europe", 8, 13), ("us", 13, 21), ("late", 21, 24))
CAPTURE_HORIZONS_S = (1.0, 5.0, 30.0)
TICK = 0.01  # the 1 ¢ grid of the tick layer (E15); a predicted move counts when it crosses half a tick
HAC_BLOCK_S = 120.0  # batch-means standard error block (overlapping 60 s targets are inside one block)
THEO_T50_S = 0.4  # benchmark (b): the S1 half-time, pass-through 1, nothing fitted
THEO_PASS = 1.0
KALMAN_KAPPA = (0.03, 0.06, 0.1, 0.16, 0.25, 0.4)  # absorption per 100 ms step; 0.16 ↔ t50 = 400 ms
KALMAN_GAIN = (0.05, 0.15, 0.3, 0.5, 0.8)  # steady-state Kalman gain on the book's own move
KALMAN_PASS = (0.6, 0.8, 1.0)  # pass-through of the BTC input
# D14 tiers (research/fv_judge.md §2): sign test at the 5 % binomial level; t ≥ T_CLEAR ships, T_MARGINAL
# ships only when the candidate adds no parameter
T_CLEAR = math.sqrt(13)
T_MARGINAL = 2.0
SIGN_ALPHA = 0.05
D13_WEIGHTINGS = ("W1_none", "W2_horizon", "W3_horizon_huber")
# Why two named weightings (D-062): the scored model is what D14 judges; the side model is fitted from the same
# statistics and scored beside it, so the Huber question is answered on forward days, not by rerunning the past
SCORED_WEIGHTING = "W2_horizon"  # 1/σ_h² horizon weights, squared loss
SIDE_WEIGHTING = "W3_horizon_huber"  # 1/σ_h² + one-step Huber, reported as "W3"



def set_btc_source(source: str, weights: str | None = None, venues: tuple[str, ...] | None = None) -> None:
    """Switch the BTC reference series for this process (CLI `--btc-source`); the hash follows, so the cache keys,
    `run.json` and the report all say which series produced them. `weights` / `venues` set the composite's contract."""
    if source not in _BTC_SOURCES:
        raise ValueError(f"btc_source must be one of {_BTC_SOURCES}, got {source!r}")
    globals()["BTC_SOURCE"] = source
    if weights is not None:
        if weights not in _COMPOSITE_WEIGHTS:
            raise ValueError(f"composite weights must be one of {_COMPOSITE_WEIGHTS}, got {weights!r}")
        _COMPOSITE["weights"] = weights
    if venues is not None:
        if len(venues) < 2:
            raise ValueError("a composite needs at least two venues")
        _COMPOSITE["venues"] = tuple(venues)


def composite() -> dict:
    """The composite's settings (venues in weight-anchor order: the first is the level anchor)."""
    return dict(_COMPOSITE)


def set_jump_ref(ref: str) -> None:
    """Fix the series the jump rows and jump days are selected on (CLI `--jump-ref`); "same" = the BTC source itself."""
    if ref not in _JUMP_REFS:
        raise ValueError(f"jump_ref must be one of {_JUMP_REFS}, got {ref!r}")
    globals()["_JUMP_REF"] = ref


def jump_ref() -> str:
    return _JUMP_REF


def sign_threshold(n_days: int, alpha: float = SIGN_ALPHA) -> int:
    """Smallest k with P(≥ k heads of n fair coins) ≤ alpha: 10 of 13, 9 of 11, 9 of 10."""
    for k in range(n_days, -1, -1):
        p = sum(math.comb(n_days, j) for j in range(k, n_days + 1)) / 2 ** n_days
        if p > alpha:
            return k + 1
    return 0


def frozen() -> dict:
    g = globals()
    out = {k: g[k] for k in sorted(g) if k.isupper() and not k.startswith("_")}
    if BTC_SOURCE == "composite" or _JUMP_REF == "composite":
        out["COMPOSITE"] = {k: _COMPOSITE[k] for k in sorted(_COMPOSITE)}
    if _JUMP_REF not in ("same", BTC_SOURCE):  # Why only then: a reference equal to the source changes nothing, so the hash
        out["JUMP_REF"] = _JUMP_REF             # of comp_eq (d13e839382d7) is the production hash; perp/spot keep theirs under "same"
    return out


def config_hash() -> str:
    """Hash of every frozen constant; `inf` is serialised as a string so json stays deterministic."""
    return hashlib.sha256(json.dumps(frozen(), sort_keys=True, default=str).encode()).hexdigest()[:12]
