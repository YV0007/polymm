"""S5 of the nowcast plan, steps 2 and 3: the nowcast in contract units, and whether the book follows it.

    polymm-feeds s5 --days 2026-11-13,2026-11-14,2026-11-15,2026-11-16 [--out research/s5] [--streams reports/s5]

Everything here runs on OUR receive clock: a 100 ms bin t holds what had reached the VPS by t (the grid's
rows, D-044), not what the venues had stamped. That is the clock an engine would trade on.

Step 2 — from a BTC price to the probability of Up (one window = one 15-minute market, strike K =
priceToBeat, settlement = Chainlink's 60-second TWAP over the seconds [T−62, T−3], S2):

    s*_t        = P̄_t + β̃_t − μ_t                       P̄: fresh average of the three perps' microprices,
                                                          β̃: the USDT/USD level (S3), μ: a slow level offset
    E[ln TWAP]  = (Σ printed seconds + n_f · s*_t) / 60   the printed part is known (prints received by t),
                                                          the n_f remaining seconds are expected at s*_t
    p*_t        = Φ( (E[ln TWAP] − ln K) / (λ σ_t √τ_eff(m)) )    m = T − t, τ_eff the TWAP variance law (S2)

λ is the one fitted number: realised / predicted settlement variance on the training days. Four versions of
the price feed the same formula:
    a  fresh perps, S3 level          μ = trailing 15-min median of (P̄ + β̃ − Chainlink), venue clock
    b  fresh perps, composite level   μ = trailing 60 s median of (P̄ + β̃ − ŝ), ŝ = S4's composite (R2s)
    c  the late composite itself      ŝ (lagged, smoothed, 0.30 bp vs the print) as the price
    d  today's quoting fair value     stage 3/4's walk-forward p_fair per second (reports/sim/<day>/fair_sec)
Checks: calibration against outcomes (deciles, Brier vs the book), the gap to the book by time to go, and the
delta check (the book's ¢ move per model ¢ move).

Step 3 — κ(h), the share of the gap to the book that the book closes in the next h seconds:

    book_{t+h} − book_t = α + κ_h · (100 p*_t − book_t) + γ · (book_t − book_{t−1 s}) + e        [¢]

κ is fitted on the days before (OOS R² on the day), and estimated on the day itself with a block-bootstrap
band over 15-minute windows. Kill rule: κ's band includes 0 at h = 1 s on the lockbox.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import polars as pl

from ..vol import norm_cdf
from . import s4_composite as s4
from .grid import NS, STEP_NS
from .s0_report import _clean_mask, _md, read_day, read_table, series_on_venue_clock
from .s2_settlement import D_MAIN, TW_LEN, WIN_S, at_seconds, load_oracles, resolved_windows, tau_eff, trailing_sigma2
from .s3_currency import trailing_median, usdt_series

log = logging.getLogger(__name__)

PERPS = ["bn_perp", "okx", "bybit"]  # S1's co-leaders, S4 §3c: the signal the book follows
MAX_FILL = 20  # a quote is current for 2 s on the receive clock too
CL_MAX_AGE_NS = 5 * NS  # a Chainlink print older than 5 s is a feed gap, not a price
RECV_LAG_S = 2  # per-second venue-clock quantities (μ, σ², ŝ) used at receive time t are taken for second ⌊t⌋ − 2: the
# Chainlink print of second s reaches us a median 1.16 s (p95 1.75 s) after s, so anything built with CL_s is known by s + 2
COMP_LAG_BINS = 2  # S4's composite for second s uses venue quotes up to s (lag ≥ 0) that reached us by s + 0.13 s → known at s + 0.2
P_CLIP = 1e-3
LAM_M = [10, 15, 20, 30, 40, 50, 60, 63, 70, 90, 120, 180, 300, 600, 900]  # seconds to go at which λ is fitted (S2's grid, m ≥ 10 s)
HORIZONS = {"0.2 s": 2, "0.5 s": 5, "1 s": 10, "2 s": 20, "5 s": 50}  # Step 3 horizons in 100 ms bins
TTG = [("> 5 min", 300.0, 900.0), ("1–5 min", 60.0, 300.0), ("10–60 s", 10.0, 60.0), ("3–10 s", 3.0, 10.0)]  # seconds to go
ROLL_S = 30  # the first 30 s of a window: the book is still forming (S1's edge mask)
BOOK_LO, BOOK_HI = 5.0, 95.0  # ¢: outside, a 1 ¢ tick is a large move in log-odds and the gap is not comparable
VERSIONS = {"a": "fresh perps, S3 level", "b": "fresh perps, composite level", "c": "late composite", "d": "today's fair value"}
N_BOOT = 500


# ---- data on the receive clock -------------------------------------------------------------------------


def recv_series(root: Path, days: list[str]) -> tuple[int, dict[str, np.ndarray]]:
    """Everything the engine would have had at each 100 ms receive bin, on one axis over all days:
    per venue the log microprice (bp), the last Chainlink print (bp) and the second it is for, the Polymarket
    Up mid and spread (¢) with its window start, and β (bp). A venue quote holds for at most 2 s; a Chainlink
    print for 5 s; the book is never carried across windows (the grid's own rule)."""
    ws = read_table(root, "feeds_clean_windows", days)
    parts = []
    for d in days:
        cols = [f"{s}_{c}" for s in s4.VENUES for c in ("ts_recv", "micro")] + \
            ["chainlink_ts_recv", "chainlink_ts_price", "chainlink_px", "pm_bid", "pm_ask", "win", "usdt_bid", "usdt_ask"]
        g = read_day(root, d, cols)
        if g.height < 10_000:
            continue
        t = g["t"].to_numpy()
        S = {}
        for s in s4.VENUES:
            # Why series_on_venue_clock with the RECEIVE stamp: it ceils each update to the bin it became visible in
            # (the grid row itself), keeps only clean updates and stops the fill after 2 s, exactly as on venue time
            tv = g[f"{s}_ts_recv"].fill_null(0).to_numpy()
            px = g[f"{s}_micro"].to_numpy()
            S[s] = 1e4 * series_on_venue_clock(tv, np.log(np.where(px > 0, px, np.nan)), _clean_mask(ws, [s], g["t"]).to_numpy(), t, MAX_FILL)
        age = t - g["chainlink_ts_recv"].fill_null(0).to_numpy()
        px = g["chainlink_px"].to_numpy()
        fresh = (age <= CL_MAX_AGE_NS) & (px > 0)
        S["cl"] = np.where(fresh, 1e4 * np.log(np.where(px > 0, px, np.nan)), np.nan)
        S["cl_sec"] = np.where(fresh, g["chainlink_ts_price"].fill_null(0).to_numpy() // NS, -1)
        bid, ask = g["pm_bid"].to_numpy(), g["pm_ask"].to_numpy()
        okb = (ask > bid) & (bid > 0)
        S["book"] = np.where(okb, (bid + ask) / 2 * 100, np.nan)
        S["spread"] = np.where(okb, (ask - bid) * 100, np.nan)
        S["win"] = g["win"].fill_null(0).to_numpy()
        um = ((g["usdt_bid"] + g["usdt_ask"]) / 2).to_numpy()
        S["beta"] = 1e4 * np.log(np.where(um > 0, um, np.nan))
        parts.append((t, S))
    t0 = int(min(t[0] for t, _ in parts))
    n = (int(max(t[-1] for t, _ in parts)) - t0) // STEP_NS + 1
    out = {k: np.full(n, np.nan) for k in parts[0][1]}
    out["cl_sec"] = np.full(n, -1, np.int64)
    out["win"] = np.zeros(n, np.int64)
    for t, S in parts:
        i = ((t - t0) // STEP_NS).astype(np.int64)
        for k, v in S.items():
            out[k][i] = v
    return t0, out


def composite_seconds(root: Path, days: list[str], secs: np.ndarray, t0v: int, V: dict, beta_s: np.ndarray, cl: np.ndarray,
                      s4_root: Path) -> np.ndarray:
    """S4's composite (R2s: lag, smoothing window and weights per venue) per second on the venue clock, with each
    day's own walk-forward parameters read from research/s4 (fitted on the days before that day; the first day,
    training only in S4, takes the first scored day's). Why read, not refit: the parameters are S4's result and
    the folds stay as they were scored."""
    nz, wt = pl.read_csv(s4_root / "venues.csv"), pl.read_csv(s4_root / "weights.csv").filter(pl.col("method") == "w_ls_smooth")
    sday = (secs * NS).astype("datetime64[ns]").astype("datetime64[D]").astype(str)
    out = np.full(len(secs), np.nan)
    first = sorted(nz["day"].unique().to_list())[0]
    for d in days:
        pd = d if d in nz["day"].to_list() else first
        rows = {r["venue"]: r for r in nz.filter(pl.col("day") == pd).iter_rows(named=True)}
        w = wt.filter(pl.col("day") == pd).row(0, named=True)
        Z = np.column_stack([s4.convert(at_seconds(t0v, s4.trailing_mean(V[s], max(rows[s]["smooth_window_ms"] // 100, 1)), secs,
                                                   -(rows[s]["smoothed_lag_ms"] // 100)), beta_s, cl, s in s4.USD_VENUES) for s in s4.VENUES])
        wv = np.array([w[s] for s in s4.VENUES])
        wv = wv / wv.sum()  # Why: rounded CSV weights must sum to 1 exactly (0.001 × 110 000 bp = 110 bp of level otherwise)
        m = sday == d
        comp = np.where(np.isfinite(Z).all(1), np.nan_to_num(Z) @ wv, np.nan)
        out[m] = comp[m]
    return out


# ---- step 2: the nowcast -----------------------------------------------------------------------------------


def _at_sec(x_sec: np.ndarray, secs: np.ndarray, tb: np.ndarray, lag_s: int) -> np.ndarray:
    """A per-second (venue-clock) array sampled at receive bins tb for second ⌊t⌋ − lag_s."""
    i = tb // NS - int(secs[0]) - lag_s
    ok = (i >= 0) & (i < len(x_sec))
    out = np.full(len(tb), np.nan)
    out[ok] = x_sec[i[ok]]
    return out


def expected_twap(tb: np.ndarray, win: np.ndarray, cl_sec_recv: np.ndarray, cl_by_sec: np.ndarray, secs: np.ndarray, s_now: np.ndarray) -> np.ndarray:
    """E[ln TWAP_T] (bp) at every bin: the mean of the printed averaged seconds that had reached us (the last
    received print is for second cl_sec_recv) and s_now for the rest. Seconds with no print count as future.
    Why cumulative sums: 3.5 M bins × 60 seconds is one vectorised difference, not a loop."""
    z = np.nan_to_num(cl_by_sec)
    cs, cn = np.r_[0, np.cumsum(z)], np.r_[0, np.cumsum(np.isfinite(cl_by_sec))]
    T = win + WIN_S
    lo, hi = T - D_MAIN - TW_LEN + 1 - int(secs[0]), T - D_MAIN - int(secs[0])
    k_hi = np.minimum(hi, cl_sec_recv - int(secs[0]))
    ok = (win > 0) & (lo >= 0) & (hi < len(cl_by_sec))
    lo_c, k_c = np.clip(lo, 0, len(cl_by_sec) - 1), np.clip(k_hi, -1, len(cl_by_sec) - 1)
    has = ok & (k_c >= lo_c)
    ssum = np.where(has, cs[k_c + 1] - cs[lo_c], 0.0)
    n = np.where(has, cn[k_c + 1] - cn[lo_c], 0)
    out = np.where(ok, (ssum + (TW_LEN - n) * s_now) / TW_LEN, np.nan)
    return out


def up_probability(e_twap: np.ndarray, k_bp: np.ndarray, sig2: np.ndarray, m: np.ndarray, lam: float) -> np.ndarray:
    """p* = Φ((E − ln K) / (λ σ √τ_eff(m))), clipped to [P_CLIP, 1 − P_CLIP]. τ_eff → 0 in the last 3 s: the
    outcome is decided, p* goes to the clip."""
    with np.errstate(divide="ignore", invalid="ignore"):
        sd = lam * np.sqrt(sig2 * tau_eff(m))
        d = (e_twap - k_bp) / sd
        d = np.where((sd == 0) & np.isfinite(e_twap - k_bp), np.sign(e_twap - k_bp) * 40.0, d)
    p = np.full(len(d), np.nan)
    fin = np.isfinite(d)
    p[fin] = np.clip(norm_cdf(d[fin]), P_CLIP, 1 - P_CLIP)
    return p


def fit_lambda(tb: np.ndarray, win: np.ndarray, e_twap: np.ndarray, sig2: np.ndarray, W: pl.DataFrame, train_wins: set) -> tuple[float, int]:
    """λ² = Σ e² / Σ σ² τ_eff over the training windows at the seconds to go in LAM_M, e = final − E[ln TWAP] (bp).
    Why one number: S2 found the τ_eff law holds (variance ratio 0.9–1.3 by m); λ absorbs its average level
    so the probabilities are neither over- nor under-confident on the training days."""
    t0 = int(tb[0])
    num = den = 0.0
    n = 0
    for r in W.filter(pl.col("final").is_not_null()).iter_rows(named=True):
        if r["start"] not in train_wins:
            continue
        fin = 1e4 * np.log(r["final"])
        for m in LAM_M:
            i = ((r["end"] - m) * NS - t0) // STEP_NS
            if 0 <= i < len(tb) and np.isfinite(e_twap[i]) and np.isfinite(sig2[i]):
                te = float(tau_eff(np.array([float(m)]))[0])
                if te > 0:
                    num += (fin - e_twap[i]) ** 2
                    den += sig2[i] * te
                    n += 1
    return (float(np.sqrt(num / den)) if den > 0 else 1.0), n


# ---- statistics ---------------------------------------------------------------------------------------------


def ols_blocks(X: np.ndarray, y: np.ndarray, blocks: np.ndarray, n_boot: int = N_BOOT, seed: int = 11) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """OLS and a 95 % band per coefficient from resampling whole blocks (15-minute windows): the per-block
    moments X'X and X'y are summed over the drawn blocks, so each draw is one small solve."""
    u, inv = np.unique(blocks, return_inverse=True)
    k = X.shape[1]
    G = np.zeros((len(u), k, k))
    h = np.zeros((len(u), k))
    for j in range(k):
        h[:, j] = np.bincount(inv, X[:, j] * y, minlength=len(u))
        for l in range(j, k):
            G[:, j, l] = G[:, l, j] = np.bincount(inv, X[:, j] * X[:, l], minlength=len(u))
    coef = np.linalg.solve(G.sum(0), h.sum(0))
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(u), (n_boot, len(u)))
    bs = np.array([np.linalg.solve(G[d].sum(0), h[d].sum(0)) for d in draws])
    r2 = 1 - np.sum((y - X @ coef) ** 2) / np.sum((y - y.mean()) ** 2)
    return coef, np.percentile(bs, 2.5, 0), np.percentile(bs, 97.5, 0), float(r2)


def ttg_bucket(m: np.ndarray) -> np.ndarray:
    out = np.full(len(m), "", dtype=object)
    for name, lo, hi in TTG:
        out[(m > lo) & (m <= hi)] = name
    return out


# ---- step 2 checks ----------------------------------------------------------------------------------------


def calibration(P: dict, book: np.ndarray, m: np.ndarray, win: np.ndarray, outcome: np.ndarray, test: np.ndarray, day: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    """At whole seconds of the day's windows with a known outcome: Brier score per version and for the book, by
    time to go, with a window-bootstrap band on (model − book); and the reliability table of version b in
    deciles. Why whole seconds: 100 ms bins add nothing to a 15-minute outcome and inflate the counts."""
    sec = test & np.isfinite(outcome) & np.isfinite(book) & (m > D_MAIN)
    rows, rel = [], []
    bucket = ttg_bucket(m)
    rng = np.random.default_rng(5)
    for name, _, _ in TTG + [("all", 0, 0)]:
        sel = sec & ((bucket == name) if name != "all" else (m > D_MAIN))
        if sel.sum() < 100:
            continue
        y = outcome[sel]
        u, inv = np.unique(win[sel], return_inverse=True)
        draws = rng.integers(0, len(u), (N_BOOT, len(u)))
        cnt = np.bincount(inv, minlength=len(u))
        b_book = np.bincount(inv, (book[sel] / 100 - y) ** 2, minlength=len(u))
        for v, p in P.items():
            okv = np.isfinite(p[sel])
            if okv.sum() < 100:
                continue
            b_v = np.bincount(inv, np.where(okv, (np.nan_to_num(p[sel]) - y) ** 2, 0.0), minlength=len(u))
            c_v = np.bincount(inv, okv.astype(float), minlength=len(u))
            bb = np.bincount(inv, np.where(okv, (book[sel] / 100 - y) ** 2, 0.0), minlength=len(u))
            diff = (b_v[draws].sum(1) - bb[draws].sum(1)) / c_v[draws].sum(1)
            rows.append({"day": day, "ttg": name, "version": v, "seconds": int(okv.sum()), "windows": len(u),
                         "brier_model": float(b_v.sum() / c_v.sum()), "brier_book": float(bb.sum() / c_v.sum()),
                         "brier_diff": float((b_v.sum() - bb.sum()) / c_v.sum()), "brier_diff_lo": float(np.percentile(diff, 2.5)),
                         "brier_diff_hi": float(np.percentile(diff, 97.5)), "brier_half": float(np.mean((0.5 - y) ** 2))})
        pb = P["b"][sel]
        okb = np.isfinite(pb)
        edges = np.linspace(0, 1, 11)
        dec = np.clip(np.digitize(pb[okb], edges) - 1, 0, 9)
        for q in range(10):
            mq = dec == q
            if mq.sum():
                rel.append({"day": day, "ttg": name, "decile": q, "p_mean": float(pb[okb][mq].mean()), "up_freq": float(y[okb][mq].mean()),
                            "book_mean": float(book[sel][okb][mq].mean() / 100), "seconds": int(mq.sum()), "windows": int(len(np.unique(win[sel][okb][mq])))})
    return pl.DataFrame(rows), pl.DataFrame(rel)


def book_gap(P: dict, book: np.ndarray, spread: np.ndarray, m: np.ndarray, test: np.ndarray, day: str) -> pl.DataFrame:
    """Gap between each version (¢) and the book mid by time to go: mean, RMS, median absolute, and the share of
    bins where the gap exceeds half the spread (the model would quote through the book's touch)."""
    rows = []
    bucket = ttg_bucket(m)
    base = test & np.isfinite(book) & (book > BOOK_LO) & (book < BOOK_HI)
    for name, _, _ in TTG:
        sel = base & (bucket == name)
        for v, p in P.items():
            g = 100 * p[sel] - book[sel]
            ok = np.isfinite(g)
            if ok.sum() < 100:
                continue
            g, sp = g[ok], spread[sel][ok]
            rows.append({"day": day, "ttg": name, "version": v, "bins": int(ok.sum()), "mean_gap_c": float(g.mean()), "rms_gap_c": float(np.sqrt(np.mean(g ** 2))),
                         "median_abs_gap_c": float(np.median(np.abs(g))), "p90_abs_gap_c": float(np.percentile(np.abs(g), 90)),
                         "mean_spread_c": float(np.nanmean(sp)), "share_gap_beyond_half_spread": float(np.mean(np.abs(g) > np.nan_to_num(sp, nan=1.0) / 2))})
    return pl.DataFrame(rows)


def delta_check(p: np.ndarray, book: np.ndarray, m: np.ndarray, win: np.ndarray, test: np.ndarray, day: str, h: int = 10) -> pl.DataFrame:
    """The book's catch-up on the model's LAST move: book_{t+1 s} − book_t on 100 (p*_t − p*_{t−1 s}), by time
    to go. The slope is the share of the model's previous-second move the book still makes in the next second
    (0 = the book had already moved or never follows; `catchup` below gives the contemporaneous share by horizon)."""
    n = len(p)
    dp = np.full(n, np.nan)
    dp[h:] = 100 * (p[h:] - p[:-h])
    y = np.full(n, np.nan)
    y[:-h] = book[h:] - book[:-h]
    same = np.zeros(n, bool)
    same[:-h] = win[h:] == win[:-h]
    same[h:] &= win[h:] == win[:-h]
    rows = []
    bucket = ttg_bucket(m)
    base = test & same & np.isfinite(dp) & np.isfinite(y) & (book > BOOK_LO) & (book < BOOK_HI) & (m > D_MAIN + h / 10)
    for name, _, _ in TTG:
        sel = base & (bucket == name)
        if sel.sum() < 1000:
            continue
        X = np.column_stack([np.ones(sel.sum()), dp[sel]])
        coef, lo, hi, r2 = ols_blocks(X, y[sel], win[sel])
        rows.append({"day": day, "ttg": name, "bins": int(sel.sum()), "slope": float(coef[1]), "slope_lo": float(lo[1]), "slope_hi": float(hi[1]), "r2": r2,
                     "sd_model_move_c": float(dp[sel].std()), "sd_book_move_c": float(y[sel].std())})
    return pl.DataFrame(rows)


def catchup(p: np.ndarray, book: np.ndarray, m: np.ndarray, win: np.ndarray, test: np.ndarray, day: str) -> pl.DataFrame:
    """Contemporaneous: book_{t+h} − book_t on 100 (p*_{t+h} − p*_t) for h = 1 … 60 s, outside the last minute
    (τ_eff makes the model swing there). A slope rising to 1 with h says the book follows the model's moves
    fully, with a delay of the order of the h where it gets there; the R² says how much of the book's move
    over h is the model's move."""
    rows = []
    n = len(p)
    for h in (10, 20, 50, 100, 300, 600):
        y, x = np.full(n, np.nan), np.full(n, np.nan)
        y[:-h] = book[h:] - book[:-h]
        x[:-h] = 100 * (p[h:] - p[:-h])
        same = np.zeros(n, bool)
        same[:-h] = win[h:] == win[:-h]
        sel = test & same & np.isfinite(y) & np.isfinite(x) & (book > BOOK_LO) & (book < BOOK_HI) & (m > D_MAIN + TW_LEN + h / 10)
        if sel.sum() < 1000:
            continue
        coef, lo, hi, r2 = ols_blocks(np.column_stack([np.ones(sel.sum()), x[sel]]), y[sel], win[sel], n_boot=200)
        rows.append({"day": day, "horizon_s": h / 10, "bins": int(sel.sum()), "slope": float(coef[1]), "slope_lo": float(lo[1]), "slope_hi": float(hi[1]),
                     "r2": r2, "sd_model_move_c": float(x[sel].std()), "sd_book_move_c": float(y[sel].std())})
    return pl.DataFrame(rows)


def gap_persistence(p: np.ndarray, book: np.ndarray, m: np.ndarray, win: np.ndarray, test: np.ndarray, day: str) -> pl.DataFrame:
    """What the gap 100 p* − book is made of, outside the last minute: its autocorrelation by lag and the split
    of its variance into a per-window level (mean gap of the window) and the wiggle around it. A gap that is
    a persistent level is a disagreement (σ, skew, level), not a book that is late."""
    g = np.where(test & np.isfinite(book) & (book > BOOK_LO) & (book < BOOK_HI) & (m > D_MAIN + TW_LEN), 100 * p - book, np.nan)
    ok = np.isfinite(g)
    if ok.sum() < 1000:
        return pl.DataFrame()
    rows = {"day": day, "bins": int(ok.sum()), "gap_sd_c": float(np.nanstd(g))}
    for h in (10, 50, 300, 600, 1800, 3000):
        both = ok[:-h] & ok[h:] & (win[:-h] == win[h:])
        rows[f"autocorr_{h // 10}s"] = float(np.corrcoef(g[:-h][both], g[h:][both])[0, 1]) if both.sum() > 100 else None
    lv = pl.DataFrame({"win": win[ok], "g": g[ok]}).group_by("win").agg(pl.col("g").mean().alias("mg"), pl.col("g").var().alias("vg"))
    rows["var_between_windows_c2"] = float(lv["mg"].var())
    rows["var_within_window_c2"] = float(lv["vg"].mean())
    return pl.DataFrame([rows])


# ---- step 3: κ(h) ----------------------------------------------------------------------------------------


def kappa(P: dict, book: np.ndarray, m: np.ndarray, win: np.ndarray, tb: np.ndarray, train: np.ndarray, test: np.ndarray, day: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    """For every version and horizon: κ fitted on the training bins and scored out of sample on the day
    (R² of the book's next move), and κ estimated on the day with its window-bootstrap band; the second
    table splits the day's κ by time to go. Same bins for every version at a given horizon."""
    n = len(book)
    ctrl = np.full(n, np.nan)
    ctrl[10:] = book[10:] - book[:-10]
    ctrl[10:][win[10:] != win[:-10]] = np.nan
    gaps = {v: 100 * p - book for v, p in P.items()}
    rows, rows_ttg = [], []
    bucket = ttg_bucket(m)
    for hname, h in HORIZONS.items():
        y = np.full(n, np.nan)
        y[:-h] = book[h:] - book[:-h]
        y[:-h][win[h:] != win[:-h]] = np.nan
        base = np.isfinite(y) & np.isfinite(ctrl) & (book > BOOK_LO) & (book < BOOK_HI) & (m > D_MAIN + h / 10) & ((tb // NS - win) >= ROLL_S)
        # Why versions a–c share one bin set and d does not: d exists only on days the simulator has run on
        # (a per-second series); forcing it on every version would drop the lockbox day
        for v in ("a", "b", "c"):
            base &= np.isfinite(gaps[v])
        if (base & test).sum() < 1000:
            continue
        for v, g in gaps.items():
            X = np.column_stack([np.ones(n), g, ctrl])
            okv = base & np.isfinite(g)
            tr, te = okv & train, okv & test
            if te.sum() < 1000:
                continue
            r2_oos = kap_tr = None
            if tr.sum() > 1000:
                c_tr = np.linalg.lstsq(X[tr], y[tr], rcond=None)[0]
                e = y[te] - X[te] @ c_tr
                r2_oos = float(1 - np.sum(e ** 2) / np.sum((y[te] - y[tr].mean()) ** 2))
                kap_tr = float(c_tr[1])
            coef, lo, hi, r2 = ols_blocks(X[te], y[te], win[te])
            rows.append({"day": day, "horizon": hname, "h_bins": h, "version": v, "bins": int(te.sum()), "kappa": float(coef[1]), "kappa_lo": float(lo[1]),
                         "kappa_hi": float(hi[1]), "r2_in_day": r2, "kappa_train": kap_tr, "r2_oos": r2_oos, "gamma_book": float(coef[2]),
                         "sd_gap_c": float(g[te].std()), "sd_move_c": float(y[te].std())})
            for name, _, _ in TTG:
                sel = te & (bucket == name)
                if sel.sum() < 1000:
                    continue
                c2, l2, h2, r22 = ols_blocks(X[sel], y[sel], win[sel])
                rows_ttg.append({"day": day, "horizon": hname, "version": v, "ttg": name, "bins": int(sel.sum()), "kappa": float(c2[1]),
                                 "kappa_lo": float(l2[1]), "kappa_hi": float(h2[1]), "r2": r22, "sd_gap_c": float(g[sel].std())})
        # the book's own past only: what the gap adds is R² above this
        X0 = np.column_stack([np.ones(n), ctrl])
        te = base & test
        c0, l0, h0, r20 = ols_blocks(X0[te], y[te], win[te])
        rows.append({"day": day, "horizon": hname, "h_bins": h, "version": "book only", "bins": int(te.sum()), "kappa": None, "kappa_lo": None,
                     "kappa_hi": None, "r2_in_day": r20, "kappa_train": None, "r2_oos": None, "gamma_book": float(c0[1]), "sd_gap_c": None, "sd_move_c": float(y[te].std())})
    return pl.DataFrame(rows), pl.DataFrame(rows_ttg)


# ---- plots -------------------------------------------------------------------------------------------------


def plot_kappa(K: pl.DataFrame, day: str, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    g = K.filter((pl.col("day") == day) & (pl.col("version") != "book only"))
    for v, lab in VERSIONS.items():
        r = g.filter(pl.col("version") == v).sort("h_bins")
        if not r.height:
            continue
        x = r["h_bins"].to_numpy() / 10
        ax[0].errorbar(x, r["kappa"], yerr=[r["kappa"] - r["kappa_lo"], r["kappa_hi"] - r["kappa"]], fmt="o-", ms=4, capsize=2, label=f"{v}: {lab}")
        ax[1].plot(x, 100 * r["r2_oos"].to_numpy(), "o-", ms=4, label=f"{v}: {lab}")
    b = K.filter((pl.col("day") == day) & (pl.col("version") == "book only")).sort("h_bins")
    ax[1].plot(b["h_bins"].to_numpy() / 10, 100 * b["r2_in_day"].to_numpy(), "k:", label="book's own past only")
    ax[0].axhline(0, color="grey", lw=0.8)
    ax[0].set(xlabel="horizon h (s)", ylabel="κ(h): share of the gap the book closes", title=f"κ(h) with 95 % window-bootstrap bands, {day}")
    ax[1].set(xlabel="horizon h (s)", ylabel="out-of-sample R² of the book's next move (%)", title="How much of the book's next move the gap explains")
    ax[0].legend(fontsize=8)
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "kappa.png", dpi=130)
    plt.close(fig)


def plot_calibration(R: pl.DataFrame, day: str, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.6))
    g = R.filter((pl.col("day") == day) & (pl.col("ttg") == "all")).sort("decile")
    ax[0].plot([0, 1], [0, 1], "k:", lw=0.8)
    ax[0].plot(g["p_mean"], g["up_freq"], "o-", label="model b: realised Up share")
    ax[0].plot(g["p_mean"], g["book_mean"], "s--", ms=4, label="book mid in the same bins")
    ax[0].set(xlabel="model probability p* (version b)", ylabel="realised share of Up / book mid", title=f"Reliability, {day}, all seconds")
    ax[0].legend(fontsize=8)
    for name, _, _ in TTG:
        r = R.filter((pl.col("day") == day) & (pl.col("ttg") == name)).sort("decile")
        if r.height:
            ax[1].plot(r["p_mean"], r["up_freq"], "o-", ms=3, label=name)
    ax[1].plot([0, 1], [0, 1], "k:", lw=0.8)
    ax[1].set(xlabel="model probability p*", ylabel="realised share of Up", title="By time to go")
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "calibration.png", dpi=130)
    plt.close(fig)


# ---- run ---------------------------------------------------------------------------------------------------


def run(root: Path, days: list[str], out: Path, streams: Path = Path("reports/s5"), s4_root: Path = Path("research/s4"),
        sim_root: Path = Path("reports/sim")) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    streams.mkdir(parents=True, exist_ok=True)
    # venue clock, per second: Chainlink, β, the perps' level vs Chainlink (μ_a), σ², the composite and the perps' level vs it (μ_b)
    secs, O = load_oracles(root, days)
    cl = 1e4 * np.log(O["chainlink"]["value"])
    t0v, V = s4.venue_series(root, days, "micro")
    beta_s = trailing_median(at_seconds(t0v, usdt_series(root, days, t0v, len(V["bn_perp"])), secs), 60, 30)
    Lv = np.vstack([at_seconds(t0v, V[s], secs, 0) for s in PERPS])
    pbar_v = np.where(np.isfinite(Lv).all(0), Lv.mean(0), np.nan) + beta_s
    mu_a = trailing_median(pbar_v - cl)
    comp_v = composite_seconds(root, days, secs, t0v, V, beta_s, cl, s4_root)
    mu_b = trailing_median(pbar_v - comp_v, 60, 30)
    sig2_v = trailing_sigma2(secs, cl)
    W = resolved_windows(secs, Path("research/s2/windows.parquet"))
    # receive clock, per 100 ms bin
    t0, R = recv_series(root, days)
    n = len(R["book"])
    tb = t0 + np.arange(n) * STEP_NS
    Lr = np.vstack([R[s] for s in PERPS])
    pbar_r = np.where(np.isfinite(Lr).all(0), Lr.mean(0), np.nan) + R["beta"]
    S = {"a": pbar_r - _at_sec(mu_a, secs, tb, RECV_LAG_S), "b": pbar_r - _at_sec(mu_b, secs, tb, RECV_LAG_S),
         "c": _at_sec(comp_v, secs, tb - COMP_LAG_BINS * STEP_NS, 0)}
    sig2 = _at_sec(sig2_v, secs, tb, RECV_LAG_S)
    win = R["win"]
    m = (win + WIN_S) - tb / NS
    kmap = {r["start"]: 1e4 * np.log(r["ptb"]) for r in W.iter_rows(named=True) if r["ptb"]}
    omap = {r["start"]: float(r["final"] >= r["ptb"]) for r in W.iter_rows(named=True) if r["ptb"] and r["final"]}
    k_bp = np.array([kmap.get(w, np.nan) for w in win])
    outcome = np.array([omap.get(w, np.nan) for w in win])
    bday = tb.astype("datetime64[ns]").astype("datetime64[D]").astype(str)
    E = {v: expected_twap(tb, win, R["cl_sec"], cl, secs, s) for v, s in S.items()}
    cal, rel, gap, dl, cu, gp, kap, kap_ttg, lam_rows = [], [], [], [], [], [], [], [], []
    for k, d in enumerate(days[1:], start=1):
        train, test = np.isin(bday, days[:k]), bday == d
        fold = "lockbox" if d == days[-1] else "test"
        train_wins = {int(w) for w in np.unique(win[train]) if w > 0}
        lam, n_lam = fit_lambda(tb, win, E["b"], sig2, W, train_wins)
        lam_rows.append({"day": d, "fold": fold, "lambda": lam, "fit_points": n_lam, "train_days": ",".join(days[:k])})
        P = {v: up_probability(E[v], k_bp, sig2, m, lam) for v in S}
        P["d"] = fair_value_bins(sim_root, d, tb, win, test)
        c_, r_ = calibration(P, R["book"], m, win, outcome, test, d)
        cal.append(c_)
        rel.append(r_)
        gap.append(book_gap(P, R["book"], R["spread"], m, test, d))
        dl.append(delta_check(P["b"], R["book"], m, win, test, d))
        cu.append(catchup(P["b"], R["book"], m, win, test, d))
        gp.append(gap_persistence(P["b"], R["book"], m, win, test, d))
        k_, kt_ = kappa(P, R["book"], m, win, tb, train, test, d)
        kap.append(k_)
        kap_ttg.append(kt_)
        # Why write every bin of the day: Step 4 feeds the simulator with this series as the fair value
        pl.DataFrame({"t": tb[test], "win": win[test], "m_s": m[test], "book_c": R["book"][test], "p_a": P["a"][test], "p_b": P["b"][test],
                      "p_c": P["c"][test], "p_d": P["d"][test], "s_b_bp": S["b"][test], "e_twap_b_bp": E["b"][test], "k_bp": k_bp[test],
                      "sig2": sig2[test]}).write_parquet(streams / f"nowcast_{d}.parquet")
        log.info("%s (%s): λ = %.3f from %d points; %d bins", d, fold, lam, n_lam, int(test.sum()))
    tabs = {"calibration": pl.concat(cal), "reliability": pl.concat(rel), "book_gap": pl.concat(gap), "delta_check": pl.concat(dl),
            "catchup": pl.concat(cu), "gap_persistence": pl.concat(gp, how="diagonal_relaxed"),
            "kappa": pl.concat(kap), "kappa_ttg": pl.concat(kap_ttg), "lambda": pl.DataFrame(lam_rows)}
    for name, df in tabs.items():
        df.write_csv(out / f"{name}.csv")
    last = days[-1]
    plot_kappa(tabs["kappa"], last, out)
    plot_calibration(tabs["reliability"], last, out)
    f = lambda df: df.with_columns([pl.col(c).round(4) for c, t in df.schema.items() if t == pl.Float64])
    md = [f"# S5 steps 2–3 tables — {', '.join(days)} (receive clock; day k uses λ and κ fitted on the days before it)", "",
          "## λ per fold", _md(f(tabs["lambda"])), "## Brier scores vs the book, by time to go", _md(f(tabs["calibration"])),
          "## Reliability of version b (deciles)", _md(f(tabs["reliability"])), "## Gap to the book", _md(f(tabs["book_gap"])),
          "## Delta check: the book's next-second catch-up on the model's last-second move", _md(f(tabs["delta_check"])),
          "## Catch-up by horizon (contemporaneous, outside the last minute)", _md(f(tabs["catchup"])), "## What the gap is made of", _md(f(tabs["gap_persistence"])),
          "## κ(h)", _md(f(tabs["kappa"])), "## κ(1 s) by time to go", _md(f(tabs["kappa_ttg"]))]
    (out / "tables.md").write_text("\n".join(md))
    json.dump({"days": days, "versions": VERSIONS, "horizons": HORIZONS}, (out / "headline.json").open("w"))
    return out / "tables.md"


def fair_value_bins(sim_root: Path, day: str, tb: np.ndarray, win: np.ndarray, test: np.ndarray) -> np.ndarray:
    """Version d: the quoting fair value of stage 3/4 (walk-forward, per second, `reports/sim/<day>/fair_sec.parquet`)
    sampled at the bins of its second. NaN when the simulator has not run on that day."""
    p = np.full(len(tb), np.nan)
    f = sim_root / day / "fair_sec.parquet"
    if not f.exists():
        return p
    fs = (pl.read_parquet(f, columns=["family", "sec", "t_end_s", "p_fair"]).filter(pl.col("family") == "btc_15m")
          .select((pl.col("t_end_s") - WIN_S).alias("win"), "sec", "p_fair").unique(["win", "sec"]))
    key = pl.DataFrame({"win": win[test], "sec": tb[test] // NS, "i": np.arange(len(tb))[test]})
    j = key.join(fs, on=["win", "sec"], how="left")
    p[j["i"].to_numpy()] = j["p_fair"].to_numpy()
    return p
