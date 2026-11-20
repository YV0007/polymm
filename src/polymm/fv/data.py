"""A1–A4, B5: the per-day event table of the fair-value harness, as numpy arrays on the 100 ms receive clock.

    events/tob (BTC 15m Up tokens)  spot/spot_quotes (Binance bookTicker)  reports/fair/reference (strike K)
        ──► one row per 100 ms of the UTC day: what we knew at t, the gap feature, the eight targets, the masks

Why a regular clock and not one row per book event (A4, decided 2026-11-20): the forecast is asked at
every instant a quote rests, so time is the right measure, and a burst of 50 deltas in one second is one
observation of the state, not fifty. Rows near BTC moves are not over-represented by construction, so the
sampling weight is 1 (QUIET_KEEP = 1.0); the knob stays for phase 2, when the table carries many features.

Why 100 ms: the shortest horizon is 0.1 s and the S1 response was measured on this clock (D-048). Targets
are then array shifts, not as-of joins: y_h[i] = x[i + n_h] − x[i], which makes the leakage tests exact.

Nothing is interpolated. A source that has not spoken since t − 3 s shows its 3 s old quote and the age;
above BOOK_MAX_AGE_S / SPOT_MAX_AGE_S the row is unknown, not stale-but-usable.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

from ..fair.models import norm_cdf
from ..feeds.s2_settlement import tau_eff as tau_eff_twap
from . import config as C

log = logging.getLogger(__name__)

NS = 1_000_000_000
STEP_NS = int(C.STEP_S * NS)
GAP_STEPS = int(round(C.GAP_WINDOW_S / C.STEP_S))
SEC_STEPS = int(round(1.0 / C.STEP_S))
BP = 1e4


def day_bounds(day: str) -> tuple[int, int]:
    d0 = int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    return d0, d0 + 86400


def _dates_between(s0: int, s1: int) -> list[str]:
    return [datetime.fromtimestamp(d, tz=timezone.utc).strftime("%Y-%m-%d") for d in range(s0 - s0 % 86400, s1, 86400)]


def _files(base: Path, dates: list[str]) -> list[str]:
    return [str(p) for d in dates for p in (base / f"dt={d}").rglob("*.parquet")]


# ---- reference ------------------------------------------------------------------------------------


def load_tokens(root: Path) -> pl.DataFrame:
    """asset_id → window start (s) of every BTC 15m Up token the universe watcher saw."""
    files = [str(p) for p in (root / "reference" / "markets").rglob("*.parquet")]
    m = (pl.scan_parquet(files, extra_columns="ignore")
         .filter((pl.col("family") == "btc_15m") & (pl.col("outcome") == "Up") & pl.col("market_slug").str.starts_with("btc-updown-15m-"))
         .select("asset_id", pl.col("market_slug").str.extract(r"(\d+)$").cast(pl.Int64).alias("win")).unique().collect())
    return m


def load_strikes(ref_path: Path) -> dict[int, float]:
    """window start (s) → priceToBeat, from the Gamma reference cache (fair/reference.py)."""
    r = pl.read_parquet(ref_path).filter((pl.col("family") == "btc_15m") & pl.col("strike").is_not_null() & pl.col("t_start_s").is_not_null())
    return dict(zip(r["t_start_s"].to_list(), r["strike"].to_list()))


# ---- per-bin reductions -----------------------------------------------------------------------------


def _bin_of(ts: pl.Expr) -> pl.Expr:
    """An update at 12:00:00.030 is known at the 12:00:00.100 grid point (ceil), one at exactly .100 there too."""
    return ((ts + STEP_NS - 1) // STEP_NS) * STEP_NS


def pm_bins(root: Path, tokens: pl.DataFrame, t0: int, t1: int) -> pl.DataFrame:
    """Last Polymarket top of book per 100 ms bin inside [t0, t1) ns, with the token's window and conn_id."""
    files = _files(root / "events" / "tob", _dates_between(t0 // NS, t1 // NS))
    if not files:
        return pl.DataFrame(schema={"t": pl.Int64, "ts": pl.Int64, "bid": pl.Float64, "ask": pl.Float64, "win": pl.Int64, "conn": pl.Int32})
    return (pl.scan_parquet(files).join(tokens.lazy(), on="asset_id", how="inner")
            .filter(pl.col("best_bid").is_not_null() & pl.col("best_ask").is_not_null() & (pl.col("ts_recv_ns") >= t0) & (pl.col("ts_recv_ns") < t1))
            .select(_bin_of(pl.col("ts_recv_ns")).alias("t"), pl.col("ts_recv_ns").alias("ts"), pl.col("best_bid").alias("bid"),
                    pl.col("best_ask").alias("ask"), "win", pl.col("conn_id").alias("conn"))
            .filter(pl.col("t") < t1)  # an update in the last 100 ms of the range belongs to the next grid point
            .sort("ts").group_by("t").agg(pl.all().last()).sort("t").collect(engine="streaming"))


def spot_bins(root: Path, t0: int, t1: int) -> pl.DataFrame:
    """Last Binance spot mid per 100 ms bin inside [t0, t1) ns."""
    files = _files(root / "spot" / "spot_quotes", _dates_between(t0 // NS, t1 // NS))
    if not files:
        return pl.DataFrame(schema={"t": pl.Int64, "ts": pl.Int64, "px": pl.Float64, "conn": pl.Int32})
    return (pl.scan_parquet(files)
            .filter((pl.col("symbol") != "") & pl.col("bid").is_not_null() & pl.col("ask").is_not_null() & (pl.col("ts_recv_ns") >= t0) & (pl.col("ts_recv_ns") < t1))
            .select(_bin_of(pl.col("ts_recv_ns")).alias("t"), pl.col("ts_recv_ns").alias("ts"), ((pl.col("bid") + pl.col("ask")) / 2).alias("px"),
                    pl.col("conn_id").alias("conn"))
            .filter(pl.col("t") < t1)  # an update in the last 100 ms of the range belongs to the next grid point
            .sort("ts").group_by("t").agg(pl.all().last()).sort("t").collect(engine="streaming"))


# ---- array helpers --------------------------------------------------------------------------------------


def ffill_idx(present: np.ndarray) -> np.ndarray:
    """Index of the last row where `present` is True at or before each row (−1 before the first)."""
    idx = np.where(present, np.arange(len(present)), -1)
    return np.maximum.accumulate(idx)


def place(grid_t: np.ndarray, upd_t: np.ndarray) -> np.ndarray:
    """Position of each update's bin on the grid (updates are bin-aligned, so this is exact)."""
    return ((upd_t - grid_t[0]) // STEP_NS).astype(np.int64)


def warmup_mask(grid_t: np.ndarray, upd_pos: np.ndarray, conn: np.ndarray, warm_s: float) -> np.ndarray:
    """True on the grid rows within warm_s after a connection change (the first rows of a new conn_id)."""
    m = np.zeros(len(grid_t), dtype=bool)
    if len(conn) == 0:
        return m
    change = np.r_[True, conn[1:] != conn[:-1]]
    k = int(round(warm_s / C.STEP_S))
    for p in upd_pos[change]:
        m[p:p + k + 1] = True
    return m


def trailing_sigma(lnB_sec: np.ndarray, window_s: int, min_obs: int) -> np.ndarray:
    """σ per √s of 1 s log returns over the trailing window, known at each second (uses only the past)."""
    r = np.diff(lnB_sec, prepend=np.nan)
    ok = np.isfinite(r)
    r2 = np.where(ok, r * r, 0.0)
    cs, cn = np.r_[0.0, np.cumsum(r2)], np.r_[0, np.cumsum(ok)]
    i = np.arange(len(lnB_sec))
    lo = np.maximum(i - window_s + 1, 0)
    n = cn[i + 1] - cn[lo]
    with np.errstate(invalid="ignore", divide="ignore"):
        v = (cs[i + 1] - cs[lo]) / np.maximum(n, 1)
    return np.where(n >= min_obs, np.sqrt(v), np.nan)


def slope_logodds(lnB: np.ndarray, K: np.ndarray, sigma: np.ndarray, tau_eff: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Digital-option slope s = ∂x/∂lnB = φ(d) / (σ√τ_eff · p(1−p)) in log-odds per unit log return, and p = Φ(d).

    Why log-odds and not price: the target is the mid in log-odds, so the feature must be in the same units;
    dividing the price delta by p(1−p) is the chain rule through x = ln(p/(1−p))."""
    with np.errstate(invalid="ignore", divide="ignore"):
        sv = sigma * np.sqrt(tau_eff)
        d = (lnB - np.log(K)) / sv
        p = np.clip(norm_cdf(d), C.P_CLIP, 1 - C.P_CLIP)
        s = np.exp(-0.5 * d * d) / math.sqrt(2 * math.pi) / (sv * p * (1 - p))
    return s, p


# ---- the day table ---------------------------------------------------------------------------------------


def build_day(root: Path, day: str, tokens: pl.DataFrame, strikes: dict[int, float]) -> dict[str, np.ndarray]:
    """Every column of the event table for one UTC day (rows: the day's 864 000 grid points)."""
    d0, d1 = day_bounds(day)
    t_lo, t_hi = (d0 - C.PRE_DAY_S) * NS, d1 * NS
    grid_t = np.arange(t_lo, t_hi, STEP_NS, dtype=np.int64)
    n = len(grid_t)
    win = (grid_t // NS) // C.WINDOW_S * C.WINDOW_S  # the 15-minute window a grid point belongs to
    secs_in = (grid_t - win * NS) / NS  # seconds since the window opened
    tau = C.WINDOW_S - secs_in  # seconds to expiry

    # -- Polymarket book: last update per bin, carried forward only inside its own window --
    pm = pm_bins(root, tokens, t_lo, t_hi)
    pos = place(grid_t, pm["t"].to_numpy())
    present = np.zeros(n, dtype=bool); present[pos] = True
    bid_u, ask_u, ts_u, win_u = (np.full(n, np.nan), np.full(n, np.nan), np.full(n, -1, dtype=np.int64), np.full(n, -1, dtype=np.int64))
    bid_u[pos], ask_u[pos], ts_u[pos], win_u[pos] = pm["bid"].to_numpy(), pm["ask"].to_numpy(), pm["ts"].to_numpy(), pm["win"].to_numpy()
    last = ffill_idx(present)
    has = last >= 0
    li = np.where(has, last, 0)
    bid, ask, pm_ts, pm_win = bid_u[li], ask_u[li], ts_u[li], win_u[li]
    book_age = (grid_t - pm_ts) / NS
    pm_warm = warmup_mask(grid_t, pos, pm["conn"].to_numpy(), C.RECONNECT_WARMUP_S)
    book_ok = (has & (pm_win == win) & (bid > 0) & (ask < 1) & (bid < ask) & (book_age <= C.BOOK_MAX_AGE_S) & ~pm_warm)
    mid = np.where(book_ok, (bid + ask) / 2, np.nan)
    pc = np.clip(mid, C.P_CLIP, 1 - C.P_CLIP)
    x = np.log(pc / (1 - pc))

    # -- Binance spot: last mid per bin, carried forward up to SPOT_MAX_AGE_S --
    sp = spot_bins(root, t_lo, t_hi)
    spos = place(grid_t, sp["t"].to_numpy())
    spres = np.zeros(n, dtype=bool); spres[spos] = True
    px_u, sts_u = np.full(n, np.nan), np.full(n, -1, dtype=np.int64)
    px_u[spos], sts_u[spos] = sp["px"].to_numpy(), sp["ts"].to_numpy()
    sl = ffill_idx(spres)
    shas = sl >= 0
    si = np.where(shas, sl, 0)
    px, sts = px_u[si], sts_u[si]
    spot_age = (grid_t - sts) / NS
    sp_warm = warmup_mask(grid_t, spos, sp["conn"].to_numpy(), C.RECONNECT_WARMUP_S)
    spot_ok = shas & (px > 0) & (spot_age <= C.SPOT_MAX_AGE_S) & ~sp_warm
    lnB = np.where(spot_ok, np.log(px), np.nan)

    # -- σ: trailing realized vol of 1 s returns, from the whole-second grid rows, known at t --
    sec_rows = np.arange(0, n, SEC_STEPS)
    sig_sec = trailing_sigma(lnB[sec_rows], C.SIGMA_WINDOW_S, C.SIGMA_MIN_OBS)
    sigma = sig_sec[np.arange(n) // SEC_STEPS]

    # -- strike, τ_eff, slope --
    K = np.array([strikes.get(int(w), np.nan) for w in np.unique(win)])
    K = K[np.searchsorted(np.unique(win), win)]
    teff = tau_eff_twap(tau, C.TWAP_D, C.TWAP_LEN)
    s, p_model = slope_logodds(lnB, K, sigma, teff)
    s_ok = np.isfinite(s) & (teff > 0)

    # -- the gap: BTC's move over the last W, in log-odds, minus the book's own move; and its sensitivity twins --
    def gap(k: int) -> np.ndarray:
        g = np.full(n, np.nan)
        same = win[k:] == win[:-k]
        ok = same & book_ok[k:] & book_ok[:-k] & spot_ok[k:] & spot_ok[:-k] & s_ok[k:]
        g[k:] = np.where(ok, s[k:] * (lnB[k:] - lnB[:-k]) - (x[k:] - x[:-k]), np.nan)
        return g

    g = gap(GAP_STEPS)
    g_alt = {f"g{int(w)}": gap(int(round(w / C.STEP_S))) for w in C.GAP_WINDOW_SENSITIVITY_S}
    # the two halves of the gap, for the first ladder split (research/fv_gap_feature.md §3.4): g = gu − gv
    gu = np.full(n, np.nan); gv = np.full(n, np.nan)
    kk = GAP_STEPS
    gu[kk:] = np.where(np.isfinite(g[kk:]), s[kk:] * (lnB[kk:] - lnB[:-kk]), np.nan)
    gv[kk:] = np.where(np.isfinite(g[kk:]), x[kk:] - x[:-kk], np.nan)
    g_alt["gu"], g_alt["gv"] = gu, gv
    move1 = np.full(n, np.nan); move1[SEC_STEPS:] = (lnB[SEC_STEPS:] - lnB[:-SEC_STEPS]) * BP  # bp over the last 1 s
    move2 = np.full(n, np.nan); move2[GAP_STEPS:] = (lnB[GAP_STEPS:] - lnB[:-GAP_STEPS]) * BP
    jump = np.abs(move1) >= C.JUMP_ROW_BP

    # -- targets: x at t + h minus x at t, same window, both known --
    H = len(C.HORIZON_STEPS)
    y = np.full((H, n), np.nan, dtype=np.float32)
    yok = np.zeros((H, n), dtype=bool)
    for j, k in enumerate(C.HORIZON_STEPS):
        same = win[:-k] == win[k:]
        ok = same & book_ok[:-k] & book_ok[k:]
        y[j, :-k] = np.where(ok, x[k:] - x[:-k], np.nan).astype(np.float32)
        yok[j, :-k] = ok

    # -- masks: the fit, the judge, the last minute --
    inside = (secs_in >= C.EDGE_S[0]) & (tau >= C.EDGE_S[1])
    base = book_ok & np.isfinite(g) & np.isfinite(K)
    score_ok = base & inside
    fit_ok = score_ok & (mid >= C.FIT_P_BAND[0]) & (mid <= C.FIT_P_BAND[1])
    last_ok = base & (secs_in >= C.EDGE_S[0]) & (tau < C.EDGE_S[1])
    # A4 sampling weight: quiet rows kept with probability QUIET_KEEP and weight 1/QUIET_KEEP (Horvitz–Thompson)
    w = np.ones(n)
    if C.QUIET_KEEP < 1.0:
        quiet = np.abs(move2) < C.QUIET_BP
        keep = np.random.default_rng(int(d0)).random(n) < C.QUIET_KEEP
        fit_ok = fit_ok & (~quiet | keep)
        w = np.where(quiet, 1.0 / C.QUIET_KEEP, 1.0)

    # -- breakdown labels --
    hour = ((grid_t // NS) % 86400) / 3600.0
    session = np.full(n, -1, dtype=np.int8)
    for i_s, (_, a, b) in enumerate(C.SESSIONS_UTC):
        session[(hour >= a) & (hour < b)] = i_s
    tau_b = np.full(n, -1, dtype=np.int8)
    for i_b, (a, b) in enumerate(C.TAU_BUCKETS_S):
        tau_b[(tau >= a) & (tau < b)] = i_b
    move_b = np.full(n, -1, dtype=np.int8)
    am = np.abs(move1)
    for i_b in range(len(C.MOVE_BUCKETS_BP) - 1):
        move_b[(am >= C.MOVE_BUCKETS_BP[i_b]) & (am < C.MOVE_BUCKETS_BP[i_b + 1])] = i_b

    keep = grid_t >= d0 * NS  # drop the warm-up rows of the previous day
    out = {"t": grid_t, "win": win, "tau": tau, "x": x, "p": mid, "lnB": lnB, "sigma": sigma, "s": s, "K": K, "g": g, **g_alt,
           "move1_bp": move1, "jump": jump, "y": y, "yok": yok, "fit_ok": fit_ok, "score_ok": score_ok, "last_ok": last_ok,
           "w": w, "session": session, "tau_bucket": tau_b, "move_bucket": move_b, "book_ok": book_ok, "spot_ok": spot_ok}
    out = {k: (v[:, keep] if v.ndim == 2 else v[keep]) for k, v in out.items()}
    for k in ("tau", "x", "p", "lnB", "sigma", "s", "K", "g", "move1_bp", "w", *g_alt):
        out[k] = out[k].astype(np.float32)
    return out


def day_summary(d: dict[str, np.ndarray]) -> dict:
    """Coverage and scale numbers a reader checks before trusting a day (E19)."""
    sec = d["lnB"][::SEC_STEPS]
    r = np.diff(sec) * BP
    r = r[np.isfinite(r)]
    return {"rows": int(len(d["t"])), "book_ok": float(d["book_ok"].mean()), "spot_ok": float(d["spot_ok"].mean()),
            "score_ok": float(d["score_ok"].mean()), "fit_ok": float(d["fit_ok"].mean()), "last_ok": float(d["last_ok"].mean()),
            "jump_rows": int((d["jump"] & d["score_ok"]).sum()), "moves_ge5bp_1s": int((np.abs(r) >= C.JUMP_DAY_BP).sum()),
            "rv_1s_bp": float(np.sqrt(np.mean(r * r))) if len(r) else float("nan"),
            "sigma_med": float(np.nanmedian(d["sigma"])), "s_med": float(np.nanmedian(d["s"][d["score_ok"]])) if d["score_ok"].any() else float("nan"),
            "g_sd": float(np.nanstd(d["g"][d["fit_ok"]])) if d["fit_ok"].any() else float("nan")}
