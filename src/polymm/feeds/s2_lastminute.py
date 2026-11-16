"""Side test of S2 (D-049): does the Polymarket book misprice the BTC 15m Up token in the last two minutes,
relative to a fair value that knows the settlement is a 60-second TWAP? And is any of it capturable?

    python -m polymm.feeds.s2_lastminute --days 2026-11-13,2026-11-14,2026-11-15 [--out research/s2_lastminute]

Fair value (research/s2_settlement.md §4). The Up token pays iff TWAP60(T) ≥ K = priceToBeat, where
TWAP60(T) = mean of Chainlink's 1 s prints over [T − 62, T − 3]. With the Chainlink seconds up to `k`
known and a "now" price X for every second after k:

    F   = (Σ known averaged seconds + n_f · X) / 60,     n_f = averaged seconds after k
    τ   = τ_eff(T − k)                                    (s2_settlement.tau_eff, d = 3)
    p   = Φ( 1e4 · ln(F / K) / √(σ² τ + floor²) )         σ² per second from trailing-hour 1-min changes

`floor` = 0.1 bp is the TWAP convention's own ambiguity (d = 2 or 3, S2 §4): without it p is a step
function three seconds before the end, which the realised errors say it is not quite.

Three measurements:
  1. Gap   p − book mid, on venue time (every oracle on its own second, the book on its exchange stamp),
           by seconds to the end m and by moneyness |ln F − ln K| / (σ √τ). Also against the point-price
           fair value a naive quoter uses, Φ(ln(CL_t/K) / (σ√m)), and the Brier score of each vs the outcome.
  2. Convergence   OLS of the book mid's change over h = 1, 2, 5 s on the gap, SE clustered by window.
  3. Money   on OUR receive clock only (D-044/D-046): at each 100 ms step we know the Chainlink seconds
           received so far, the venue quotes received so far and the book received so far. A marketable
           limit order at the ask (bid) we see, sent when p beats it by more than the fee + θ, reaches
           Polymarket 25 ms later; it fills at the book the venue then has (what we see 25 + 12 ms later,
           12 ms = the Polymarket feed's p50 lag, D-031) if that price is no worse than our limit.
           Valued at the outcome and at the mid 5 s after the fill, net of the taker fee
           0.07 · P (1 − P) per share (docs.polymarket.com/trading/fees, read 2026-11-16).

Two choices of the "now" price X: Chainlink's last print, and the venue composite (Binance perp, OKX,
Bybit) moved to Chainlink's level with a trailing 15-minute median basis. Top-of-book size is not in the
tob events, so every trade is 1 share and capacity is unknown.
"""
from __future__ import annotations

import argparse
import json
import logging
from math import erf, sqrt
from pathlib import Path

import numpy as np
import polars as pl

from .grid import NS, btc15m_up_tokens, hours_available, load_pm
from .s0_report import _md
from .s2_settlement import TW_LEN, D_MAIN, at_seconds, composite_100ms, load_oracles, tau_eff, trailing_sigma2

log = logging.getLogger(__name__)

LAST_S = 120
FLOOR_BP = 0.1
FEE_RATE = 0.07  # Crypto taker fee rate; btc_15m's own Gamma `fee_rate` is 0.07 too (markouts.fills.fee_table)
ORDER_MS = 25  # one-way order path VPS → CLOB (D-031: ~25 ms one way)
PM_FEED_MS = 12  # Polymarket feed p50 on the VPS (D-031)
MAX_SPREAD = 0.5  # a wider quote is an empty side (bid 0 / ask 1), not a price
HS = [1, 2, 5]
THETAS_C = [0.0, 1.0, 2.0, 3.0, 5.0]
M_BINS = [(1, 3), (4, 10), (11, 30), (31, 63), (64, 120)]
Z_BINS = [(0, 0.5), (0.5, 1), (1, 2), (2, 4), (4, np.inf)]
LEADERS = ["bn_perp", "okx", "bybit"]

_vphi = np.vectorize(lambda z: 0.5 * (1 + erf(z / sqrt(2))))


def phi(z: np.ndarray) -> np.ndarray:
    return _vphi(np.asarray(z, dtype=float)) if np.size(z) else np.asarray(z, dtype=float)


def fee(p: np.ndarray) -> np.ndarray:
    """Taker fee per share in $: f · p (1 − p). Why per share: the order size is 1 share everywhere here."""
    return FEE_RATE * p * (1 - p)


# ---- data -----------------------------------------------------------------------------------------


