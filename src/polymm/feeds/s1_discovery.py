"""S1 of the nowcast plan: price discovery across venues, on venue time (D-046, D-048).

    polymm-feeds s1 --days 2026-11-13,2026-11-14,2026-11-15 [--hy-hours 2026-11-14T02,...] [--out research/s1] [--lags 10]

Three measurements, all answering "where does the BTC price form, and how long until each venue and
the Polymarket book reflect it":

  1. Hayashi–Yoshida lead–lag on raw ticks (Hoffmann–Rosenbaum–Yoshida 2013). For two series observed
     at their own irregular times, the HY cross-covariance at shift θ sums ΔX·ΔY over every pair of
     observation intervals that overlap once Y's intervals are moved back by θ:
         U(θ) = Σ_i Σ_j ΔX_i ΔY_j · 1{ I_i ∩ (J_j − θ) ≠ ∅ },   ρ(θ) = U(θ) / sqrt(Σ ΔX_i² Σ ΔY_j²)
     θ* = argmax ρ(θ) is the lag of Y behind X; θ* > 0 means Y moves after X. No grid, so no Epps
     bias and a 10 ms resolution: this is the instrument for "50–300 ms" claims. Runs on a handful of
     hours (ticks are 2.5 M rows an hour for Binance).
  2. VECM on the 100 ms venue-time grid, every hour and every day. Log mids of the same asset share one
     random walk (the efficient price); the error-correction model says who corrects toward whom:
         Δp_t = α (β'p_{t−1}) + Σ_k Γ_k Δp_{t−k} + e_t,   β'p = (p_j − p_1)_j   (known: same asset)
     Common trend ψ = α⊥' / (α⊥'Γι), Γ = I − ΣΓ_k. Hasbrouck information share of venue i for a
     Cholesky ordering π: IS_i = ([ψF]_i)² / (ψΩψ'), F = chol(Ω_π); reported as the min/max over all
     orderings (the bounds) and the midpoint. Gonzalo–Granger component share CS_i = α⊥,i / Σα⊥.
     IS mixes speed with quote noise (a noisy fast venue scores lower); Putniņš' information
     leadership share ILS = f(IS/IS', CS'/CS) isolates who is first, reported for perp vs each venue.
  3. Cross-venue response curves (event study on the venue-time grid): after a ≥ 1 bp move of venue i
     in one 100 ms bin, the mean signed move of venue j from the bin before the event to t+h, in units
     of i's move. h < 0 shows whether j had already moved (j leads); the level at 5 s shows how much of
     the move was information (perp's own curve < 1 means part of it reversed). The Polymarket 15m mid
     is one of the j's; its response time minus our receive staleness is the speed edge of plan §2.

Every clock is the venue's own stamp (D-046). Caveat carried into every table: venue clocks agree to
±10 ms at best, Binance spot's stamp is reconstructed (±10–25 ms, D-047), so differences under ~20 ms
are not resolved.
"""
from __future__ import annotations

import itertools
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl
from numba import njit

from .grid import HOUR_NS, NS, STEP_NS, btc15m_up_tokens, hour_start_ns, load_pm, load_source
from .s0_report import COLOR, LABEL, _clean_mask, _md, _venue_series, read_day, read_table, series_on_venue_clock

log = logging.getLogger(__name__)

VENUES = ["bn_perp", "bn_spot", "okx", "bybit", "cb", "hl"]
BASE = "bn_perp"
OTHERS = [v for v in VENUES if v != BASE]
BP = 1e4
# Why these eight hours for HY: two days × {Asian active, European morning / quiet, US open, late US},
# chosen from the S0 σ-by-hour table so busy and quiet hours are both represented
HY_HOURS = ["2026-11-14T02", "2026-11-14T11", "2026-11-14T15", "2026-11-14T22", "2026-11-15T02", "2026-11-15T09", "2026-11-15T14", "2026-11-15T22"]
THETAS_MS = np.arange(-1500, 1501, 10)  # venue pairs: ±1.5 s at 10 ms
THETAS_PM_MS = np.arange(-1500, 5001, 10)  # the Polymarket book can take seconds
SESSIONS = [("Asia 00–07", 0, 7), ("Europe 07–13", 7, 13), ("US 13–21", 13, 21), ("late 21–24", 21, 24)]
PRE, POST = 10, 50  # response window: 1 s before, 5 s after (100 ms bins)
PM_EDGE_S = (30, 60)  # ignore the first 30 s and the last 60 s of a 15-minute window (roll, expiry delta)


# ---- 1. Hayashi–Yoshida on ticks ------------------------------------------------------------------


@njit(cache=True)
def _hy_sum(tx: np.ndarray, dx: np.ndarray, ty: np.ndarray, y: np.ndarray, theta: int) -> float:
    """U(θ) by one sweep: for X's interval (tx[i−1], tx[i]] the Y intervals that overlap it after the
    shift are contiguous, so their ΔY's telescope to y[j_hi] − y[j_lo − 1]. Both pointers only move
    forward with i, so the cost is O(n + m) per θ instead of O(n·m)."""
    n, m = len(tx), len(ty)
    u = 0.0
    lo = 0  # first j with ty[j] > a
    hi = 0  # number of ty < b
    for i in range(1, n):
        a = tx[i - 1] + theta
        b = tx[i] + theta
        while lo < m and ty[lo] <= a:
            lo += 1
        while hi < m and ty[hi] < b:
            hi += 1
        jlo = lo if lo >= 1 else 1
        jhi = hi if hi <= m - 1 else m - 1
        if jhi >= jlo:
            u += dx[i] * (y[jhi] - y[jlo - 1])
    return u


def hy_curve(tx: np.ndarray, x: np.ndarray, ty: np.ndarray, y: np.ndarray, thetas_ms: np.ndarray) -> np.ndarray:
    """ρ(θ) for every θ; x, y are levels at stamps tx, ty (ns, sorted). θ > 0: y lags x."""
    dx = np.r_[0.0, np.diff(x)]
    nx, ny = float((dx ** 2).sum()), float((np.diff(y) ** 2).sum())
    if nx <= 0 or ny <= 0 or len(tx) < 100 or len(ty) < 100:
        return np.full(len(thetas_ms), np.nan)
    return np.array([_hy_sum(tx, dx, ty, y, int(t) * 1_000_000) for t in thetas_ms]) / np.sqrt(nx * ny)


