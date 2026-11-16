"""S2 of the nowcast plan: the settlement price of the BTC 15-minute markets (D-049).

    polymm-feeds s2 --days 2026-11-13,2026-11-14,2026-11-15 [--out research/s2]

The market pays on Chainlink's 60-second TWAP data stream at the window end versus its value at the
window start (Gamma `eventMetadata.finalPrice` / `priceToBeat`). We record four oracle streams on
PolyBolt/RTDS (`poly_reference_price`: chainlink, twap60, pyth, rtds_chainlink), each value stamped
with the whole second it is for (`ts_price`). Four measurements:

  1. Anatomy of each oracle: how often it prints, how it moves, how far it trails the venue composite
     (perp/OKX/Bybit, the S1 leaders) and what it is made of. The lag kernel comes from regressing the
     oracle's 1 s change on the composite's 200 ms changes over the previous 3 s; the venue mix from a
     non-negative regression of the same change on each venue's change filtered by that kernel.
  2. The TWAP convention: which Chainlink seconds the published TWAP averages (a 60-value equal-weight
     mean ending d seconds before its label; d is found per second by exact match), and how well a
     rebuild from our 1 s Chainlink prints, and from the venue composite, reproduces `finalPrice` on
     every resolved window.
  3. The settlement-forecast error by seconds to expiry m. At t = T − m the TWAP is partly known; the
     random-walk forecast is  (known part + n_f · CL_t) / 60  with n_f future seconds inside the
     averaging window. Its variance law is
         Var = σ² τ_eff,   τ_eff = n_f (n_f + 1)(2 n_f + 1) / (6 · 3600)  (+ the seconds before the window)
     and the realised errors are compared with σ √τ_eff (variance ratio) and with the naive σ √m.
  4. Pyth → Chainlink: R² of Chainlink's next-second change on Pyth's (and the composite's) change now,
     fitted on one day and scored on another.

Clocks: every oracle on its own `ts_price` second, venues on their own stamps (D-046).
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import numpy as np
import polars as pl

from .grid import NS, STEP_NS
from .s0_report import _md, read_table

log = logging.getLogger(__name__)

ORACLES = ["chainlink", "twap60", "pyth", "rtds_chainlink"]
LEADERS = ["bn_perp", "okx", "bybit"]  # the S1 co-leaders: the composite is their mean log mid
VENUES = ["bn_perp", "bn_spot", "okx", "bybit", "cb", "hl"]
WIN_S = 900
TW_LEN = 60
D_MAIN = 3  # the TWAP labelled s averages Chainlink [s − d − 59, s − d]; d = 3 most often (measured, §2)
KERNEL_BACK_S = 3.0  # how far back the lag kernel looks
KERNEL_STEP = 2  # in 100 ms bins: 200 ms slices
M_GRID = [1, 2, 3, 4, 5, 7, 10, 15, 20, 30, 40, 50, 60, 63, 70, 90, 120, 180, 300, 600, 900]
LABEL = {"chainlink": "Chainlink (PolyBolt)", "twap60": "Chainlink TWAP60", "pyth": "Pyth", "rtds_chainlink": "Chainlink (RTDS)"}


# ---- data ---------------------------------------------------------------------------------------


def load_oracles(root: Path, days: list[str]) -> tuple[np.ndarray, dict[str, dict[str, np.ndarray]]]:
    """Per-second arrays on one axis of whole seconds: value, ts_venue, ts_recv per oracle (NaN where
    the oracle has no print for that second). Snapshot rows (replays on reconnect) are dropped."""
    fs = [p for d in days for p in (root / "feeds" / "tables" / "poly_reference_price" / f"dt={d}").rglob("*.parquet")]
    ref = (pl.scan_parquet(fs).filter(~pl.col("snapshot") & pl.col("value").is_not_null())
           .select("source", "ts_price", "ts_venue", "ts_recv", "value").collect())
    t0 = int(ref["ts_price"].min() // NS)
    t1 = int(ref["ts_price"].max() // NS)
    secs = np.arange(t0, t1 + 1)
    out = {}
    for s in ORACLES:
        d = (ref.filter(pl.col("source") == s).sort("ts_recv")
             .group_by("ts_price").agg(pl.col("value").last(), pl.col("ts_venue").last(), pl.col("ts_recv").first()).sort("ts_price"))
        i = (d["ts_price"] // NS).to_numpy() - t0
        a = {}
        for c in ("value", "ts_venue", "ts_recv"):
            v = np.full(len(secs), np.nan)
            v[i] = d[c].cast(pl.Float64).to_numpy()
            a[c] = v
        out[s] = a
    return secs, out


def composite_100ms(root: Path, days: list[str]) -> tuple[int, dict[str, np.ndarray]]:
    """Venue-time 100 ms log mids (bp) of every venue on one global axis, plus the leaders' composite.
    Reuses S1's builder (clean windows applied, quotes held at most 5 s)."""
    from .s1_discovery import day_series

    ws = read_table(root, "feeds_clean_windows", days)
    parts = [(b, S) for b, S in (day_series(root, ws, d) for d in days) if len(b)]
    t0 = int(min(b[0] for b, _ in parts))
    t1 = int(max(b[-1] for b, _ in parts))
    n = (t1 - t0) // STEP_NS + 1
    out = {v: np.full(n, np.nan) for v in VENUES}
    for b, S in parts:
        i = ((b - t0) // STEP_NS).astype(np.int64)
        for v in VENUES:
            out[v][i] = S[v]
    # Why the mean of the three leaders and require all three: S1 found them simultaneous, so their mean
    # is the best single "now" price; requiring all three keeps one venue's outage from shifting the level
    L = np.vstack([out[v] for v in LEADERS])
    out["comp"] = np.where(np.isfinite(L).all(0), L.mean(0), np.nan)
    return t0, out


def at_seconds(t0_ns: int, x: np.ndarray, secs: np.ndarray, offset_bins: int = 0) -> np.ndarray:
    """Value of a 100 ms series at whole seconds (+ offset bins), NaN outside its range."""
    i = (secs * NS - t0_ns) // STEP_NS + offset_bins
    ok = (i >= 0) & (i < len(x))
    out = np.full(len(secs), np.nan)
    out[ok] = x[i[ok]]
    return out


def resolved_windows(secs: np.ndarray, cache: Path) -> pl.DataFrame:
    """Every BTC 15m window that ended inside the recording, with Gamma's priceToBeat / finalPrice.
    Cached: a resolved window never changes, so each one is fetched once."""
    import httpx

    from ..fair.reference import _fetch_event, _num

    have = pl.read_parquet(cache) if cache.exists() else pl.DataFrame(schema={"start": pl.Int64, "end": pl.Int64, "ptb": pl.Float64, "final": pl.Float64})
    done = set(have.filter(pl.col("final").is_not_null())["start"].to_list())
    starts = [s for s in range(int((secs[0] // WIN_S + 1) * WIN_S), int(secs[-1]) - WIN_S + 1, WIN_S) if s not in done]
    rows = []
    with httpx.Client(timeout=20, headers={"User-Agent": "polymm-research"}) as c:
        for st in starts:
            ev = _fetch_event(c, f"btc-updown-15m-{st}")
            if ev:
                meta = ev.get("eventMetadata") or {}
                rows.append({"start": st, "end": st + WIN_S, "ptb": _num(meta.get("priceToBeat")), "final": _num(meta.get("finalPrice"))})
            time.sleep(0.05)  # polite: ~20 requests/s at most
    new = pl.DataFrame(rows, schema=have.schema) if rows else have.clear()
    allw = pl.concat([have.filter(~pl.col("start").is_in(new["start"].to_list())), new]).sort("start")
    cache.parent.mkdir(parents=True, exist_ok=True)
    allw.write_parquet(cache)
    return allw.filter((pl.col("end") <= int(secs[-1])) & (pl.col("start") >= int(secs[0])))


# ---- 1. anatomy -----------------------------------------------------------------------------------


def print_stats(secs: np.ndarray, O: dict) -> pl.DataFrame:
    """Per oracle: share of seconds printed, gaps, share of prints that change the value, receive delay
    after the second it is for, and the TWAP's gap to spot Chainlink."""
    rows = []
    for s in ORACLES:
        v = O[s]["value"]
        has = np.isfinite(v)
        miss = ~has
        # runs of missing seconds
        edges = np.diff(np.r_[0, miss.astype(int), 0])
        runs = np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)
        vv = v[has]
        chg = np.r_[False, vv[1:] != vv[:-1]]
        delay = (O[s]["ts_recv"][has] - secs[has] * NS) / 1e6
        rows.append({"oracle": s, "seconds": len(secs), "printed_pct": round(100 * has.mean(), 3), "gaps": len(runs),
                     "longest_gap_s": int(runs.max()) if len(runs) else 0, "value_changes_pct": round(100 * chg.mean(), 1),
                     "recv_after_second_p50_ms": round(float(np.percentile(delay, 50))), "recv_after_second_p99_ms": round(float(np.percentile(delay, 99)))})
    tw, cl = O["twap60"]["value"], O["chainlink"]["value"]
    gap = 1e4 * np.log(tw / cl)
    rows.append({"oracle": "twap60 − chainlink (bp)", "seconds": int(np.isfinite(gap).sum()), "printed_pct": None, "gaps": None, "longest_gap_s": None,
                 "value_changes_pct": None, "recv_after_second_p50_ms": round(float(np.nanpercentile(gap, 50)), 2), "recv_after_second_p99_ms": round(float(np.nanpercentile(np.abs(gap), 99)), 1)})
    rt = 1e4 * np.log(O["rtds_chainlink"]["value"] / cl)
    rows.append({"oracle": "rtds − chainlink same second (bp)", "seconds": int(np.isfinite(rt).sum()), "printed_pct": None, "gaps": None, "longest_gap_s": None,
                 "value_changes_pct": round(100 * float(np.nanmean(np.abs(rt) > 1e-6)), 3), "recv_after_second_p50_ms": round(float(np.nanpercentile((O["rtds_chainlink"]["ts_recv"] - O["chainlink"]["ts_recv"]) / 1e6, 50))), "recv_after_second_p99_ms": None})
    return pl.DataFrame(rows, infer_schema_length=None)


def lag_kernel(secs: np.ndarray, y_lvl: np.ndarray, t0_ns: int, comp: np.ndarray) -> dict:
    """OLS of the oracle's change over second (s−1, s] on the composite's 200 ms changes from s − 3 s to
    s + 0.4 s. Coefficient j = how much of a composite move in that slice shows up in this second's
    oracle change. Pass-through = sum × 0.2 (the slice length); level lag = weighted centre − 0.5 s
    (see the comment on units below)."""
    back = int(KERNEL_BACK_S * 10)
    edges = np.arange(-back, 5, KERNEL_STEP)  # bins relative to s: −30, −28, …, +4
    X = np.column_stack([at_seconds(t0_ns, comp, secs, b + KERNEL_STEP) - at_seconds(t0_ns, comp, secs, b) for b in edges[:-1]])
    y = np.r_[np.nan, np.diff(y_lvl)]
    ok = np.isfinite(X).all(1) & np.isfinite(y) & (np.abs(y) < 50)  # Why the 50 bp cap: a feed glitch would dominate OLS
    Xo, yo = X[ok], y[ok]
    b, *_ = np.linalg.lstsq(np.column_stack([np.ones(len(yo)), Xo]), yo, rcond=None)
    pred = np.column_stack([np.ones(len(yo)), Xo]) @ b
    r2 = 1 - ((yo - pred) ** 2).sum() / ((yo - yo.mean()) ** 2).sum()
    mid_s = (edges[:-1] + KERNEL_STEP / 2) / 10  # slice centre, s relative to the oracle's second
    w = np.clip(b[1:], 0, None)
    centre = -float((w * mid_s).sum() / w.sum()) if w.sum() > 0 else np.nan
    # Units: if the oracle were the composite delayed by ℓ, its change over (s−1, s] would be the five
    # 200 ms slices of (s−1−ℓ, s−ℓ], each with coefficient 1: the kernel is a 1 s wide plateau of height
    # 1, its sum is 5 (= 1 s / 200 ms) and its centre sits at ℓ + 0.5 s. Hence pass-through = sum / 5
    # and the level lag ℓ = centre − 0.5 s.
    per_s = 10 / KERNEL_STEP
    return {"coef": b[1:], "slice_mid_s": mid_s, "sum": float(b[1:].sum()) / per_s, "centre_s": centre, "lag_s": centre - 0.5, "r2": float(r2), "n": int(ok.sum()), "edges": edges}


def nnls(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Non-negative least squares by projected coordinate descent (6 regressors, no scipy needed)."""
    G, h = X.T @ X, X.T @ y
    w = np.zeros(X.shape[1])
    for _ in range(500):
        for j in range(len(w)):
            w[j] = max(0.0, w[j] + (h[j] - G[j] @ w) / G[j, j])
    return w


def composition(secs: np.ndarray, y_lvl: np.ndarray, t0_ns: int, V: dict, ker: dict) -> dict:
    """Venue mix of an oracle: each venue's 200 ms changes filtered by the oracle's own lag kernel
    (non-negative part, normalised), then NNLS of the oracle's 1 s change on those six series.
    Why filter by the kernel: the venues move together, so only their timing-aligned changes separate."""
    w = np.clip(ker["coef"], 0, None)
    w = w / w.sum()
    edges = ker["edges"]
    cols, names = [], []
    for v in VENUES:
        d = np.column_stack([at_seconds(t0_ns, V[v], secs, b + KERNEL_STEP) - at_seconds(t0_ns, V[v], secs, b) for b in edges[:-1]])
        cols.append(d @ w)
        names.append(v)
    X = np.column_stack(cols)
    y = np.r_[np.nan, np.diff(y_lvl)]
    ok = np.isfinite(X).all(1) & np.isfinite(y) & (np.abs(y) < 50)
    wt = nnls(X[ok], y[ok])
    r2 = 1 - ((y[ok] - X[ok] @ wt) ** 2).sum() / ((y[ok] - y[ok].mean()) ** 2).sum()
    # per-day shares: the venues are ~0.9 correlated, so a weight is only worth reporting if it repeats
    day = (secs // 86400).astype(int)
    per_day = {}
    for dd in sorted(set(day.tolist())):
        sel = ok & (day == dd)
        if sel.sum() > 40_000:
            wd = nnls(X[sel], y[sel])
            per_day[dd] = wd / wd.sum() if wd.sum() > 0 else wd
    single = {}
    for j, v in enumerate(names):
        x = X[ok, j]
        bb = (x @ y[ok]) / (x @ x)
        single[v] = 1 - ((y[ok] - bb * x) ** 2).sum() / ((y[ok] - y[ok].mean()) ** 2).sum()
    share = wt / wt.sum() if wt.sum() > 0 else wt
    lo = {v: float(min(pdw[j] for pdw in per_day.values())) for j, v in enumerate(names)} if per_day else {}
    hi = {v: float(max(pdw[j] for pdw in per_day.values())) for j, v in enumerate(names)} if per_day else {}
    return {"weights": dict(zip(names, share)), "share_lo": lo, "share_hi": hi, "r2": float(r2), "r2_single": single, "n": int(ok.sum())}


# ---- 2. TWAP convention ---------------------------------------------------------------------------


def window_means(cl: np.ndarray, d: int, L: int = TW_LEN) -> np.ndarray:
    """mean(cl[s − d − L + 1 .. s − d]) for every s, NaN unless all L values exist."""
    z = np.nan_to_num(cl)
    cs = np.r_[0, np.cumsum(z)]
    cn = np.r_[0, np.cumsum(np.isfinite(cl))]
    s = np.arange(len(cl))
    lo, hi = s - d - L + 1, s - d
    ok = lo >= 0
    m = np.full(len(cl), np.nan)
    n = cn[hi[ok] + 1] - cn[lo[ok]]
    m[ok] = np.where(n == L, (cs[hi[ok] + 1] - cs[lo[ok]]) / L, np.nan)
    return m


def twap_convention(O: dict) -> tuple[pl.DataFrame, np.ndarray]:
    """For every second with a TWAP print: which lag d ∈ 0..6 makes the 60-value Chainlink mean match it
    exactly (|error| < 0.005 bp). Returns the table and the per-second d (−1 = no exact match)."""
    cl, tw = O["chainlink"]["value"], O["twap60"]["value"]
    has = np.isfinite(tw)
    errs = {d: np.abs(1e4 * np.log(tw / window_means(cl, d))) for d in range(7)}
    # Why the smallest error and not the first match: in a quiet second two neighbouring windows can both
    # land within 0.005 bp, and taking the first would bias the split toward small d
    E = np.vstack([np.where(np.isfinite(errs[d]), errs[d], np.inf) for d in range(7)])
    best = E.argmin(0)
    D = np.where(has & (E.min(0) < 0.005), best, -1)
    rows = [{"d_s": d, "exact_pct": round(100 * float(np.mean(D[has] == d)), 2), "median_abs_err_bp": round(float(np.nanmedian(errs[d][has])), 4),
             "p99_abs_err_bp": round(float(np.nanpercentile(errs[d][has], 99)), 3)} for d in range(7)]
    rows.append({"d_s": -1, "exact_pct": round(100 * float(np.mean(D[has] < 0)), 2), "median_abs_err_bp": None, "p99_abs_err_bp": None})
    return pl.DataFrame(rows), D


def rebuild_errors(secs: np.ndarray, O: dict, W: pl.DataFrame, comp_cl: np.ndarray) -> tuple[pl.DataFrame, pl.DataFrame]:
    """finalPrice and priceToBeat of every resolved window against: the TWAP stream at the boundary, the
    Chainlink rebuild with d = 3, d = 2 and their 60/40 mix, and the composite rebuild (venue composite
    moved to Chainlink's level and lag, same window). Errors in bp; one row per window and a summary."""
    cl, tw = O["chainlink"]["value"], O["twap60"]["value"]
    t0 = int(secs[0])
    m3, m2 = window_means(cl, 3), window_means(cl, 2)
    mix = 0.6 * m3 + 0.4 * m2
    mc = window_means(comp_cl, 3)
    rows = []
    for r in W.iter_rows(named=True):
        for kind, T, ref in (("final", r["end"], r["final"]), ("start", r["start"], r["ptb"])):
            i = T - t0
            if ref is None or not (0 <= i < len(secs)):
                continue
            e = lambda x: 1e4 * float(np.log(x / ref)) if np.isfinite(x) else np.nan  # noqa: E731
            rows.append({"start": r["start"], "kind": kind, "boundary": T, "official": ref, "twap_stream": e(tw[i]), "cl_d3": e(m3[i]), "cl_d2": e(m2[i]),
                         "cl_mix": e(mix[i]), "composite": e(mc[i]), "cl_point": e(cl[i])})
    E = pl.DataFrame(rows)
    # chain check: finalPrice of window k = priceToBeat of window k + 1
    ch = W.sort("start").with_columns(pl.col("ptb").shift(-1).alias("next_ptb"), pl.col("start").shift(-1).alias("next_start"))
    ch = ch.filter(pl.col("next_start") == pl.col("end"))
    chain_bad = int((ch["final"] - ch["next_ptb"]).abs().gt(1e-9).sum())
    summ = []
    for c in ("twap_stream", "cl_d3", "cl_d2", "cl_mix", "composite", "cl_point"):
        x = E.filter(pl.col(c).is_not_null() & pl.col(c).is_not_nan())[c].to_numpy()
        if not len(x):
            continue
        a = np.abs(x)
        summ.append({"rebuild": c, "n": len(x), "median_abs_bp": round(float(np.median(a)), 4), "p95_abs_bp": round(float(np.percentile(a, 95)), 3),
                     "max_abs_bp": round(float(a.max()), 3), "within_0.5bp_pct": round(100 * float((a < 0.5).mean()), 1), "within_2bp_pct": round(100 * float((a < 2).mean()), 1),
                     "mean_bp": round(float(x.mean()), 3)})
    S = pl.DataFrame(summ).with_columns(pl.lit(chain_bad).alias("chain_breaks"), pl.lit(ch.height).alias("chain_pairs"))
    return E, S


# ---- 3. settlement forecast vs τ_eff --------------------------------------------------------------


def tau_eff(m: np.ndarray, d: int = D_MAIN, L: int = TW_LEN) -> np.ndarray:
    """Effective seconds of random-walk variance left at m seconds before the label T, for a TWAP of the
    L values [T − d − L + 1, T − d]: n_f = number of those still in the future after t = T − m.
        n_f = clip(m − d, 0, L);  τ = n_f (n_f + 1)(2 n_f + 1) / (6 L²)  +  max(m − d − L, 0)
    The second term is the plain random walk before the window opens."""
    nf = np.clip(m - d, 0, L)
    return nf * (nf + 1) * (2 * nf + 1) / (6 * L * L) + np.maximum(m - d - L, 0)


def trailing_sigma2(secs: np.ndarray, x: np.ndarray, window_s: int = 3600, step_s: int = 60) -> np.ndarray:
    """Per-second variance (bp²/s) from 1-minute changes over the trailing hour, known at each second.
    Why 1-minute changes: Chainlink is smoothed at 1 s, so 1 s changes understate the variance that
    accumulates over a minute (signature effect); why trailing: the forecast may only use the past."""
    r = np.full(len(x), np.nan)
    r[step_s:] = x[step_s:] - x[:-step_s]
    r2 = np.where(np.isfinite(r), r * r, 0.0)
    ok = np.isfinite(r).astype(float)
    cs, cn = np.r_[0, np.cumsum(r2)], np.r_[0, np.cumsum(ok)]
    i = np.arange(len(x))
    lo = np.maximum(i - window_s + 1, 0)
    n = cn[i + 1] - cn[lo]
    v = np.where(n > window_s / 2, (cs[i + 1] - cs[lo]) / np.maximum(n, 1) / step_s, np.nan)
    return v


def forecast_errors(secs: np.ndarray, O: dict, W: pl.DataFrame, comp_cl: np.ndarray, d: int = D_MAIN) -> pl.DataFrame:
    """For every resolved window and m in M_GRID: the random-walk forecast of the settlement made at
    t = T − m from Chainlink (known seconds ≤ t, the rest = CL_t), and the same with the composite's
    Chainlink-level price at t as the 'now' value. Error vs finalPrice in bp, σ² known at t."""
    cl = O["chainlink"]["value"]
    lcl = 1e4 * np.log(cl)
    s2 = trailing_sigma2(secs, lcl)
    t0 = int(secs[0])
    z = np.nan_to_num(cl)
    cs, cn = np.r_[0, np.cumsum(z)], np.r_[0, np.cumsum(np.isfinite(cl))]
    rows = []
    for r in W.filter(pl.col("final").is_not_null()).iter_rows(named=True):
        T = r["end"] - t0
        lo, hi = T - d - TW_LEN + 1, T - d  # the averaged seconds
        if lo < 0 or hi >= len(cl) or cn[hi + 1] - cn[lo] < TW_LEN:
            continue
        for m in M_GRID:
            t = T - m
            if t < 0 or not np.isfinite(cl[t]):
                continue
            k_hi = min(t, hi)  # last averaged second already known
            n_known = max(k_hi - lo + 1, 0)
            known = (cs[k_hi + 1] - cs[lo]) if n_known > 0 else 0.0
            nf = TW_LEN - n_known
            f_cl = (known + nf * cl[t]) / TW_LEN
            row = {"start": r["start"], "m": m, "n_future": nf, "tau_eff": float(tau_eff(np.array([m]), d)[0]), "sigma2": s2[t],
                   "err_cl": 1e4 * np.log(r["final"] / f_cl)}
            if np.isfinite(comp_cl[t]):
                f_c = (known + nf * comp_cl[t]) / TW_LEN
                row["err_comp"] = 1e4 * np.log(r["final"] / f_c)
            else:
                row["err_comp"] = np.nan
            rows.append(row)
    return pl.DataFrame(rows)


def forecast_table(F: pl.DataFrame) -> pl.DataFrame:
    """By m: RMS error, the τ_eff and naive predictions, and the variance ratios with standard errors."""
    out = []
    for m, g in F.group_by("m"):
        g = g.filter(pl.col("sigma2").is_not_nan() & pl.col("sigma2").is_not_null())
        e, ec, s2, te = g["err_cl"].to_numpy(), g["err_comp"].to_numpy(), g["sigma2"].to_numpy(), g["tau_eff"].to_numpy()
        mm = float(m[0])
        n = len(e)
        if n < 20:
            continue
        pred = np.sqrt(np.mean(s2 * te))
        vr = e ** 2 / (s2 * te) if te[0] > 0 else np.full(n, np.nan)
        vr_naive = e ** 2 / (s2 * mm)
        okc = np.isfinite(ec)
        out.append({"m_s": int(mm), "n": n, "n_future_s": int(g["n_future"][0]), "tau_eff_s": round(float(te[0]), 2),
                    "rms_err_bp": round(float(np.sqrt(np.mean(e ** 2))), 3), "pred_tau_eff_bp": round(float(pred), 3), "pred_naive_bp": round(float(np.sqrt(np.mean(s2 * mm))), 3),
                    "vr_tau_eff": round(float(np.mean(vr)), 3) if te[0] > 0 else None, "vr_tau_eff_se": round(float(np.std(vr) / np.sqrt(n)), 3) if te[0] > 0 else None,
                    "vr_naive": round(float(np.mean(vr_naive)), 3), "rms_err_comp_bp": round(float(np.sqrt(np.mean(ec[okc] ** 2))), 3) if okc.sum() >= 20 else None,
                    "median_abs_err_bp": round(float(np.median(np.abs(e))), 3),
                    # ¢ of an at-the-money Up token per bp of price error: 100 φ(0) / SD. Why the realised SD and not
                    # σ√τ_eff: in the last seconds the law's SD goes to 0 while the convention ambiguity (d = 2 or 3)
                    # leaves ~0.1 bp; above 100 ¢/bp the linear sensitivity is meaningless (the outcome is decided
                    # within a fraction of a bp), so those are left blank. The naive column is what a quoter using
                    # the point-price law σ√m believes.
                    "cents_per_bp_atm_realised": (round(100 * 0.3989 / float(np.sqrt(np.mean(e ** 2))), 1) if 100 * 0.3989 / float(np.sqrt(np.mean(e ** 2))) <= 100 else None),
                    "cents_per_bp_atm_naive": round(100 * 0.3989 / float(np.sqrt(np.mean(s2 * mm))), 1)})
    return pl.DataFrame(out).sort("m_s")


# ---- 4. Pyth → Chainlink --------------------------------------------------------------------------


def predict_next(secs: np.ndarray, O: dict, comp_cl_log: np.ndarray) -> pl.DataFrame:
    """R² of Chainlink's change over the next second (s, s+1] on what is known at s: Pyth's last change,
    the composite's last change, Chainlink's own last change, and the gap of each to Chainlink's level.
    Fitted on one day, scored on another (both directions), so the R² is out of sample."""
    lcl = 1e4 * np.log(O["chainlink"]["value"])
    lpy = 1e4 * np.log(O["pyth"]["value"])
    y = np.r_[lcl[1:] - lcl[:-1], np.nan]
    d1 = lambda x: np.r_[np.nan, x[1:] - x[:-1]]  # noqa: E731
    feats = {"pyth_change": d1(lpy), "pyth_gap": lpy - lcl, "comp_change": d1(comp_cl_log), "comp_gap": comp_cl_log - lcl, "cl_change": d1(lcl)}
    # Why the gaps: a smoothed oracle closes its distance to a faster source; the level gap carries more
    # than the last change. Gaps are measured after removing their slow level (60 s rolling median would
    # be better; a trailing 300 s mean is enough to take out the USD/USDT and Pyth/Chainlink basis).
    for k in ("pyth_gap", "comp_gap"):
        x = feats[k]
        cs = np.r_[0, np.nancumsum(np.nan_to_num(x))]
        cn = np.r_[0, np.cumsum(np.isfinite(x))]
        i = np.arange(len(x))
        lo = np.maximum(i - 300, 0)
        mu = (cs[i] - cs[lo]) / np.maximum(cn[i] - cn[lo], 1)  # trailing, excluding s itself
        feats[k] = x - mu
    day = (secs // 86400).astype(int)
    days = sorted(set(day.tolist()))
    sets = {"pyth change": ["pyth_change"], "pyth change + gap": ["pyth_change", "pyth_gap"], "composite change + gap": ["comp_change", "comp_gap"],
            "chainlink own change": ["cl_change"], "pyth + composite + own": ["pyth_change", "pyth_gap", "comp_change", "comp_gap", "cl_change"]}
    rows = []
    full_days = [dd for dd in days if (day == dd).sum() > 80_000]
    for name, ks in sets.items():
        X = np.column_stack([feats[k] for k in ks])
        ok = np.isfinite(X).all(1) & np.isfinite(y) & (np.abs(y) < 50)
        r2s = []
        for tr in full_days:
            for te in full_days:
                if tr == te:
                    continue
                a, b = ok & (day == tr), ok & (day == te)
                A = np.column_stack([np.ones(a.sum()), X[a]])
                beta, *_ = np.linalg.lstsq(A, y[a], rcond=None)
                p = np.column_stack([np.ones(b.sum()), X[b]]) @ beta
                r2s.append(1 - ((y[b] - p) ** 2).sum() / ((y[b] - y[b].mean()) ** 2).sum())
        A = np.column_stack([np.ones(ok.sum()), X[ok]])
        beta, *_ = np.linalg.lstsq(A, y[ok], rcond=None)
        rows.append({"predictors": name, "r2_out_of_sample": round(float(np.mean(r2s)), 3) if r2s else None, "r2_min": round(float(np.min(r2s)), 3) if r2s else None,
                     "coefs_pooled": ", ".join(f"{k} {c:+.3f}" for k, c in zip(ks, beta[1:])), "n": int(ok.sum())})
    return pl.DataFrame(rows)


# ---- plots ----------------------------------------------------------------------------------------


def plot_anatomy(kers: dict, comp_tab: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(14, 4.8))
    col = {"chainlink": "#000000", "pyth": "#8c564b", "rtds_chainlink": "#bcbd22", "twap60": "#7f7f7f"}
    for s, k in kers.items():
        if s == "twap60":
            continue
        ax[0].step(k["slice_mid_s"], k["coef"], where="mid", color=col[s], lw=1.6, label=f"{LABEL[s]}: level lag {k['lag_s']:.2f} s, pass-through {k['sum']:.2f}, R² {k['r2']:.2f}")
    ax[0].axhline(0, color="grey", lw=0.5)
    ax[0].axvline(0, color="grey", lw=0.5)
    ax[0].set_xlabel("time of the composite's 200 ms move, s relative to the oracle's second (0 = its stamp)")
    ax[0].set_ylabel("coefficient (1 = the whole slice's move)")
    ax[0].set_title("Lag kernel: when a composite move reaches each oracle", fontsize=10)
    ax[0].legend(fontsize=8)
    pivot = comp_tab.filter(pl.col("oracle") != "twap60")
    srcs = pivot["oracle"].unique(maintain_order=True).to_list()
    w = 0.8 / max(len(srcs), 1)
    for i, s in enumerate(srcs):
        g = pivot.filter(pl.col("oracle") == s)
        ax[1].bar(np.arange(len(VENUES)) + (i - (len(srcs) - 1) / 2) * w, [g.filter(pl.col("venue") == v)["weight"].sum() for v in VENUES], width=w * 0.9, color=col[s], label=LABEL[s])
    ax[1].set_xticks(range(len(VENUES)))
    ax[1].set_xticklabels(["Binance perp", "Binance spot", "OKX perp", "Bybit perp", "Coinbase", "Hyperliquid"], fontsize=8)
    ax[1].set_ylabel("share of the oracle's moves (sums to 1)")
    ax[1].set_title("Venue mix: whose timing-aligned moves explain the oracle's change", fontsize=10)
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "oracle_anatomy.png", dpi=130)
    plt.close(fig)


def plot_twap(E: pl.DataFrame, D: np.ndarray, conv: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(14, 4.6))
    c = conv.filter(pl.col("d_s") >= 0)
    ax[0].bar(c["d_s"], c["exact_pct"], color="#5ab0f0")
    ax[0].bar([7], conv.filter(pl.col("d_s") < 0)["exact_pct"], color="#bbbbbb")
    ax[0].set_xticks(list(range(8)))
    ax[0].set_xticklabels([str(i) for i in range(7)] + ["no exact\nmatch"])
    ax[0].set_xlabel("d: the TWAP labelled s = mean of Chainlink [s − d − 59, s − d]")
    ax[0].set_ylabel("% of TWAP prints matched exactly (< 0.005 bp)")
    ax[0].set_title("Which 60 Chainlink seconds the published TWAP averages", fontsize=10)
    f = E.filter(pl.col("kind") == "final")
    bins = np.linspace(-1.5, 1.5, 61)
    for k, colr, lab in (("cl_mix", "#2ca02c", "rebuild from our 1 s Chainlink (d = 3/2 mix)"), ("cl_d3", "#1f77b4", "rebuild, d = 3"), ("cl_point", "#d62728", "Chainlink spot at T (no averaging)")):
        x = f[k].drop_nulls().drop_nans().to_numpy()
        ax[1].hist(np.clip(x, -1.5, 1.5), bins=bins, histtype="step", lw=1.6, color=colr, label=f"{lab}: median |err| {np.median(np.abs(x)):.3f} bp")
    ax[1].set_xlabel("rebuilt − finalPrice, bp (clipped at ±1.5)")
    ax[1].set_ylabel("windows")
    ax[1].set_title(f"Rebuilding finalPrice on {f.height} resolved windows (the TWAP stream itself: exact)", fontsize=10)
    ax[1].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(out / "twap_rebuild.png", dpi=130)
    plt.close(fig)


def plot_tau(ft: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 2, figsize=(14, 4.8))
    x = ft["m_s"].to_numpy()
    ax[0].loglog(x, ft["rms_err_bp"], "o-", color="#000000", label="realised RMS error, forecast from Chainlink")
    if ft["rms_err_comp_bp"].drop_nulls().len():
        ax[0].loglog(x, ft["rms_err_comp_bp"], "s--", color="#d62728", ms=4, label="realised, 'now' from the venue composite")
    ax[0].loglog(x, ft["pred_tau_eff_bp"], "-", color="#1f77b4", lw=2, label="σ √τ_eff(m)  (TWAP law)")
    ax[0].loglog(x, ft["pred_naive_bp"], ":", color="#7f7f7f", lw=2, label="σ √m  (point-price law)")
    ax[0].axvline(D_MAIN + TW_LEN, color="grey", lw=0.5)
    ax[0].axvline(D_MAIN, color="grey", lw=0.5)
    ax[0].set_xlabel("seconds to the window end, m (log)")
    ax[0].set_ylabel("settlement forecast error, bp (log)")
    ax[0].set_title("How uncertain the settlement still is, m seconds before the end", fontsize=10)
    ax[0].legend(fontsize=7)
    g = ft.filter(pl.col("vr_tau_eff").is_not_null())
    ax[1].errorbar(g["m_s"], g["vr_tau_eff"], yerr=2 * g["vr_tau_eff_se"], fmt="o-", color="#1f77b4", capsize=2, label="variance ratio vs τ_eff (1 = law holds)")
    ax[1].plot(ft["m_s"], ft["vr_naive"], "s:", color="#7f7f7f", ms=4, label="variance ratio vs naive m")
    ax[1].axhline(1, color="k", lw=0.8)
    # Why clip at 4: at m = 4–5 s the law's variance is ~0 and the 0.1 bp convention floor makes the ratio
    # 6–30; those two points are shown at the top edge instead of squashing every other one onto the axis
    ax[1].set_ylim(0, 4)
    for xm, v in zip(g["m_s"], g["vr_tau_eff"]):
        if v > 4:
            ax[1].annotate(f"{v:.0f}", (xm, 3.85), fontsize=7, ha="center")
    ax[1].set_xscale("log")
    ax[1].set_xlabel("seconds to the window end, m (log)")
    ax[1].set_ylabel("mean of err² / predicted variance")
    ax[1].set_title("Variance ratio (± 2 SE): does the TWAP law hold?", fontsize=10)
    ax[1].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(out / "tau_eff.png", dpi=130)
    plt.close(fig)


# ---- run ------------------------------------------------------------------------------------------


def run(root: Path, days: list[str], out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    md = [f"# S2 tables — {', '.join(days)} (oracles on their own second, venues on venue time, D-046)", ""]
    secs, O = load_oracles(root, days)
    t0_ns, V = composite_100ms(root, days)
    # 1. anatomy
    ps = print_stats(secs, O)
    md += ["## Oracle prints", _md(ps)]
    kers, comp_rows, ker_rows = {}, [], []
    # Why not twap60: its 1 s change is (new second − dropped second) / 60, not a reaction to the market
    for s in ("chainlink", "pyth", "rtds_chainlink"):
        y = 1e4 * np.log(O[s]["value"])
        k = lag_kernel(secs, y, t0_ns, V["comp"])
        kers[s] = k
        ker_rows.append({"oracle": s, "level_lag_s": round(k["lag_s"], 3), "kernel_centre_s": round(k["centre_s"], 3), "pass_through": round(k["sum"], 3), "r2": round(k["r2"], 3), "n": k["n"],
                         **{f"c{float(m):+.1f}s": round(float(c), 3) for m, c in zip(k["slice_mid_s"], k["coef"])}})
        c = composition(secs, y, t0_ns, V, k)
        for v in VENUES:
            comp_rows.append({"oracle": s, "venue": v, "weight": round(float(c["weights"][v]), 3), "share_day_min": round(c["share_lo"].get(v, np.nan), 3),
                              "share_day_max": round(c["share_hi"].get(v, np.nan), 3), "r2_alone": round(float(c["r2_single"][v]), 3), "r2_joint": round(c["r2"], 3)})
    kt = pl.DataFrame(ker_rows)
    ct = pl.DataFrame(comp_rows)
    md += ["## Lag kernel vs the leaders' composite (OLS of the oracle's 1 s change on 200 ms composite changes)", _md(kt.select("oracle", "level_lag_s", "kernel_centre_s", "pass_through", "r2", "n")),
           "level_lag = the oracle's value at second s ≈ the composite at s − level_lag; pass-through 1 = the whole composite move arrives.",
           "## Venue mix: share of each venue in the oracle's moves (NNLS on kernel-filtered venue changes, shares sum to 1)", _md(ct.pivot(on="venue", index="oracle", values="weight").join(ct.group_by("oracle").agg(pl.col("r2_joint").first()), on="oracle")),
           "### Same shares fitted per day: min … max over days", _md(ct.with_columns((pl.col("share_day_min").cast(pl.String) + " … " + pl.col("share_day_max").cast(pl.String)).alias("range")).pivot(on="venue", index="oracle", values="range")),
           "## R² of each venue alone (kernel-filtered)", _md(ct.pivot(on="venue", index="oracle", values="r2_alone"))]
    # Chainlink's level vs the composite (USD vs USDT etc.): the basis S3 is about
    lcl = 1e4 * np.log(O["chainlink"]["value"])
    lag_bins = int(round(kers["chainlink"]["lag_s"] * 10))
    comp_at = at_seconds(t0_ns, V["comp"], secs, -lag_bins)  # composite ℓ earlier = what Chainlink shows now
    basis = comp_at - lcl
    day = (secs // 86400)
    bt = pl.DataFrame({"day": pl.Series(day).cast(pl.Int64), "basis": basis}).filter(pl.col("basis").is_not_nan()).group_by("day").agg(pl.len().alias("seconds"),
        pl.col("basis").median().round(2).alias("median_bp"), pl.col("basis").quantile(0.05).round(2).alias("p05_bp"), pl.col("basis").quantile(0.95).round(2).alias("p95_bp")).sort("day")
    bt = bt.filter(pl.col("seconds") > 3600).with_columns(pl.from_epoch(pl.col("day") * 86400).dt.strftime("%Y-%m-%d").alias("day"))
    md += ["## Composite (USDT perps) minus Chainlink (USD), lag-aligned, bp", _md(bt)]
    plot_anatomy(kers, ct, out)
    # 2. TWAP convention
    conv, D = twap_convention(O)
    md += ["## TWAP convention: share of TWAP prints equal to the mean of Chainlink [s − d − 59, s − d]", _md(conv)]
    hasd = D >= 0
    md += [f"P(same d as the previous second) = {np.mean(D[1:][hasd[1:] & hasd[:-1]] == D[:-1][hasd[1:] & hasd[:-1]]):.2f}"]
    W = resolved_windows(secs, out / "windows.parquet")
    # composite moved to Chainlink's level and timing, for the composite rebuild: level from the trailing
    # 15-minute median of the basis (known before), timing by the measured lag
    bs = pl.Series(basis).rolling_median(window_size=900, min_samples=300).shift(1).to_numpy()
    comp_cl_log = comp_at - bs
    comp_cl = np.exp(comp_cl_log / 1e4)
    E, S = rebuild_errors(secs, O, W, comp_cl)
    md += [f"## Rebuilding the official boundary prices ({W['final'].is_not_null().sum()} resolved windows with finalPrice, {W['ptb'].is_not_null().sum()} with priceToBeat)", _md(S),
           "twap_stream = our recorded TWAP60 value at the boundary second; cl_* = mean of our 1 s Chainlink prints; composite = the leaders' mean moved to Chainlink's level (trailing 15-min median basis) and lag; cl_point = Chainlink spot at the boundary (no averaging)."]
    outc = W.filter(pl.col("final").is_not_null() & pl.col("ptb").is_not_null())
    md += [f"Outcome rule check: Up iff finalPrice ≥ priceToBeat holds by construction on Gamma; {outc.height} windows with both values."]
    plot_twap(E, D, conv, out)
    # 3. settlement forecast
    # Why the composite's "now" is shifted by the lag: at t the composite already shows what Chainlink
    # will print ℓ later, so comp(t) is the forecast of CL(t + ℓ), a better 'now' for a random walk
    comp_now = np.exp((at_seconds(t0_ns, V["comp"], secs, 0) - bs) / 1e4)
    F = forecast_errors(secs, O, W, comp_now)
    FT = forecast_table(F)
    md += ["## Settlement forecast error by seconds to the end (random walk from Chainlink; σ from trailing-hour 1-min changes)", _md(FT),
           f"τ_eff uses d = {D_MAIN}: the TWAP at T averages Chainlink [T − {D_MAIN + TW_LEN - 1}, T − {D_MAIN}], so at m ≤ {D_MAIN} nothing is left to forecast."]
    plot_tau(FT, out)
    # 4. Pyth → Chainlink
    P = predict_next(secs, O, at_seconds(t0_ns, V["comp"], secs, 0) - bs)
    md += ["## Predicting Chainlink's next-second change (out of sample: fit one day, score another)", _md(P)]
    (out / "tables.md").write_text("\n".join(md))
    for name, df in (("oracle_prints", ps), ("lag_kernel", kt), ("venue_mix", ct), ("basis_by_day", bt), ("twap_convention", conv), ("rebuild_windows", E),
                     ("rebuild_summary", S), ("forecast_by_m", FT), ("predict_chainlink", P)):
        df.write_csv(out / f"{name}.csv")
    json.dump({"lag_chainlink_s": kers["chainlink"]["lag_s"], "lag_pyth_s": kers["pyth"]["lag_s"], "windows": W.height}, (out / "headline.json").open("w"))
    return out / "tables.md"