def load_book(root: Path, days: list[str], W: pl.DataFrame) -> pl.DataFrame:
    """Every Up-token top-of-book update inside each resolved window, with both stamps. Why from
    events/tob and not the 100 ms grid: the order-path test needs the book 37 ms after a decision, finer
    than the grid's last-update-per-bin. Why the whole window and no age cut: in the last two minutes a
    decided market (0.1 / 99.9 ¢) can go a minute without a change; the event is sent on every change,
    so a quiet book is a real, unchanged book, and dropping it would keep only the undecided windows."""
    tokens = btc15m_up_tokens(root, days[-1])
    parts = [load_pm(root, d, h, tokens) for d in days for h in hours_available(root, d)]
    bk = pl.concat([p for p in parts if p.height])
    ends = W.select("start", "end").rename({"start": "win"})
    return (bk.join(ends, on="win", how="inner")
            .filter((pl.col("ts_recv") >= pl.col("win") * NS) & (pl.col("ts_recv") <= pl.col("end") * NS))
            .with_columns(((pl.col("bid") + pl.col("ask")) / 2).alias("mid")))


def book_at(bk: pl.DataFrame, win: np.ndarray, t_ns: np.ndarray, clock: str) -> pl.DataFrame:
    """As-of book (last update with `clock` ≤ t) in the same window; columns bid, ask, mid, age_s."""
    q = pl.DataFrame({"i": np.arange(len(t_ns)), "win": win.astype(np.int64), "t": t_ns.astype(np.int64)}).sort("t")
    b = bk.select("win", pl.col(clock).alias("t"), "bid", "ask", "mid").sort("t")
    j = q.join_asof(b.with_columns(pl.col("t").alias("t_b")), on="t", by="win", strategy="backward", check_sortedness=False).sort("i")
    return j.with_columns(((pl.col("t") - pl.col("t_b")) / NS).alias("age_s")).select("bid", "ask", "mid", "age_s")