def _changes(t: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Last value per stamp, then only the stamps where the value changes. Why: an unchanged quote
    adds a zero increment to U(θ) and only costs time; dropping it leaves every sum identical."""
    o = np.argsort(t, kind="stable")
    t, v = t[o], v[o]
    last = np.r_[t[1:] != t[:-1], True]
    t, v = t[last], v[last]
    ch = np.r_[True, v[1:] != v[:-1]]
    return t[ch], v[ch]


def venue_ticks(root: Path, s: str, day: str, hour: str) -> tuple[np.ndarray, np.ndarray]:
    """(venue stamp ns, log mid) at every mid change of one venue in one hour."""
    df = load_source(root, s, day, hour).filter(pl.col("ts_venue").is_not_null() & (pl.col("ask") >= pl.col("bid")))
    if not df.height:
        return np.array([], dtype=np.int64), np.array([])
    return _changes(df["ts_venue"].to_numpy().astype(np.int64), np.log(((df["bid"] + df["ask"]) / 2).to_numpy()))


def pm_ticks(root: Path, day: str, hour: str, tokens: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(server stamp ns, mid in cents) of the BTC 15m Up book, away from the window edges."""
    df = load_pm(root, day, hour, tokens)
    if not df.height:
        return np.array([], dtype=np.int64), np.array([])
    ts = df["ts_venue"].to_numpy().astype(np.int64)
    win = df["win"].to_numpy().astype(np.int64) * NS
    keep = (ts - win >= PM_EDGE_S[0] * NS) & (win + 900 * NS - ts >= PM_EDGE_S[1] * NS) & (df["ask"] > df["bid"]).to_numpy()
    return _changes(ts[keep], (((df["bid"] + df["ask"]) / 2) * 100).to_numpy()[keep])


def _clean_intervals(ws: pl.DataFrame, srcs: list[str], t0: int, t1: int) -> list[tuple[int, int]]:
    """Intersection of the sources' clean windows inside [t0, t1)."""
    out = [(t0, t1)]
    for s in srcs:
        w = ws.filter((pl.col("source") == s) & pl.col("clean"))
        if not w.height:
            continue
        nxt = []
        for a, b in out:
            for r in w.iter_rows(named=True):
                lo, hi = max(a, r["t0"]), min(b, r["t1"])
                if hi - lo >= 10 * NS:
                    nxt.append((lo, hi))
        out = nxt
    return out


def _rv_grid(t: np.ndarray, v: np.ndarray, a: int, b: int, step: int = NS) -> float:
    """Realized variance of the last-known value sampled every `step` inside [a, b)."""
    g = np.arange(a, b, step)
    i = np.searchsorted(t, g, side="right") - 1
    w = v[i[i >= 0]]
    return float((np.diff(w) ** 2).sum()) if len(w) > 1 else 0.0


def hy_pair(tx, x, ty, y, intervals, thetas_ms, min_n: int = 100) -> np.ndarray:
    """ρ(θ) pooled over clean intervals: U and both normalisers are sums, so they add up.

    Why the normaliser is the 1 s realized variance, not the tick one: at 100 ms the perp's returns are
    positively autocorrelated (S0 signature plot, variance ratio 0.64), so tick-level RV understates the
    true variance and ρ came out at 1.36 for Bybit. Sampled at 1 s the RV is close to the integrated
    variance. The scale does not move θ* (argmax is invariant to a constant); it makes ρ comparable."""
    U, nx, ny = np.zeros(len(thetas_ms)), 0.0, 0.0
    for a, b in intervals:
        ix, iy = (tx >= a) & (tx < b), (ty >= a) & (ty < b)
        if ix.sum() < min_n or iy.sum() < min_n:
            continue
        txx, xx, tyy, yy = tx[ix], x[ix], ty[iy], y[iy]
        dx = np.r_[0.0, np.diff(xx)]
        U += np.array([_hy_sum(txx, dx, tyy, yy, int(t) * 1_000_000) for t in thetas_ms])
        nx += _rv_grid(txx, xx, a, b)
        ny += _rv_grid(tyy, yy, a, b)
    return U / np.sqrt(nx * ny) if nx > 0 and ny > 0 else np.full(len(thetas_ms), np.nan)


def pm_intervals(ts: np.ndarray, base_iv: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Each 15-minute window (minus its edges) is its own interval. Why: the Up token of the next
    window is another instrument; an increment across the roll is a jump of tens of cents that has
    nothing to do with BTC."""
    if not len(ts):
        return []
    w0 = (ts.min() // NS // 900) * 900
    out = []
    for w in range(int(w0), int(ts.max() // NS) + 1, 900):
        a, b = (w + PM_EDGE_S[0]) * NS, (w + 900 - PM_EDGE_S[1]) * NS
        for c, d in base_iv:
            lo, hi = max(a, c), min(b, d)
            if hi - lo >= 60 * NS:
                out.append((lo, hi))
    return out


def hy_summary(thetas_ms: np.ndarray, rho: np.ndarray) -> dict:
    """θ*, ρ there and at 0, and the lead–lag ratio LLR = Σ_{θ>0} ρ² / Σ_{θ<0} ρ² (Huth–Abergel):
    > 1 means Y's moves line up with X's PAST moves more than the reverse, i.e. X leads."""
    if not np.isfinite(rho).any():
        return {"theta_ms": None, "rho_max": None, "rho_0": None, "llr": None}
    k = int(np.nanargmax(rho))
    w = min(-thetas_ms.min(), thetas_ms.max())  # Why symmetric: the Polymarket curve runs −1.5..+5 s
    pos, neg = (rho[(thetas_ms > 0) & (thetas_ms <= w)] ** 2).sum(), (rho[(thetas_ms < 0) & (thetas_ms >= -w)] ** 2).sum()
    return {"theta_ms": int(thetas_ms[k]), "rho_max": round(float(rho[k]), 4), "rho_0": round(float(rho[thetas_ms == 0][0]), 4),
            "llr": round(float(pos / neg), 3) if neg > 0 else None}


def hayashi_yoshida(root: Path, ws: pl.DataFrame, hours: list[str]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Perp vs every other venue and vs the Polymarket mid, per selected hour. Returns (summary, curves)."""
    summ, curves = [], []
    for dh in hours:
        day, hour = dh.split("T")
        t0 = hour_start_ns(day, hour)
        ticks = {s: venue_ticks(root, s, day, hour) for s in VENUES}
        ticks["pm"] = pm_ticks(root, day, hour, btc15m_up_tokens(root, day))
        tx, x = ticks[BASE]
        for s in OTHERS + ["pm"]:
            ty, y = ticks[s]
            if len(ty) < 100 or len(tx) < 100:
                continue
            th = THETAS_PM_MS if s == "pm" else THETAS_MS
            iv = _clean_intervals(ws, [BASE] + ([s] if s != "pm" else []), t0, t0 + HOUR_NS)
            if s == "pm":
                iv = pm_intervals(ty, iv)
            rho = hy_pair(tx, x, ty, y, iv, th, min_n=20 if s == "pm" else 100)
            summ.append({"day": day, "hour": int(hour), "x": BASE, "y": s, "n_x": len(tx), "n_y": len(ty), **hy_summary(th, rho)})
            curves += [{"day": day, "hour": int(hour), "y": s, "theta_ms": int(t), "rho": float(r)} for t, r in zip(th, rho)]
        log.info("HY %s done", dh)
    return pl.DataFrame(summ), pl.DataFrame(curves)


# ---- 2. VECM: information shares ------------------------------------------------------------------


def day_series(root: Path, ws: pl.DataFrame, day: str) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Venue-time 100 ms series for the day: log mid × 1e4 (bp) per venue, Polymarket mid in cents."""
    cols = [c for s in VENUES for c in (f"{s}_ts_venue", f"{s}_bid", f"{s}_ask")] + ["pm_ts_venue", "pm_bid", "pm_ask", "win"]
    g = read_day(root, day, cols)
    if g.height < 10_000:
        return np.array([]), {}
    g = g.with_columns([((pl.col(f"{s}_bid") + pl.col(f"{s}_ask")) / 2).alias(f"{s}_mid") for s in VENUES])
    t = g["t"].to_numpy()
    bins = np.arange(t[0], t[-1] + STEP_NS, STEP_NS)
    out = {s: BP * _venue_series(g, ws, s, bins, price=f"{s}_mid") for s in VENUES}
    # Polymarket: its own server stamp, no clean-window table (one stream, main recorder), window edges masked
    tv = g["pm_ts_venue"].fill_null(0).to_numpy()
    bid, ask, win = g["pm_bid"].to_numpy(), g["pm_ask"].to_numpy(), g["win"].fill_null(0).to_numpy().astype(np.int64) * NS
    mid = np.where((ask > bid) & (bid > 0), (bid + ask) / 2 * 100, np.nan)
    edge = (tv - win < PM_EDGE_S[0] * NS) | (win + 900 * NS - tv < PM_EDGE_S[1] * NS)
    pm = series_on_venue_clock(tv, mid, ~edge, bins, max_fill=6000)
    # Why also mask by bin time: a quote standing into the last minute is still "in the edge"
    bw = (bins // NS - (bins // NS) % 900) * NS  # the 15-minute window a bin belongs to (windows start on the quarter hour)
    pm[(bins - bw < PM_EDGE_S[0] * NS) | (bw + 900 * NS - bins < PM_EDGE_S[1] * NS)] = np.nan
    out["pm"] = pm
    return bins, out


def vecm_moments(P: np.ndarray, K: int) -> dict | None:
    """Sufficient statistics of the VECM OLS on one block (bp units): X'X, X'Y, Y'Y, n. Why moments:
    hours pool into regimes and days by adding them, and the fit is a 60×60 solve."""
    T, n = P.shape
    fin = np.isfinite(P).all(1)
    # row t of the equation explains dP[t] = P[t+1] − P[t]; it needs P[t−K .. t+1] finite
    bad = np.cumsum(np.r_[0, ~fin])
    t = np.arange(K, T - 1)
    ok = t[(bad[t + 2] - bad[t - K]) == 0]
    if len(ok) < 2000:
        return None
    dP = np.diff(P, axis=0)
    Z = P[:, 1:] - P[:, [0]]
    X = np.column_stack([np.ones(len(ok))] + [Z[ok]] + [dP[ok - k] for k in range(1, K + 1)])
    Y = dP[ok]
    return {"XtX": X.T @ X, "XtY": X.T @ Y, "YtY": Y.T @ Y, "n": len(ok), "T": T - 1, "K": K, "nvar": n}


def add_moments(ms: list[dict]) -> dict | None:
    ms = [m for m in ms if m]
    if not ms:
        return None
    return {"XtX": sum(m["XtX"] for m in ms), "XtY": sum(m["XtY"] for m in ms), "YtY": sum(m["YtY"] for m in ms),
            "n": sum(m["n"] for m in ms), "T": sum(m["T"] for m in ms), "K": ms[0]["K"], "nvar": ms[0]["nvar"]}


def shares_from_moments(m: dict) -> dict:
    """Hasbrouck bounds, Gonzalo–Granger shares and the common-trend weights from the pooled moments."""
    n, K = m["nvar"], m["K"]
    B = np.linalg.solve(m["XtX"] + 1e-9 * np.eye(len(m["XtX"])), m["XtY"])  # (1 + (n−1) + nK) × n
    Omega = (m["YtY"] - B.T @ m["XtY"]) / (m["n"] - B.shape[0])
    alpha = B[1:n].T  # n × (n−1): loading of each equation on the n−1 basis terms
    Gam = np.eye(n) - sum(B[n + k * n: n + (k + 1) * n].T for k in range(K))
    # α⊥: the direction the error-correction terms cannot touch — the permanent component
    a_perp = np.linalg.svd(alpha.T)[2][-1]
    if a_perp.sum() < 0:
        a_perp = -a_perp
    psi = a_perp / (a_perp @ Gam @ np.ones(n))
    cs = a_perp / a_perp.sum()
    denom = psi @ Omega @ psi
    lo, hi, mid = np.full(n, np.inf), np.full(n, -np.inf), np.zeros(n)
    perms = list(itertools.permutations(range(n)))
    for p in perms:
        p = list(p)
        F = np.linalg.cholesky(Omega[np.ix_(p, p)])
        v = psi[p] @ F
        sh = np.empty(n)
        sh[p] = v ** 2 / denom
        lo, hi, mid = np.minimum(lo, sh), np.maximum(hi, sh), mid + sh / len(perms)
    corr = Omega / np.sqrt(np.outer(np.diag(Omega), np.diag(Omega)))
    return {"is_lo": lo, "is_hi": hi, "is_mid": (lo + hi) / 2, "is_avg": mid, "cs": cs, "psi": psi, "alpha": alpha, "omega": Omega,
            "resid_corr": corr, "n": m["n"], "sigma_bp": np.sqrt(np.diag(Omega))}


def ils(is1: float, is2: float, cs1: float, cs2: float) -> float | None:
    """Putniņš (2013) information leadership share of venue 1 in a pair: cancels the quote-noise part
    of IS using CS, leaving who is first."""
    if min(is1, is2) <= 0 or min(abs(cs1), abs(cs2)) <= 0:
        return None
    a = abs(is1 / is2 * cs2 / cs1)
    b = abs(is2 / is1 * cs1 / cs2)
    return float(a / (a + b))


def information_shares(root: Path, ws: pl.DataFrame, days: list[str], K: int) -> dict:
    """Per hour, per day, per regime (session, σ tercile, day) for the six venues; pairwise perp vs each."""
    hour_rows, pair_rows, moments, pair_moments, vols, series_cache = [], [], {}, {}, {}, {}
    for d in days:
        bins, S = day_series(root, ws, d)
        if not len(bins):
            continue
        series_cache[d] = (bins, S)
        P = np.column_stack([S[v] for v in VENUES])
        for h in range(24):
            sl = slice(h * 36000, (h + 1) * 36000)
            if sl.start >= len(bins):
                break
            Ph = P[sl]
            if np.isfinite(Ph).all(1).mean() < 0.5:
                continue
            m = vecm_moments(Ph, K)
            if not m:
                continue
            moments[(d, h)] = m
            r = np.diff(Ph[::10, 0])
            vols[(d, h)] = float(np.nanstd(r[np.isfinite(r)]))
            sh = shares_from_moments(m)
            for i, v in enumerate(VENUES):
                hour_rows.append({"day": d, "hour": h, "venue": v, "is_lo": sh["is_lo"][i], "is_hi": sh["is_hi"][i], "is_mid": sh["is_mid"][i], "is_avg": sh["is_avg"][i],
                                  "cs": sh["cs"][i], "psi": sh["psi"][i], "sigma_e_bp": sh["sigma_bp"][i], "n": m["n"], "coverage": m["n"] / 36000, "sigma_1s_bp": vols[(d, h)]})
            for j, v in enumerate(VENUES):
                if v == BASE:
                    continue
                pm_ = vecm_moments(Ph[:, [0, j]], K)
                if not pm_:
                    continue
                pair_moments[(d, h, v)] = pm_
                ps = shares_from_moments(pm_)
                pair_rows.append({"day": d, "hour": h, "venue": v, "is_perp_lo": ps["is_lo"][0], "is_perp_hi": ps["is_hi"][0], "is_perp_mid": ps["is_mid"][0],
                                  "cs_perp": ps["cs"][0], "ils_perp": ils(ps["is_mid"][0], ps["is_mid"][1], ps["cs"][0], ps["cs"][1]),
                                  "resid_corr": ps["resid_corr"][0, 1], "n": pm_["n"]})
        log.info("VECM %s: %d hours", d, sum(1 for k in moments if k[0] == d))
    hours = pl.DataFrame(hour_rows)
    pairs = pl.DataFrame(pair_rows)

    def pooled(keys: list[tuple], label: str, kind: str) -> list[dict]:
        m = add_moments([moments[k] for k in keys if k in moments])
        if not m:
            return []
        sh = shares_from_moments(m)
        return [{"kind": kind, "regime": label, "hours": len([k for k in keys if k in moments]), "venue": v, "is_lo": sh["is_lo"][i], "is_hi": sh["is_hi"][i],
                 "is_mid": sh["is_mid"][i], "is_avg": sh["is_avg"][i], "cs": sh["cs"][i], "sigma_e_bp": sh["sigma_bp"][i], "n": sh["n"]} for i, v in enumerate(VENUES)]

    reg = []
    keys = sorted(moments)
    reg += pooled(keys, "all hours", "all")
    for d in days:
        reg += pooled([k for k in keys if k[0] == d], d, "day")
    for name, a, b in SESSIONS:
        reg += pooled([k for k in keys if a <= k[1] < b], name, "session")
    vs = np.array([vols[k] for k in keys])
    q1, q2 = np.quantile(vs, [1 / 3, 2 / 3])
    reg += pooled([k for k in keys if vols[k] <= q1], f"σ1s ≤ {q1:.2f} bp (calm)", "vol")
    reg += pooled([k for k in keys if q1 < vols[k] <= q2], f"{q1:.2f} < σ1s ≤ {q2:.2f} bp", "vol")
    reg += pooled([k for k in keys if vols[k] > q2], f"σ1s > {q2:.2f} bp (busy)", "vol")
    regimes = pl.DataFrame(reg)
    # pairwise pooled over all hours, per session
    preg = []
    for v in OTHERS:
        for label, sel in [("all hours", lambda k: True)] + [(name, (lambda a, b: lambda k: a <= k[1] < b)(a, b)) for name, a, b in SESSIONS]:
            m = add_moments([pair_moments[k] for k in pair_moments if k[2] == v and sel(k[:2])])
            if not m:
                continue
            ps = shares_from_moments(m)
            preg.append({"regime": label, "venue": v, "is_perp_lo": ps["is_lo"][0], "is_perp_hi": ps["is_hi"][0], "is_perp_mid": ps["is_mid"][0], "cs_perp": ps["cs"][0],
                         "ils_perp": ils(ps["is_mid"][0], ps["is_mid"][1], ps["cs"][0], ps["cs"][1]), "resid_corr": ps["resid_corr"][0, 1], "hours": m["T"] // 35999, "n": m["n"]})
    # the residual correlation matrix of the all-hours fit: how much the 100 ms grid leaves unresolved
    sh_all = shares_from_moments(add_moments([moments[k] for k in keys]))
    return {"hours": hours, "pairs": pairs, "regimes": regimes, "pair_regimes": pl.DataFrame(preg), "resid_corr": sh_all["resid_corr"], "series": series_cache}


# ---- 2b. the same VECM on a 20 ms tick clock (selected hours) ----------------------------------------

FINE_VENUES = ["bn_perp", "bn_spot", "okx", "bybit", "cb"]  # Hyperliquid left out: it lags ~500 ms, needs 25+ more lags, IS ≈ 0.01 at 100 ms


def tick_grid(t: np.ndarray, v: np.ndarray, bins: np.ndarray, max_age: int) -> np.ndarray:
    """Last value with stamp ≤ bin (venue clock), NaN when the last update is older than max_age ns."""
    i = np.searchsorted(t, bins, side="right") - 1
    out = np.full(len(bins), np.nan)
    ok = (i >= 0)
    ok[ok] &= (bins[ok] - t[i[ok]]) <= max_age
    out[ok] = v[i[ok]]
    return out


def vecm_fine(root: Path, ws: pl.DataFrame, hours: list[str], step_ms: int = 20, K: int = 25) -> tuple[pl.DataFrame, dict]:
    """Information shares on a `step_ms` venue-time grid built straight from ticks.
    Why: at 100 ms the perp, OKX and Bybit innovations are 0.8 correlated (they move inside the same bin),
    which is what makes the Hasbrouck bounds wide; a finer clock orders more of those moves. Why 20 ms and
    not 1 ms: venue clocks agree to ±10 ms (and Bybit's ticker is a 100 ms snapshot), so below ~20 ms
    the 'order' would be clock noise. K = 25 lags = 500 ms covers Coinbase's ~100 ms lag."""
    step = step_ms * 1_000_000
    rows, ms = [], []
    for dh in hours:
        day, hour = dh.split("T")
        t0 = hour_start_ns(day, hour)
        bins = np.arange(t0, t0 + HOUR_NS, step)
        cl = _clean_mask(ws, FINE_VENUES, pl.Series(bins)).to_numpy()
        cols = []
        for s in FINE_VENUES:
            tt, vv = venue_ticks(root, s, day, hour)
            cols.append(BP * tick_grid(tt, vv, bins, 5 * NS))
        P = np.column_stack(cols)
        P[~cl] = np.nan
        m = vecm_moments(P, K)
        if not m:
            continue
        ms.append(m)
        sh = shares_from_moments(m)
        for i, v in enumerate(FINE_VENUES):
            rows.append({"day": day, "hour": int(hour), "step_ms": step_ms, "venue": v, "is_lo": sh["is_lo"][i], "is_hi": sh["is_hi"][i], "is_mid": sh["is_mid"][i], "cs": sh["cs"][i], "n": m["n"]})
        log.info("fine VECM %s done", dh)
    pooled = shares_from_moments(add_moments(ms)) if ms else None
    return pl.DataFrame(rows), pooled


# ---- 3. response curves -----------------------------------------------------------------------------


def response_hour(S: dict[str, np.ndarray], base: str, targets: list[str], thr: float, pre: int = PRE, post: int = POST) -> dict:
    """Mean signed response of each target to a ≥ thr move of `base` in one 100 ms bin, h = −pre..post
    bins, from the level one bin before the event, divided by the mean |move| of the base."""
    p0 = S[base]
    r = np.diff(p0)  # r[t] = p0[t+1] − p0[t]: the move seen at bin t+1
    ev = np.where(np.abs(r) >= thr)[0] + 1
    ev = ev[(ev > pre) & (ev < len(p0) - post - 1)]
    out = {"n_events": 0}
    if len(ev) < 20:
        return out
    sgn = np.sign(r[ev - 1])
    scale = np.abs(r[ev - 1]).mean()
    H = np.arange(-pre, post + 1)
    for j in targets:
        W = S[j][ev[:, None] + H[None, :]] - S[j][ev - 1][:, None]
        ok = np.isfinite(W).all(1)
        if ok.sum() < 20:
            continue
        resp = (sgn[ok, None] * W[ok]).mean(0) / scale
        moved = (W[ok] != 0).mean(0)
        out[j] = {"resp": resp, "moved": moved, "n": int(ok.sum()), "resp_raw": (sgn[ok, None] * W[ok]).mean(0)}
    out["n_events"] = len(ev)
    out["scale"] = scale
    return out


def baseline_moved(p: np.ndarray, pre: int = PRE, post: int = POST) -> np.ndarray:
    """P(level at t+h ≠ level at t−1) at every bin: what 'moved' looks like without an event."""
    H = np.arange(-pre, post + 1)
    t = np.arange(pre + 1, len(p) - post - 1, 7)  # every 0.7 s is plenty and keeps memory flat
    W = p[t[:, None] + H[None, :]] - p[t - 1][:, None]
    ok = np.isfinite(W).all(1)
    return (W[ok] != 0).mean(0) if ok.sum() else np.full(len(H), np.nan)


def response_curves(series: dict[str, tuple[np.ndarray, dict]], thr_bp: float = 1.0, pm_thrs=(1.0, 2.0, 5.0)) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Per hour: venue i → every venue j (thr_bp), and perp → Polymarket mid at several thresholds.
    Returns long tables (one row per hour × base × target × h)."""
    rows, pm_rows = [], []
    H = np.arange(-PRE, POST + 1)
    for d, (bins, S) in series.items():
        for h in range(len(bins) // 36000):
            sl = slice(h * 36000, (h + 1) * 36000)
            Sh = {k: v[sl] for k, v in S.items()}
            for base in VENUES:
                out = response_hour(Sh, base, VENUES, thr_bp)
                for j, o in out.items():
                    if isinstance(o, dict):
                        rows += [{"day": d, "hour": h, "base": base, "target": j, "thr_bp": thr_bp, "h_ms": int(k) * 100, "resp": float(a), "n": o["n"]} for k, a in zip(H, o["resp"])]
            base_pm = baseline_moved(Sh["pm"])
            for thr in pm_thrs:
                out = response_hour(Sh, BASE, ["pm", BASE], thr)
                o = out.get("pm")
                if not o or BASE not in out:
                    continue
                pm_rows += [{"day": d, "hour": h, "thr_bp": thr, "h_ms": int(k) * 100, "resp_cents_per_bp": float(a) , "moved": float(mv), "moved_excess": float(mv - b0),
                             "perp_own": float(pp), "n": o["n"], "scale_bp": float(out["scale"])}
                            for k, a, mv, b0, pp in zip(H, o["resp_raw"] / out["scale"], o["moved"], base_pm, out[BASE]["resp"])]
            # the reverse: does the perp move after the Polymarket mid moves by ≥ 1 ¢?
            out = response_hour(Sh, "pm", [BASE, "pm"], 1.0)
            o = out.get(BASE)
            if o and "pm" in out:
                pm_rows += [{"day": d, "hour": h, "thr_bp": -1.0, "h_ms": int(k) * 100, "resp_cents_per_bp": float(a), "moved": float(mv), "moved_excess": float("nan"),
                             "perp_own": float(pp), "n": o["n"], "scale_bp": float(out["scale"])}
                            for k, a, mv, pp in zip(H, o["resp_raw"], o["moved"], out["pm"]["resp"])]
    return pl.DataFrame(rows), pl.DataFrame(pm_rows)


def aggregate_curves(df: pl.DataFrame, keys: list[str], val: str) -> pl.DataFrame:
    """Mean across hours with the standard error across hours (hours are the independent units; events
    inside an hour are not)."""
    return (df.group_by(keys + ["h_ms"]).agg(pl.col(val).mean().alias("mean"), (pl.col(val).std() / pl.len().sqrt()).alias("se"),
                                           pl.len().alias("hours"), pl.col("n").sum().alias("events")).sort(keys + ["h_ms"]))


def half_time_ms(h_ms: np.ndarray, resp: np.ndarray, frac: float = 0.5) -> int | None:
    """First h ≥ 0 where the response reaches `frac` of its value at the last horizon."""
    end = resp[-1]
    if not np.isfinite(end) or end == 0:
        return None
    for h, r in zip(h_ms, resp):
        if h >= 0 and r / end >= frac:
            return int(h)
    return None


# ---- plots ----------------------------------------------------------------------------------------


def plot_hy(curves: pl.DataFrame, summ: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ys = [s for s in OTHERS + ["pm"] if s in curves["y"].unique().to_list()]
    fig, axes = plt.subplots(2, 3, figsize=(15, 8))
    for ax, s in zip(axes.ravel(), ys):
        c = curves.filter(pl.col("y") == s)
        for (d, h), g in c.group_by(["day", "hour"], maintain_order=True):
            g = g.sort("theta_ms")
            ax.plot(g["theta_ms"], g["rho"], color=COLOR[s], alpha=0.25, lw=0.8)
        m = c.group_by("theta_ms").agg(pl.col("rho").mean()).sort("theta_ms")
        ax.plot(m["theta_ms"], m["rho"], color=COLOR[s], lw=2, label=f"{LABEL[s]} (mean of {c.select('day', 'hour').unique().height} h)")
        k = int(m["theta_ms"][int(np.nanargmax(m["rho"].to_numpy()))])
        ax.axvline(k, color="k", lw=0.8, ls="--")
        ax.axvline(0, color="grey", lw=0.5)
        ax.set_title(f"{LABEL[s]} vs Binance perp: θ* = {k:+d} ms", fontsize=10)
        ax.set_xlabel("θ, ms (> 0: this venue moves AFTER the perp)")
        ax.set_ylabel("HY correlation ρ(θ)")
        if s == "pm":
            ax.set_xlim(-1500, 5000)
        ax.legend(fontsize=7, loc="upper right")
    for ax in axes.ravel()[len(ys):]:
        ax.axis("off")
    fig.suptitle("Hayashi–Yoshida lead–lag on raw ticks, venue stamps (thin: single hours; bold: mean)", fontsize=12)
    fig.tight_layout()
    fig.savefig(out / "hy_curves.png", dpi=130)
    plt.close(fig)


def plot_is(hours: pl.DataFrame, regimes: pl.DataFrame, pairs: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 2, figsize=(15, 9))
    hs = hours.with_columns((pl.col("day") + "T" + pl.col("hour").cast(pl.String).str.zfill(2)).alias("dh")).sort("day", "hour")
    labels = hs["dh"].unique(maintain_order=True).to_list()
    xi = {l: i for i, l in enumerate(labels)}
    a = ax[0, 0]
    for v in VENUES:
        g = hs.filter(pl.col("venue") == v)
        x = [xi[l] for l in g["dh"]]
        a.plot(x, g["is_mid"], "o-", ms=3, lw=1.2, color=COLOR[v], label=LABEL[v])
        if v == BASE:
            a.fill_between(x, g["is_lo"], g["is_hi"], color=COLOR[v], alpha=0.15, lw=0)
    a.set_xticks(range(0, len(labels), 6))
    a.set_xticklabels([labels[i][5:] for i in range(0, len(labels), 6)], rotation=45, fontsize=7)
    a.set_ylim(0, 1)
    a.set_ylabel("Hasbrouck IS, midpoint of bounds")
    a.set_title("Information share per hour (band: perp's bounds)", fontsize=10)
    a.legend(fontsize=7, ncol=3)
    b = ax[0, 1]
    for v in VENUES:
        g = hs.filter(pl.col("venue") == v)
        b.plot([xi[l] for l in g["dh"]], g["cs"], "o-", ms=3, lw=1.2, color=COLOR[v], label=LABEL[v])
    b.axhline(0, color="grey", lw=0.5)
    b.set_xticks(range(0, len(labels), 6))
    b.set_xticklabels([labels[i][5:] for i in range(0, len(labels), 6)], rotation=45, fontsize=7)
    b.set_ylabel("Gonzalo–Granger component share")
    b.set_title("Component share per hour (weight in the common trend)", fontsize=10)
    c = ax[1, 0]
    sess = regimes.filter(pl.col("kind") == "session")
    names = sess["regime"].unique(maintain_order=True).to_list()
    w = 0.13
    for i, v in enumerate(VENUES):
        g = sess.filter(pl.col("venue") == v)
        x = np.array([names.index(r) for r in g["regime"]]) + (i - 2.5) * w
        c.bar(x, g["is_mid"], width=w * 0.9, color=COLOR[v], label=LABEL[v])
        c.errorbar(x, g["is_mid"], yerr=[g["is_mid"] - g["is_lo"], g["is_hi"] - g["is_mid"]], fmt="none", ecolor="k", elinewidth=0.7, capsize=2)
    c.set_xticks(range(len(names)))
    c.set_xticklabels(names, fontsize=8)
    c.set_ylabel("IS midpoint (whiskers: Hasbrouck bounds)")
    c.set_title("Information share by session, pooled hours (UTC; data = Fri evening, Sat, Sun)", fontsize=10)
    c.legend(fontsize=7, ncol=3)
    d = ax[1, 1]
    ps = pairs.with_columns((pl.col("day") + "T" + pl.col("hour").cast(pl.String).str.zfill(2)).alias("dh")).sort("day", "hour")
    for v in OTHERS:
        g = ps.filter(pl.col("venue") == v)
        d.plot([xi[l] for l in g["dh"]], g["ils_perp"], "o-", ms=3, lw=1.2, color=COLOR[v], label=f"perp vs {LABEL[v]}")
    d.axhline(0.5, color="grey", lw=0.8, ls="--")
    d.set_xticks(range(0, len(labels), 6))
    d.set_xticklabels([labels[i][5:] for i in range(0, len(labels), 6)], rotation=45, fontsize=7)
    d.set_ylim(0, 1)
    d.set_ylabel("ILS of the perp in the pair")
    d.set_title("Information leadership share, perp vs each venue (> 0.5: perp is first)", fontsize=10)
    d.legend(fontsize=7)
    fig.suptitle("VECM on the 100 ms venue-time grid, log mids, 10 lags", fontsize=12)
    fig.tight_layout()
    fig.savefig(out / "information_shares.png", dpi=130)
    plt.close(fig)


def plot_response(agg: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 5, figsize=(18, 7), sharey="row")
    for i, v in enumerate(OTHERS):
        # row 0: response of v to a perp move; row 1: response of the perp to v's move
        for row, base, tgt in ((0, BASE, v), (1, v, BASE)):
            ax = axes[row, i]
            for s, col in ((tgt, COLOR[tgt]), (base, COLOR[base])):
                g = agg.filter((pl.col("base") == base) & (pl.col("target") == s)).sort("h_ms")
                if not g.height:
                    continue
                ax.plot(g["h_ms"], g["mean"], color=col, lw=1.6, label=f"{LABEL[s]}{' (own)' if s == base else ''}")
                ax.fill_between(g["h_ms"], g["mean"] - 2 * g["se"], g["mean"] + 2 * g["se"], color=col, alpha=0.2, lw=0)
            ax.axhline(0, color="grey", lw=0.5)
            ax.axhline(1, color="grey", lw=0.5, ls=":")
            ax.axvline(0, color="grey", lw=0.5)
            ax.set_xlim(-PRE * 100, POST * 100)
            ax.set_xticks([-1000, 0, 1000, 2000, 3000, 4000])  # Why: the 5000 label collides with the next panel's −1000
            ax.set_title(f"{'perp → ' + LABEL[v] if row == 0 else LABEL[v] + ' → perp'}", fontsize=9)
            ax.set_xlabel("ms after the ≥ 1 bp move (venue clocks)")
            if i == 0:
                ax.set_ylabel("response / size of the move")
            ax.legend(fontsize=6, loc="lower right")
    fig.suptitle("Cross-venue response curves: mean ± 2 SE across hours; dotted = full pass-through", fontsize=12)
    fig.tight_layout()
    fig.savefig(out / "response_curves.png", dpi=130)
    plt.close(fig)


def plot_pm(aggr: pl.DataFrame, aggm: pl.DataFrame, stale_ms: float, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 3, figsize=(17, 5))
    cols = {1.0: "#8c564b", 2.0: COLOR["pm"], 5.0: "#d62728"}
    for thr in (1.0, 2.0, 5.0):
        g = aggr.filter(pl.col("thr_bp") == thr).sort("h_ms")
        if not g.height:
            continue
        ax[0].plot(g["h_ms"], g["mean"], color=cols[thr], lw=1.6, label=f"perp move ≥ {thr:g} bp ({g['events'][0]:,} events)")
        ax[0].fill_between(g["h_ms"], g["mean"] - 2 * g["se"], g["mean"] + 2 * g["se"], color=cols[thr], alpha=0.2, lw=0)
        m = aggm.filter(pl.col("thr_bp") == thr).sort("h_ms")
        ax[1].plot(m["h_ms"], m["mean"], color=cols[thr], lw=1.6, label=f"≥ {thr:g} bp")
        ax[1].fill_between(m["h_ms"], m["mean"] - 2 * m["se"], m["mean"] + 2 * m["se"], color=cols[thr], alpha=0.2, lw=0)
    for a in ax[:2]:
        a.axvline(0, color="grey", lw=0.5)
        a.axhline(0, color="grey", lw=0.5)
        a.axvline(stale_ms, color="k", lw=1, ls="--", label=f"our perp staleness p50 = {stale_ms:.0f} ms")
        a.set_xlim(-PRE * 100, POST * 100)
        a.set_xlabel("ms after the perp move (Binance stamp → Polymarket server stamp)")
    ax[0].set_ylabel("Polymarket 15m Up mid, ¢ per bp of perp move")
    ax[0].set_title("Response of the Polymarket mid to a perp move", fontsize=10)
    ax[0].legend(fontsize=7)
    ax[1].set_ylabel("P(mid changed) − unconditional")
    ax[1].set_title("Has the book moved yet? (excess over a random moment)", fontsize=10)
    ax[1].legend(fontsize=7)
    g = aggr.filter(pl.col("thr_bp") == -1.0).sort("h_ms")
    if g.height:
        ax[2].plot(g["h_ms"], g["mean"], color=COLOR[BASE], lw=1.6, label=f"perp, bp ({g['events'][0]:,} events)")
        ax[2].fill_between(g["h_ms"], g["mean"] - 2 * g["se"], g["mean"] + 2 * g["se"], color=COLOR[BASE], alpha=0.2, lw=0)
    ax[2].axvline(0, color="grey", lw=0.5)
    ax[2].axhline(0, color="grey", lw=0.5)
    ax[2].set_xlabel("ms after a ≥ 1 ¢ Polymarket mid move")
    ax[2].set_ylabel("Binance perp move, bp (signed by the PM move)")
    ax[2].set_title("The reverse: perp around a Polymarket mid move", fontsize=10)
    ax[2].legend(fontsize=7)
    fig.suptitle("The market's own response time (BTC 15m Up token; first 30 s / last 60 s of each window excluded)", fontsize=12)
    fig.tight_layout()
    fig.savefig(out / "pm_response.png", dpi=130)
    plt.close(fig)


def plot_pm_vs_btc(pmr: pl.DataFrame, stale_ms: float, out: Path, order_ms: float = 25.0) -> None:
    """The ≥ 1 bp perp jump and the Polymarket mid on ONE axis, each as a share of its own 5 s move,
    with the window we could act in: from our order landing (our perp staleness + one-way order path,
    D-031) to the book's half-way point. Below: ¢ per bp still missing from the book.
    Why one normalised axis and not two y-scales: bp and ¢ are different units, and a second axis would
    make the reader compare positions that mean nothing; shares of the final move compare directly."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    h = pmr.filter(pl.col("thr_bp") == 1.0)
    if not h.height:
        return
    g = (h.group_by("h_ms").agg(pl.col("resp_cents_per_bp").mean().alias("pm"), (pl.col("resp_cents_per_bp").std() / pl.len().sqrt()).alias("pm_se"),
                                pl.col("perp_own").mean().alias("btc"), (pl.col("perp_own").std() / pl.len().sqrt()).alias("btc_se"), pl.col("n").sum().alias("n")).sort("h_ms"))
    x = g["h_ms"].to_numpy()
    pm, pse, btc, bse = (g[c].to_numpy() for c in ("pm", "pm_se", "btc", "btc_se"))
    PM5, B5 = pm[-1], btc[-1]
    SEE, ORDER = stale_ms, stale_ms + order_ms
    t50 = float(np.interp(0.5, pm[x >= 0] / PM5, x[x >= 0]))
    fpm = lambda t: float(np.interp(t, x, pm))  # noqa: E731
    fig, (a, b) = plt.subplots(2, 1, figsize=(11, 8.2), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    for ax in (a, b):
        ax.axvspan(ORDER, t50, color="#2ca02c", alpha=0.10, lw=0)
        ax.axvline(0, color="grey", lw=0.6)
        ax.axvline(SEE, color="k", lw=1.1, ls="--")
        ax.axvline(ORDER, color="#2ca02c", lw=1.1, ls="--")
        ax.axvline(t50, color=COLOR["pm"], lw=1.1, ls=":")
    a.plot(x, btc / B5, color=COLOR[BASE], lw=2.2, label="Binance perp (BTC): its own move")
    a.fill_between(x, (btc - 2 * bse) / B5, (btc + 2 * bse) / B5, color=COLOR[BASE], alpha=0.15, lw=0)
    a.plot(x, pm / PM5, color=COLOR["pm"], lw=2.2, label="Polymarket 15m Up mid")
    a.fill_between(x, (pm - 2 * pse) / PM5, (pm + 2 * pse) / PM5, color=COLOR["pm"], alpha=0.18, lw=0)
    a.axhline(0, color="grey", lw=0.5)
    a.axhline(1, color="grey", lw=0.5, ls=":")
    yb, yp = float(np.interp(ORDER, x, btc)) / B5, fpm(ORDER) / PM5
    a.annotate("", xy=(ORDER + 15, yb), xytext=(ORDER + 15, yp), arrowprops=dict(arrowstyle="<->", color="#2ca02c", lw=1.6))
    a.text(ORDER + 45, (yb + yp) / 2, f"gap when our order lands:\nBTC {100 * yb:.0f} % done, book {100 * yp:.0f} % done", fontsize=9, color="#2ca02c", va="center")
    a.text(SEE - 10, 1.08, f"we see the\njump ({SEE:.0f} ms)", ha="right", fontsize=8.5)
    a.text(ORDER + 10, 1.08, f"our order can\nland (~{ORDER:.0f} ms)", ha="left", fontsize=8.5, color="#2ca02c")
    a.text(t50 + 15, 0.30, f"book half-way\n(~{t50:.0f} ms)", fontsize=8.5, color=COLOR["pm"])
    a.set_ylim(-0.25, 1.2)
    a.set_ylabel("share of the 5-second move done\n(each line on its own scale: 1 = where it ends at 5 s)")
    a.set_title(f"After a ≥ 1 bp Binance perp jump: BTC moves at once, the Polymarket book follows over ~1 s\n"
                f"({int(g['n'][0]):,} jumps, {h['hour'].len() // len(x)} h, venue clocks; bands ± 2 SE across hours)", fontsize=10.5)
    a.legend(loc="lower right", fontsize=9)
    xf = np.linspace(-PRE * 100, 3000, 4001)  # fine grid so the shaded window follows the curve
    missf = PM5 - np.interp(xf, x, pm)
    b.plot(xf, missf, color=COLOR["pm"], lw=2.2)
    sel = (xf >= ORDER) & (xf <= t50)
    b.fill_between(xf[sel], 0, missf[sel], color="#2ca02c", alpha=0.22, lw=0, label="window we could act in")
    b.axhline(0, color="grey", lw=0.5)
    for t, c, ha, dx in ((SEE, "k", "right", -20), (ORDER, "#2ca02c", "left", 25), (t50, COLOR["pm"], "left", 25)):
        b.plot([t], [PM5 - fpm(t)], "o", color=c, ms=6)
        b.text(t + dx, PM5 - fpm(t) + 0.05, f"{PM5 - fpm(t):.2f} ¢", fontsize=8.5, color=c, ha=ha)
    b.set_ylabel("¢ per bp of BTC move\nstill missing from the book")
    b.set_xlabel("ms after the Binance jump (Binance stamp → Polymarket server stamp)")
    b.set_xlim(-PRE * 100, 3000)
    b.legend(loc="upper right", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "pm_vs_btc.png", dpi=140)
    plt.close(fig)


# ---- run ------------------------------------------------------------------------------------------


def _f(df: pl.DataFrame, cols: list[str], nd: int = 3) -> pl.DataFrame:
    return df.with_columns([pl.col(c).round(nd) for c in cols if c in df.columns])


def run(root: Path, days: list[str], out: Path, hy_hours: list[str] | None = None, K: int = 10) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    ws = read_table(root, "feeds_clean_windows", days)
    st = read_table(root, "feeds_staleness", days)
    md = [f"# S1 tables — {', '.join(days)} (venue clocks, D-046; ±10 ms between venues, spot ±10–25 ms)", ""]
    # 1. HY
    hy_s, hy_c = hayashi_yoshida(root, ws, hy_hours or HY_HOURS)
    if hy_s.height:
        md += ["## Hayashi–Yoshida lead–lag vs Binance perp (ticks; θ > 0: venue lags; LLR > 1: perp leads)", _md(hy_s)]
        pooled = (hy_c.group_by("y", "theta_ms").agg(pl.col("rho").mean()).sort("y", "theta_ms"))
        hp = []
        for y, g in pooled.group_by("y", maintain_order=True):
            g = g.sort("theta_ms")
            hp.append({"y": y[0], **hy_summary(g["theta_ms"].to_numpy(), g["rho"].to_numpy()), "hours": hy_s.filter(pl.col("y") == y[0]).height,
                       "theta_median_ms": float(hy_s.filter(pl.col("y") == y[0])["theta_ms"].median()), "theta_min_ms": hy_s.filter(pl.col("y") == y[0])["theta_ms"].min(),
                       "theta_max_ms": hy_s.filter(pl.col("y") == y[0])["theta_ms"].max()})
        hy_p = pl.DataFrame(hp)
        md += ["### HY pooled over the selected hours (mean curve)", _md(hy_p)]
        plot_hy(hy_c, hy_s, out)
        hy_s.write_csv(out / "hy_summary.csv")
        hy_p.write_csv(out / "hy_pooled.csv")
        hy_c.write_csv(out / "hy_curves.csv")
    # 2. VECM
    IS = information_shares(root, ws, days, K)
    hours, regimes, pairs, preg = IS["hours"], IS["regimes"], IS["pairs"], IS["pair_regimes"]
    md += [f"## Information shares, pooled fits (VECM, {K} lags of 100 ms, log mids in bp)", _md(_f(regimes, ["is_lo", "is_hi", "is_mid", "is_avg", "cs", "sigma_e_bp"])),
           "is_avg = the share averaged over all 720 Cholesky orderings (sums to 1 across venues; the midpoint of the bounds does not)."]
    disp = hours.group_by("venue").agg(pl.col("is_mid").median().alias("is_mid_median"), pl.col("is_mid").quantile(0.25).alias("is_mid_q25"), pl.col("is_mid").quantile(0.75).alias("is_mid_q75"),
                                       (pl.col("is_hi") - pl.col("is_lo")).median().alias("bound_width_median"), pl.col("cs").median().alias("cs_median"),
                                       pl.col("cs").quantile(0.25).alias("cs_q25"), pl.col("cs").quantile(0.75).alias("cs_q75"), pl.len().alias("hours")).sort("is_mid_median", descending=True)
    md += ["## Hour-to-hour dispersion of the shares (51 hourly fits)", _md(_f(disp, [c for c in disp.columns if c not in ("venue", "hours")]))]
    md += ["## Pairwise perp vs venue (bivariate VECM, pooled)", _md(_f(preg, ["is_perp_lo", "is_perp_hi", "is_perp_mid", "cs_perp", "ils_perp", "resid_corr"]))]
    rc = pl.DataFrame({"venue": VENUES, **{v: np.round(IS["resid_corr"][:, i], 3) for i, v in enumerate(VENUES)}})
    md += ["## Residual correlation of the all-hours VECM (what 100 ms cannot order)", _md(rc)]
    # stability of the ranking across hours: Spearman of IS_mid between consecutive hours and across days
    rank_rows = []
    piv = hours.pivot(on="venue", index=["day", "hour"], values="is_mid").sort("day", "hour")
    M = piv.select(VENUES).to_numpy()
    ranks = np.argsort(np.argsort(-M, axis=1), axis=1)
    top = np.array(VENUES)[np.argmin(ranks, axis=1)]
    rank_rows.append({"stat": "hours where the perp has the highest IS midpoint", "value": f"{(top == BASE).mean():.0%} of {len(top)}"})
    rank_rows.append({"stat": "hours where the perp has the highest CS", "value": f"{(np.array(VENUES)[np.argmax(hours.pivot(on='venue', index=['day', 'hour'], values='cs').sort('day', 'hour').select(VENUES).to_numpy(), axis=1)] == BASE).mean():.0%}"})
    rhos = [np.corrcoef(ranks[i], ranks[i + 1])[0, 1] for i in range(len(ranks) - 1)]  # Pearson on ranks = Spearman
    rank_rows.append({"stat": "median Spearman ρ of the venue ranking, hour to hour", "value": f"{np.nanmedian(rhos):.2f}"})
    for d in days:
        sub = hours.filter(pl.col("day") == d).group_by("venue").agg(pl.col("is_mid").median()).sort("venue")
        rank_rows.append({"stat": f"{d} ranking by median IS midpoint", "value": " > ".join(sub.sort("is_mid", descending=True)["venue"].to_list())})
    stab = pl.DataFrame(rank_rows)
    md += ["## Stability of the order", _md(stab)]
    plot_is(hours, regimes, pairs, out)
    for name, df in (("is_hours", hours), ("is_regimes", regimes), ("is_pairs_hours", pairs), ("is_pairs_regimes", preg), ("is_dispersion", disp), ("is_stability", stab), ("resid_corr", rc)):
        df.write_csv(out / f"{name}.csv")
    # 2b. the 20 ms tick-clock VECM on the HY hours, with 100 ms on the same hours for a like-for-like comparison
    fine_rows = []
    for step, K_ in ((20, 25), (100, 5)):
        fr, fp = vecm_fine(root, ws, hy_hours or HY_HOURS, step, K_)
        if fp is None:
            continue
        fr.write_csv(out / f"is_fine_{step}ms_hours.csv")
        for i, v in enumerate(FINE_VENUES):
            fine_rows.append({"step_ms": step, "lags": K_, "venue": v, "is_lo": fp["is_lo"][i], "is_hi": fp["is_hi"][i], "is_mid": fp["is_mid"][i], "is_avg": fp["is_avg"][i], "cs": fp["cs"][i],
                              "is_mid_hour_median": float(fr.filter(pl.col("venue") == v)["is_mid"].median()),
                              "max_resid_corr_with_others": float(np.max(np.delete(fp["resid_corr"][i], i)))})
    fine = pl.DataFrame(fine_rows)
    if fine.height:
        md += ["## Information shares on a 20 ms tick clock vs 100 ms, the eight HY hours pooled (Hyperliquid excluded)", _md(_f(fine, ["is_lo", "is_hi", "is_mid", "is_avg", "cs", "is_mid_hour_median", "max_resid_corr_with_others"]))]
        fine.write_csv(out / "is_fine.csv")
    # 3. response curves
    resp, pmr = response_curves(IS["series"])
    agg = aggregate_curves(resp, ["base", "target", "thr_bp"], "resp")
    plot_response(agg, out)
    # summary: level at 100 ms, 500 ms, 5 s, and pre-event drift at −100 ms, for perp → j and j → perp
    def at(base, tgt, h):
        g = agg.filter((pl.col("base") == base) & (pl.col("target") == tgt) & (pl.col("h_ms") == h))
        return round(float(g["mean"][0]), 3) if g.height else None
    rr = []
    for v in VENUES:
        rr.append({"pair": f"perp → {v}", "pre_-1s": at(BASE, v, -1000), "pre_-500ms": at(BASE, v, -500), "h=0": at(BASE, v, 0), "h=100ms": at(BASE, v, 100), "h=300ms": at(BASE, v, 300), "h=500ms": at(BASE, v, 500), "h=1s": at(BASE, v, 1000), "h=5s": at(BASE, v, 5000),
                   "t50_ms": half_time_ms(*[agg.filter((pl.col("base") == BASE) & (pl.col("target") == v)).sort("h_ms")[c].to_numpy() for c in ("h_ms", "mean")])})
    for v in OTHERS:
        rr.append({"pair": f"{v} → perp", "pre_-1s": at(v, BASE, -1000), "pre_-500ms": at(v, BASE, -500), "h=0": at(v, BASE, 0), "h=100ms": at(v, BASE, 100), "h=300ms": at(v, BASE, 300), "h=500ms": at(v, BASE, 500), "h=1s": at(v, BASE, 1000), "h=5s": at(v, BASE, 5000),
                   "t50_ms": half_time_ms(*[agg.filter((pl.col("base") == v) & (pl.col("target") == BASE)).sort("h_ms")[c].to_numpy() for c in ("h_ms", "mean")])})
    rt = pl.DataFrame(rr)
    md += ["## Response curves: fraction of a ≥ 1 bp move passed through by h (mean over hours)",
           "Levels are measured from the bin before the event (h = −100 ms ≡ 0). A negative pre_ value means the target was already moving in the event's direction before it: the target partly leads.", _md(rt)]
    # Polymarket
    aggr = aggregate_curves(pmr, ["thr_bp"], "resp_cents_per_bp")
    aggm = aggregate_curves(pmr.filter(pl.col("thr_bp") > 0), ["thr_bp"], "moved_excess")
    stale = st.filter(pl.col("source") == BASE)
    stale_ms = float(np.average(stale["p50"], weights=stale["n"])) if stale.height else float("nan")
    plot_pm(aggr, aggm, stale_ms, out)
    plot_pm_vs_btc(pmr, stale_ms, out)
    pm_rows = []
    for thr in (1.0, 2.0, 5.0):
        g = aggr.filter(pl.col("thr_bp") == thr).sort("h_ms")
        m = aggm.filter(pl.col("thr_bp") == thr).sort("h_ms")
        if not g.height:
            continue
        hm, rm = g["h_ms"].to_numpy(), g["mean"].to_numpy()
        t50 = half_time_ms(hm, rm, 0.5)
        t80 = half_time_ms(hm, rm, 0.8)
        mv = m["mean"].to_numpy()
        # first horizon where the excess probability that the mid has changed reaches half its peak.
        # Why the peak and not the 5 s value: at long h the mid has usually changed anyway (random moment
        # included), so the excess decays back towards 0 and its last value is not a 'full' reaction
        hm_m = m["h_ms"].to_numpy()
        peak = np.nanmax(mv[hm_m >= 0])
        t_mv = next((int(h) for h, x in zip(hm_m, mv) if h >= 0 and x >= 0.5 * peak), None)
        t_peak = int(hm_m[hm_m >= 0][int(np.nanargmax(mv[hm_m >= 0]))])
        pm_rows.append({"perp_move_bp": thr, "events": int(g["events"][0]), "hours": int(g["hours"][0]), "resp_5s_cents_per_bp": round(float(rm[-1]), 3), "pre_-500ms": round(float(rm[hm == -500][0]), 3),
                        "resp_100ms_frac": round(float(rm[hm == 100][0] / rm[-1]), 2), "resp_300ms_frac": round(float(rm[hm == 300][0] / rm[-1]), 2), "resp_500ms_frac": round(float(rm[hm == 500][0] / rm[-1]), 2),
                        "resp_1s_frac": round(float(rm[hm == 1000][0] / rm[-1]), 2), "t50_ms": t50, "t80_ms": t80, "moved_excess_peak": round(float(peak), 3), "t_peak_moved_ms": t_peak, "t_half_peak_moved_ms": t_mv,
                        "our_perp_staleness_p50_ms": round(stale_ms), "speed_edge_t50_ms": None if t50 is None else int(t50 - stale_ms)})
    pmt = pl.DataFrame(pm_rows)
    md += ["## Polymarket 15m Up mid: response to a perp move (venue clocks) and the speed edge", _md(pmt),
           "speed_edge_t50 = time for the book to show half its response − our median receive delay of the perp; order latency to Polymarket (~60–90 ms from Europe) still to subtract."]
    for name, df in (("response_hours", resp), ("response_agg", agg), ("response_table", rt), ("pm_response_hours", pmr), ("pm_response_agg", aggr), ("pm_moved_agg", aggm), ("pm_table", pmt)):
        df.write_csv(out / f"{name}.csv")
    (out / "tables.md").write_text("\n".join(md))
    return out / "tables.md"