class Settle:
    """Chainlink per second on one axis, prefix sums for the known part of the average, σ²."""

    def __init__(self, secs: np.ndarray, O: dict):
        self.t0 = int(secs[0])
        cl = O["chainlink"]["value"]
        # Why forward-fill: 0.04 % of seconds have no print; the TWAP itself carries the last value
        self.cl = pl.Series(cl).fill_nan(None).forward_fill().to_numpy()
        self.lcl = 1e4 * np.log(self.cl)
        self.cs = np.r_[0.0, np.cumsum(np.nan_to_num(self.cl))]
        self.s2 = trailing_sigma2(secs, 1e4 * np.log(cl))
        self.recv = O["chainlink"]["ts_recv"]

    def fair(self, T: np.ndarray, k: np.ndarray, now_lbp: np.ndarray, m_info: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(F, averaged seconds known, τ_eff) given the label T (s), the last known Chainlink second k, the
        "now" price as 1e4·ln(price) for every averaged second after k, and the seconds m_info from the
        information time to T (sets τ_eff)."""
        lo, hi = T - D_MAIN - TW_LEN + 1 - self.t0, T - D_MAIN - self.t0
        kk = np.minimum(k - self.t0, hi)
        n_known = np.clip(kk - lo + 1, 0, TW_LEN)
        known = np.where(n_known > 0, self.cs[np.clip(kk + 1, 0, len(self.cs) - 1)] - self.cs[np.clip(lo, 0, len(self.cs) - 1)], 0.0)
        F = (known + (TW_LEN - n_known) * np.exp(now_lbp / 1e4)) / TW_LEN
        return F, n_known, tau_eff(m_info)

    def prob(self, T, k, now_lbp, s2, m_info, Kp):
        """(p, z = signed moneyness, ln F − ln K in bp)."""
        F, _, tau = self.fair(T, k, now_lbp, m_info)
        x = 1e4 * np.log(F / Kp)
        sd = np.sqrt(s2 * tau + FLOOR_BP ** 2)
        return phi(x / sd), x / np.sqrt(np.maximum(s2 * tau, 1e-12)), x


# ---- 1–2. venue time: gap, Brier, convergence -----------------------------------------------------


def venue_panel(S: Settle, W: pl.DataFrame, bk: pl.DataFrame, comp_now_lbp: np.ndarray) -> pl.DataFrame:
    """One row per window × m = 1..LAST_S on venue time: both fair values, the naive one, the book."""
    Wr = W.filter(pl.col("final").is_not_null() & pl.col("ptb").is_not_null())
    T = np.repeat(Wr["end"].to_numpy(), LAST_S)
    win = np.repeat(Wr["start"].to_numpy(), LAST_S)
    K = np.repeat(Wr["ptb"].to_numpy(), LAST_S)
    Y = np.repeat((Wr["final"] >= Wr["ptb"]).cast(pl.Int8).to_numpy(), LAST_S)
    m = np.tile(np.arange(1, LAST_S + 1), Wr.height)
    t = T - m
    i = t - S.t0
    ok = (i >= 0) & (i < len(S.cl))
    i = np.clip(i, 0, len(S.cl) - 1)
    s2 = S.s2[i]
    p_cl, z, x = S.prob(T, t, S.lcl[i], s2, m, K)
    p_cp, _, _ = S.prob(T, t, comp_now_lbp[i], s2, m, K)
    # the point-price quoter: settles on Chainlink at T, variance σ² m
    p_nv = phi(1e4 * np.log(S.cl[i] / K) / np.sqrt(s2 * m))
    b = book_at(bk, win, t * NS, "ts_venue")
    df = pl.DataFrame({"win": win, "T": T, "m": m, "y": Y, "p_cl": p_cl, "p_comp": p_cp, "p_naive": p_nv, "z": np.abs(z), "x_bp": x, "s2": s2,
                       "bid": b["bid"], "ask": b["ask"], "mid": b["mid"], "age_s": b["age_s"], "ok": ok & np.isfinite(s2) & np.isfinite(comp_now_lbp[i])})
    for h in HS:
        bh = book_at(bk, win, (t + h) * NS, "ts_venue")
        df = df.with_columns(pl.Series(f"mid_{h}", bh["mid"]).fill_nan(None))
    return df.filter(pl.col("ok") & pl.col("mid").is_not_null() & (pl.col("ask") - pl.col("bid") < MAX_SPREAD)).drop("ok")


def _bin(col: str, bins: list, name: str) -> pl.Expr:
    e = None
    for lo, hi in bins:
        lab = f"{lo}–{hi}" if np.isfinite(hi) else f"≥ {lo}"
        c = (pl.col(col) >= lo) & (pl.col(col) <= hi) if col == "m" else (pl.col(col) >= lo) & (pl.col(col) < hi)
        e = pl.when(c).then(pl.lit(lab)) if e is None else e.when(c).then(pl.lit(lab))
    return e.otherwise(None).alias(name)


def gap_tables(P: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """By m bin and by moneyness bin: mean and RMS of p − mid (¢), share of seconds p is outside the
    quote, and Brier scores vs the outcome of each p and of the mid."""
    P = P.with_columns(_bin("m", M_BINS, "m_bin"), _bin("z", Z_BINS, "z_bin"))
    aggs = [pl.len().alias("n"), pl.col("win").n_unique().alias("windows"),
            (100 * (pl.col("p_cl") - pl.col("mid"))).mean().round(2).alias("mean_gap_cl_c"),
            (100 * (pl.col("p_cl") - pl.col("mid"))).pow(2).mean().sqrt().round(2).alias("rms_gap_cl_c"),
            (100 * (pl.col("p_comp") - pl.col("mid"))).pow(2).mean().sqrt().round(2).alias("rms_gap_comp_c"),
            (100 * (pl.col("p_naive") - pl.col("mid"))).pow(2).mean().sqrt().round(2).alias("rms_gap_naive_c"),
            (100 * (pl.col("ask") - pl.col("bid"))).median().round(1).alias("median_spread_c"),
            (100 * ((pl.col("p_cl") > pl.col("ask")) | (pl.col("p_cl") < pl.col("bid"))).mean()).round(1).alias("p_cl_outside_quote_pct"),
            (100 * ((pl.col("p_cl") - pl.col("ask") > fee_expr("ask")) | (pl.col("bid") - pl.col("p_cl") > fee_expr("bid"))).mean()).round(1).alias("outside_by_fee_pct"),
            ((pl.col("p_cl") - pl.col("y")) ** 2).mean().round(4).alias("brier_p_cl"),
            ((pl.col("p_comp") - pl.col("y")) ** 2).mean().round(4).alias("brier_p_comp"),
            ((pl.col("p_naive") - pl.col("y")) ** 2).mean().round(4).alias("brier_p_naive"),
            ((pl.col("mid") - pl.col("y")) ** 2).mean().round(4).alias("brier_mid")]
    by_m = P.group_by("m_bin").agg(aggs).sort(pl.col("m_bin").str.extract(r"(\d+)").cast(pl.Int32))
    by_z = P.group_by("z_bin").agg(aggs).sort(pl.col("z_bin").str.extract(r"([\d.]+)").cast(pl.Float64))
    per_m = P.group_by("m").agg(pl.col("win").n_unique().alias("windows"), (100 * (pl.col("p_cl") - pl.col("mid"))).mean().alias("mean_gap_cl_c"),
                                (100 * (pl.col("p_cl") - pl.col("mid"))).pow(2).mean().sqrt().alias("rms_gap_cl_c"),
                                (100 * (pl.col("p_comp") - pl.col("mid"))).pow(2).mean().sqrt().alias("rms_gap_comp_c"),
                                (100 * (pl.col("p_naive") - pl.col("mid"))).pow(2).mean().sqrt().alias("rms_gap_naive_c"),
                                ((pl.col("p_cl") - pl.col("y")) ** 2).mean().alias("brier_p_cl"), ((pl.col("mid") - pl.col("y")) ** 2).mean().alias("brier_mid"),
                                ((pl.col("p_naive") - pl.col("y")) ** 2).mean().alias("brier_p_naive")).sort("m")
    return by_m, by_z, per_m


def fee_expr(col: str) -> pl.Expr:
    return FEE_RATE * pl.col(col) * (1 - pl.col(col))


def ols_cluster(y: np.ndarray, X: np.ndarray, g: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """OLS with an intercept prepended; SEs clustered by group g (CR1)."""
    A = np.column_stack([np.ones(len(y)), X])
    XtX_inv = np.linalg.inv(A.T @ A)
    b = XtX_inv @ A.T @ y
    e = y - A @ b
    G = np.unique(g)
    meat = np.zeros((A.shape[1], A.shape[1]))
    idx = np.searchsorted(G, g)
    sc = np.zeros((len(G), A.shape[1]))
    np.add.at(sc, idx, A * e[:, None])
    meat = sc.T @ sc
    n, k, c = len(y), A.shape[1], len(G)
    V = XtX_inv @ meat @ XtX_inv * (c / (c - 1)) * ((n - 1) / (n - k))
    return b, np.sqrt(np.diag(V))


def convergence(P: pl.DataFrame) -> pl.DataFrame:
    """Δmid(t → t+h) on gap(t) for each fair value, and the horse race TWAP-aware vs naive. Only t with
    t + h before the end (m > h)."""
    rows = []
    for h in HS:
        d = P.filter((pl.col("m") > h) & pl.col(f"mid_{h}").is_not_null())
        y = 100 * (d[f"mid_{h}"] - d["mid"]).to_numpy()
        g = d["win"].to_numpy()
        for name, cols in (("p_cl", ["p_cl"]), ("p_comp", ["p_comp"]), ("p_naive", ["p_naive"]), ("p_cl + p_naive", ["p_cl", "p_naive"])):
            X = np.column_stack([100 * (d[c] - d["mid"]).to_numpy() for c in cols])
            b, se = ols_cluster(y, X, g)
            pred = np.column_stack([np.ones(len(y)), X]) @ b
            r2 = 1 - ((y - pred) ** 2).sum() / ((y - y.mean()) ** 2).sum()
            rows.append({"h_s": h, "gap_of": name, "n": len(y), "windows": len(np.unique(g)),
                         "slope": round(float(b[1]), 3), "se": round(float(se[1]), 3),
                         "slope2": round(float(b[2]), 3) if len(cols) > 1 else None, "se2": round(float(se[2]), 3) if len(cols) > 1 else None,
                         "intercept_c": round(float(b[0]), 3), "r2": round(float(r2), 3)})
    return pl.DataFrame(rows)


# ---- 3. receive clock: what we would have known, and the taker rule -------------------------------


def recv_composite(root: Path, days: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """(t_ns, 1e4·ln composite mid) on the 100 ms receive grid; NaN unless all three leaders have a
    quote received in the last 5 s."""
    cols = ["t"] + [f"{v}_{c}" for v in LEADERS for c in ("ts_recv", "bid", "ask")]
    fs = [p for d in days for p in sorted((root / "feeds" / "tables" / "grid_100ms" / f"dt={d}").rglob("*.parquet"))]
    g = pl.concat([pl.read_parquet(f, columns=cols) for f in fs]).sort("t")
    t = g["t"].to_numpy()
    L = []
    for v in LEADERS:
        mid = 1e4 * np.log((g[f"{v}_bid"].to_numpy() + g[f"{v}_ask"].to_numpy()) / 2)
        age = (t - g[f"{v}_ts_recv"].fill_null(0).to_numpy()) / NS
        L.append(np.where(age <= 5, mid, np.nan))
    L = np.vstack(L)
    return t, np.where(np.isfinite(L).all(0), L.mean(0), np.nan)


def recv_panel(S: Settle, W: pl.DataFrame, bk: pl.DataFrame, gt: np.ndarray, gcomp: np.ndarray) -> pl.DataFrame:
    """One row per window × 100 ms step in the last LAST_S s on our receive clock: fair values from what
    had been received by then, the book we saw, the book the order meets, the mid 5 s later."""
    # last Chainlink second received by time t: prints sorted by receive time, running max of the second
    has = np.isfinite(S.recv)
    sec = np.flatnonzero(has) + S.t0
    r = S.recv[has]
    o = np.argsort(r, kind="stable")
    r_sorted, k_run = r[o], np.maximum.accumulate(sec[o])
    # basis composite − Chainlink, per receive second, trailing 15-min median (known before t)
    sel = (gt % NS) == 0
    ts1 = gt[sel]
    j = np.searchsorted(r_sorted, ts1, side="right") - 1
    k1 = np.where(j >= 0, k_run[np.clip(j, 0, None)], -1)
    lcl1 = np.where(k1 >= S.t0, S.lcl[np.clip(k1 - S.t0, 0, len(S.lcl) - 1)], np.nan)
    basis1 = gcomp[sel] - lcl1
    bmed = pl.Series(basis1).fill_nan(None).rolling_median(window_size=900, min_samples=300).shift(1).forward_fill().to_numpy()
    sec_of_basis = ts1 // NS
    Wr = W.filter(pl.col("final").is_not_null() & pl.col("ptb").is_not_null())
    nstep = LAST_S * 10
    T = np.repeat(Wr["end"].to_numpy(), nstep)
    win = np.repeat(Wr["start"].to_numpy(), nstep)
    K = np.repeat(Wr["ptb"].to_numpy(), nstep)
    Y = np.repeat((Wr["final"] >= Wr["ptb"]).cast(pl.Int8).to_numpy(), nstep)
    t_ns = T * NS - np.tile(np.arange(nstep, 0, -1), Wr.height) * (NS // 10)  # T − 120.0 … T − 0.1
    j = np.searchsorted(r_sorted, t_ns, side="right") - 1
    k = np.where(j >= 0, k_run[np.clip(j, 0, None)], S.t0)
    ki = np.clip(k - S.t0, 0, len(S.cl) - 1)
    cl_age = (t_ns - S.recv[ki]) / NS
    s2 = S.s2[ki]
    p_cl, z, _ = S.prob(T, k, S.lcl[ki], s2, T - k, K)
    gi = np.clip(np.searchsorted(gt, t_ns, side="right") - 1, 0, len(gt) - 1)
    bi = np.clip(np.searchsorted(sec_of_basis, t_ns // NS, side="right") - 1, 0, len(bmed) - 1)
    comp_lbp = gcomp[gi] - bmed[bi]
    # Why m_info = T − t for the composite: it is a price for "now" (not for second k), so the unknown
    # seconds after k are filled with a fresh estimate; τ counts only the time still to come
    p_cp, _, _ = S.prob(T, k, comp_lbp, s2, (T * NS - t_ns) / NS, K)
    seen = book_at(bk, win, t_ns, "ts_recv")
    df = pl.DataFrame({"win": win, "T": T, "t_ns": t_ns, "m": (T * NS - t_ns) / NS, "y": Y, "p_cl": p_cl, "p_comp": p_cp, "z": np.abs(z),
                       "cl_age_s": cl_age, "bid": seen["bid"], "ask": seen["ask"], "mid": seen["mid"], "age_s": seen["age_s"]})
    return df.filter(pl.col("mid").is_not_null() & (pl.col("ask") - pl.col("bid") < MAX_SPREAD) & (pl.col("cl_age_s") <= 3.0)
                     & pl.col("p_cl").is_not_nan() & pl.col("p_comp").is_not_nan())


def trades(R: pl.DataFrame, bk: pl.DataFrame, fv: str, theta_c: float, order_ms: int, policy: str) -> pl.DataFrame:
    """Taker rule on the receive panel. Signal: p − ask − fee(ask) > θ (buy Up) or bid − p − fee(bid) > θ
    (sell Up). The order is a limit at the price we saw; it meets the venue's book order_ms later (seen by us
    PM_FEED_MS after that) and fills at that book's price if no worse than the limit.
    policy: 'first' = the first signal of each window; 'per_s' = at most one signal per second per window;
    suffix '_m63' = only signals in the last 63 s, where the average is already being fixed and the TWAP
    rule differs most from the point-price rule (τ_eff(63) = 20 s vs 63 s)."""
    th = theta_c / 100
    s = R.with_columns((pl.col(fv) - pl.col("ask") - fee_expr("ask") > th).alias("buy"),
                       (pl.col("bid") - pl.col(fv) - fee_expr("bid") > th).alias("sell"))
    if policy.endswith("_m63"):
        s = s.filter(pl.col("m") <= D_MAIN + TW_LEN)
    s = s.filter(pl.col("buy") | pl.col("sell")).with_columns(pl.when(pl.col("buy")).then(1).otherwise(-1).alias("side"),
                                                             (pl.col("t_ns") // NS).alias("sec"))
    if policy.startswith("first"):
        s = s.sort("t_ns").group_by("win").first()
    else:
        s = s.sort("t_ns").group_by(["win", "sec"]).first()
    if not s.height:
        return s
    s = s.sort("t_ns")
    t_arr = s["t_ns"].to_numpy() + (order_ms + PM_FEED_MS) * 1_000_000
    meet = book_at(bk, s["win"].to_numpy(), t_arr, "ts_recv")
    later = book_at(bk, s["win"].to_numpy(), t_arr + 5 * NS, "ts_recv")
    side = s["side"].to_numpy()
    lim = np.where(side > 0, s["ask"].to_numpy(), s["bid"].to_numpy())
    px = np.where(side > 0, meet["ask"].to_numpy(), meet["bid"].to_numpy())
    filled = np.where(side > 0, px <= lim + 1e-9, px >= lim - 1e-9) & np.isfinite(px)
    f = fee(px)
    y = s["y"].to_numpy()
    pnl_out = side * (y - px) - f
    pnl_5s = side * (later["mid"].to_numpy() - px) - f
    return s.select("win", "t_ns", "m", "z", "side", fv, "bid", "ask").with_columns(
        pl.Series("px", px), pl.Series("filled", filled), pl.Series("fee", f), pl.Series("pnl_outcome", pnl_out), pl.Series("pnl_mid5s", pnl_5s),
        pl.Series("edge_seen", np.where(side > 0, s[fv].to_numpy() - lim, lim - s[fv].to_numpy()) - fee(lim)))


def cluster_boot(fl: pl.DataFrame, col: str, n_windows: int, rng: np.random.Generator, B: int = 4000) -> dict:
    """Per trade: mean and 95 % interval resampling WINDOWS (trades in one window share its outcome, so
    they are not independent). Per window: mean over all windows with zeros where nothing traded."""
    g = fl.group_by("win").agg(pl.col(col).sum().alias("s"), pl.len().alias("n"))
    S, N = g["s"].to_numpy(), g["n"].to_numpy().astype(float)
    i = rng.integers(0, len(S), (B, len(S)))
    per_trade = S[i].sum(1) / N[i].sum(1)
    x = np.zeros(n_windows)
    x[: len(S)] = S
    j = rng.integers(0, n_windows, (B, n_windows))
    per_win = x[j].mean(1)
    return {"per_trade": S.sum() / N.sum(), "pt_lo": np.percentile(per_trade, 2.5), "pt_hi": np.percentile(per_trade, 97.5),
            "per_window": x.mean(), "pw_lo": np.percentile(per_win, 2.5), "pw_hi": np.percentile(per_win, 97.5)}


POLICIES = ["first", "first_m63", "per_s", "per_s_m63"]


def money_table(R: pl.DataFrame, bk: pl.DataFrame, n_windows: int) -> tuple[pl.DataFrame, dict]:
    rng = np.random.default_rng(7)
    rows, keep = [], {}
    for fv in ("p_cl", "p_comp"):
        for policy in POLICIES:
            for order_ms in (ORDER_MS, 100, 300):
                for th in THETAS_C:
                    if order_ms != ORDER_MS and th != 2.0:
                        continue
                    tr = trades(R, bk, fv, th, order_ms, policy)
                    if order_ms == ORDER_MS:
                        keep[(fv, policy, th)] = tr
                    row = {"fair": fv, "policy": policy, "order_ms": order_ms, "theta_c": th}
                    fl = tr.filter(pl.col("filled")) if tr.height else tr
                    if not fl.height:
                        rows.append({**row, "signals": tr.height})
                        continue
                    row.update({"signals": tr.height, "fill_pct": round(100 * fl.height / tr.height, 1), "trades": fl.height, "windows_traded": fl["win"].n_unique(),
                                "median_m_s": round(float(fl["m"].median()), 1), "edge_seen_c": round(100 * float(fl["edge_seen"].mean()), 2),
                                "fee_c": round(100 * float(fl["fee"].mean()), 2)})
                    for k, tag in (("pnl_mid5s", "mid5s"), ("pnl_outcome", "outcome")):
                        b = cluster_boot(fl, k, n_windows, rng)
                        row[f"trade_{tag}_c"] = round(100 * b["per_trade"], 2)
                        row[f"trade_{tag}_ci"] = f"{100 * b['pt_lo']:+.2f} … {100 * b['pt_hi']:+.2f}"
                        row[f"window_{tag}_c"] = round(100 * b["per_window"], 2)
                        row[f"window_{tag}_ci"] = f"{100 * b['pw_lo']:+.2f} … {100 * b['pw_hi']:+.2f}"
                    rows.append(row)
    return pl.DataFrame(rows, infer_schema_length=None), keep


def brier_skill(P: pl.DataFrame, rng: np.random.Generator, B: int = 4000) -> pl.DataFrame:
    """Brier(p) − Brier(mid) by m bin, mean over windows, 95 % interval resampling windows. Negative =
    our fair value forecasts the outcome better than the book."""
    P = P.with_columns(_bin("m", M_BINS, "m_bin"))
    rows = []
    for (mb,), g in P.group_by("m_bin"):
        for fv in ("p_cl", "p_comp", "p_naive"):
            d = g.group_by("win").agg(((pl.col(fv) - pl.col("y")) ** 2 - (pl.col("mid") - pl.col("y")) ** 2).mean().alias("d"))["d"].to_numpy()
            bs = d[rng.integers(0, len(d), (B, len(d)))].mean(1)
            rows.append({"m_bin": mb, "fair": fv, "windows": len(d), "brier_minus_mid": round(float(d.mean()), 4),
                         "ci95": f"{np.percentile(bs, 2.5):+.4f} … {np.percentile(bs, 97.5):+.4f}",
                         # Why only windows with a real difference: in a decided window p = 1.0000 vs a 99.95 ¢ mid
                         # differ by 2.5e-7; counting those as "fair better" says nothing
                         "windows_differing": int((np.abs(d) > 1e-4).sum()), "fair_better_pct": round(100 * float((d[np.abs(d) > 1e-4] < 0).mean()), 1) if (np.abs(d) > 1e-4).any() else None})
    return pl.DataFrame(rows).sort(pl.col("m_bin").str.extract(r"(\d+)").cast(pl.Int32), "fair")


# ---- plots ----------------------------------------------------------------------------------------


def plots(per_m: pl.DataFrame, conv: pl.DataFrame, money: pl.DataFrame, keep: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(14, 4.8))
    m = per_m["m"].to_numpy()
    ax[0].plot(m, per_m["rms_gap_cl_c"], color="#1f77b4", lw=1.8, label="TWAP-aware fair value, Chainlink now")
    ax[0].plot(m, per_m["rms_gap_comp_c"], color="#2ca02c", lw=1.2, ls="--", label="TWAP-aware, venue composite now")
    ax[0].plot(m, per_m["rms_gap_naive_c"], color="#7f7f7f", lw=1.5, ls=":", label="point-price fair value (σ√m, Chainlink spot)")
    ax[0].plot(m, per_m["mean_gap_cl_c"], color="#1f77b4", lw=0.8, alpha=0.6, label="mean gap, TWAP-aware (bias)")
    ax[0].axhline(0, color="k", lw=0.5)
    ax[0].axvline(63, color="grey", lw=0.5)
    ax[0].invert_xaxis()
    ax[0].set_xlabel("seconds to the window end, m")
    ax[0].set_ylabel("fair value − book mid, ¢ (RMS unless noted)")
    ax[0].set_title("How far each fair value sits from the Polymarket mid (venue time)", fontsize=10)
    ax[0].legend(fontsize=7)
    ax[1].plot(m, per_m["brier_mid"], color="#d62728", lw=1.8, label="book mid")
    ax[1].plot(m, per_m["brier_p_cl"], color="#1f77b4", lw=1.5, label="TWAP-aware fair value")
    ax[1].plot(m, per_m["brier_p_naive"], color="#7f7f7f", lw=1.2, ls=":", label="point-price fair value")
    ax[1].invert_xaxis()
    ax[1].set_xlabel("seconds to the window end, m")
    ax[1].set_ylabel("Brier score vs the realised outcome (lower = better)")
    ax[1].set_title("Who forecasts the outcome better, second by second", fontsize=10)
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "gap_by_m.png", dpi=130)
    plt.close(fig)

    fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
    c = conv.filter(pl.col("slope2").is_null())
    for name, col in (("p_cl", "#1f77b4"), ("p_comp", "#2ca02c"), ("p_naive", "#7f7f7f")):
        g = c.filter(pl.col("gap_of") == name)
        ax[0].errorbar(g["h_s"], g["slope"], yerr=1.96 * g["se"], fmt="o-", color=col, capsize=3, label=name)
    ax[0].axhline(0, color="k", lw=0.5)
    ax[0].set_xlabel("horizon h, s")
    ax[0].set_ylabel("slope of Δmid(h) on the gap (95 % CI, clustered by window)")
    ax[0].set_title("Does the book move toward the fair value?", fontsize=10)
    ax[0].legend(fontsize=8)
    mm = money.filter((pl.col("order_ms") == ORDER_MS) & pl.col("trade_outcome_c").is_not_null())
    styles = {("p_cl", "per_s"): ("#1f77b4", "o", -0.3), ("p_comp", "per_s"): ("#2ca02c", "o", -0.1),
              ("p_cl", "per_s_m63"): ("#1f77b4", "s", 0.1), ("p_comp", "per_s_m63"): ("#2ca02c", "s", 0.3)}
    for (fv, pol), (col, mk, off) in styles.items():
        g = mm.filter((pl.col("fair") == fv) & (pl.col("policy") == pol))
        for tag, fill in (("outcome", col), ("mid5s", "white")):
            lo = np.array([float(x.split(" … ")[0]) for x in g[f"trade_{tag}_ci"]])
            hi = np.array([float(x.split(" … ")[1]) for x in g[f"trade_{tag}_ci"]])
            mu = g[f"trade_{tag}_c"].to_numpy()
            ax[1].errorbar(g["theta_c"].to_numpy() + off + (0.05 if tag == "mid5s" else 0), mu, yerr=[mu - lo, hi - mu], fmt=mk, color=col, mfc=fill, capsize=2, lw=0.8,
                           label=f"{fv}, {'last 120 s' if pol == 'per_s' else 'last 63 s'}, at the {'outcome' if tag == 'outcome' else 'mid 5 s later'}")
    ax[1].axhline(0, color="k", lw=0.5)
    ax[1].set_xlabel("threshold θ over the fee, ¢")
    ax[1].set_ylabel("P&L per trade after fees, ¢ (95 % CI)")
    ax[1].set_title("Taker rule, receive clock, 25 ms order path, ≤ 1 trade/s (filled = outcome, open = mid 5 s later)", fontsize=9)
    ax[1].legend(fontsize=6, loc="lower left", ncol=2)
    ax[1].set_ylim(-16, 11)
    fig.tight_layout()
    fig.savefig(out / "convergence_money.png", dpi=130)
    plt.close(fig)


# ---- run ------------------------------------------------------------------------------------------


def run(root: Path, days: list[str], out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    secs, O = load_oracles(root, days)
    S = Settle(secs, O)
    W = pl.read_parquet(Path("research/s2/windows.parquet")).filter((pl.col("start") >= int(secs[0])) & (pl.col("end") <= int(secs[-1])))
    bk = load_book(root, days, W)
    # venue-time composite moved to Chainlink's level (S2 run(): trailing 15-min median basis, lag-aligned)
    t0_ns, V = composite_100ms(root, days)
    lag_bins = 6  # 0.57 s (S2 §2.2) rounded to the 100 ms grid
    comp_at = at_seconds(t0_ns, V["comp"], secs, -lag_bins)
    bs = pl.Series(comp_at - 1e4 * np.log(O["chainlink"]["value"])).fill_nan(None).rolling_median(window_size=900, min_samples=300).shift(1).to_numpy()
    comp_now = at_seconds(t0_ns, V["comp"], secs, 0) - bs
    P = venue_panel(S, W, bk, comp_now)
    by_m, by_z, per_m = gap_tables(P)
    bsk = brier_skill(P, np.random.default_rng(11))
    conv = convergence(P)
    gt, gcomp = recv_composite(root, days)
    R = recv_panel(S, W, bk, gt, gcomp)
    n_win = R["win"].n_unique()
    money, keep = money_table(R, bk, n_win)
    # where the trades sit (base case, per second, θ = 2 ¢)
    loc = []
    for fv in ("p_cl", "p_comp"):
        tr = keep.get((fv, "per_s", 2.0))
        if tr is not None and tr.height:
            fl = tr.filter(pl.col("filled"))
            loc.append(fl.with_columns(pl.col("m").ceil().cast(pl.Int64)).with_columns(_bin("m", M_BINS, "m_bin")).group_by("m_bin").agg(
                pl.len().alias("trades"), pl.col("win").n_unique().alias("windows"), (100 * pl.col("pnl_outcome").mean()).round(2).alias("per_trade_outcome_c"),
                (100 * pl.col("pnl_mid5s").mean()).round(2).alias("per_trade_mid5s_c"), (100 * pl.col("edge_seen").mean()).round(2).alias("edge_seen_c"),
                (100 * pl.col("px")).median().alias("median_px_c")).with_columns(pl.lit(fv).alias("fair")).sort(pl.col("m_bin").str.extract(r"(\d+)").cast(pl.Int32)))
    loc = pl.concat(loc) if loc else pl.DataFrame()
    for name, df in (("brier_skill", bsk), ("gap_by_m", by_m), ("gap_by_moneyness", by_z), ("gap_per_second", per_m), ("convergence", conv), ("money", money), ("trades_by_m", loc)):
        df.write_csv(out / f"{name}.csv")
    plots(per_m, conv, money, keep, out)
    md = [f"# S2 last-minute test — {', '.join(days)}", "",
          f"Venue-time panel: {P.height} window-seconds, {P['win'].n_unique()} windows. Receive-clock panel: {R.height} 100 ms steps, {n_win} windows.", "",
          "## Gap by seconds to the end", _md(by_m), "## Gap by moneyness |ln F − ln K| / (σ√τ)", _md(by_z),
          "## Brier(fair) − Brier(mid), mean over windows, 95 % CI resampling windows (negative = fair value better)", _md(bsk),
          "## Convergence: Δmid(h) on the gap, ¢ on ¢, SE clustered by window", _md(conv),
          "## Taker rule (receive clock, 1 share, after fees)", _md(money), "## Where the trades sit (θ = 2 ¢, one per second)", _md(loc) if loc.height else ""]
    (out / "tables.md").write_text("\n".join(md))
    head = {"windows_venue": P["win"].n_unique(), "windows_recv": n_win, "rows_venue": P.height, "rows_recv": R.height}
    json.dump(head, (out / "headline.json").open("w"))
    return head


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", default="2026-11-13,2026-11-14,2026-11-15")
    ap.add_argument("--root", default="data_vps")
    ap.add_argument("--out", default="research/s2_lastminute")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    print(run(Path(a.root), a.days.split(","), Path(a.out)))


if __name__ == "__main__":
    main()
