"""Basis between the harness's BTC level (Binance USDT-M perp mid) and the strike's reference (Chainlink BTC/USD),
measured on the 100 ms receive grid `grid_100ms` (D-044), 2026-11-14 … 11-24. Measurement only, no harness code.

Per day it writes sums and per-cell statistics to research/fv/basis_cells.csv (every pooled number is a ratio of
sums, so days add) and a 1 s series (b, β, premium, slow states) to reports/fv/basis_series_1s.parquet (ignored by git) for the plots.
`python research/fv/basis_measure.py 2026-11-14 2026-11-15 …`; `basis_report.py` makes the tables and figures.

Clocks (D-046, D-049): Chainlink's value for second S reaches us ~1.1 s after S and reflects the venue composite ~0.57 s
before S. Two basis series are kept:
  b_raw(t) = 1e4·[ln perp(t) − ln CL known at t]   — the receive grid as the harness sees it (CL ~1.5 s older than the perp)
  b_al(S)  = 1e4·[ln perp(receive S − 0.4 s) − ln CL(S)] — venue-aligned at 1 s (perp venue time S − 0.53 ≈ CL's 0.57 s lead)
The alignment only removes the timing part of the sd; the level (medians) is the same either way, as the tables show.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from polymm.fv.data import load_strikes, slope_logodds, trailing_sigma  # noqa: E402
from polymm.feeds.s2_settlement import tau_eff  # noqa: E402

ROOT = Path("data_vps/feeds/tables/grid_100ms")
OUT = Path("research/fv")
NS = 1_000_000_000
STEP = NS // 10
BP = 1e4
COLS = ["t", "bn_perp_bid", "bn_perp_ask", "bn_spot_bid", "bn_spot_ask", "cb_bid", "cb_ask", "chainlink_px", "chainlink_ts_price",
        "usdt_bid", "usdt_ask", "win", "pm_bid", "pm_ask", "pm_ts_recv"]
SIGMA_WINDOW_S, SIGMA_MIN_OBS, TWAP_D, TWAP_LEN = 900, 450, 3, 60  # the harness's constants (fv/config.py)
PB = ((0, 0.05), (0.05, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 0.4), (0.4, 0.45), (0.45, 0.5))  # |mid − 0.5| buckets
LEVELS = ("a_raw", "b_med15", "c_live", "c2_med60", "c3_med1h", "d_s3")
HS = {0.25: 2, 1.0: 10}  # pass-through horizons (steps)


def tau_buckets() -> list[tuple[str, float, float]]:
    out = [(f"{a:03d}", a, a + 15) for a in range(0, 120, 15)]  # 15 s inside the last 2 min
    out += [(f"{a:03d}", a, a + 60) for a in range(120, 900, 60)]  # 60 s elsewhere
    return out


def day_frame(day: str) -> pl.DataFrame:
    """The day's grid on a complete regular 100 ms clock (missing hours become null rows), needed columns only."""
    files = sorted((ROOT / f"dt={day}").glob("hour=*/part-grid.parquet"))
    if not files:
        raise FileNotFoundError(day)
    g = pl.concat([pl.read_parquet(f, columns=COLS) for f in files]).sort("t")
    d0 = int(np.datetime64(day, "s").astype("int64"))
    full = pl.DataFrame({"t": np.arange(d0 * NS, (d0 + 86400) * NS, STEP, dtype=np.int64)})
    return full.join(g, on="t", how="left")


def prev_tail(day: str) -> np.ndarray | None:
    """The previous day's last 20 min of perp mids at 1 s, for the σ warm-up (the harness loads PRE_DAY_S = 1200 s)."""
    prev = str(np.datetime64(day) - np.timedelta64(1, "D"))
    f = ROOT / f"dt={prev}" / "hour=23" / "part-grid.parquet"
    if not f.exists():
        return None
    g = pl.read_parquet(f, columns=["t", "bn_perp_bid", "bn_perp_ask"]).sort("t").filter(pl.col("t") % NS == 0).tail(1200)
    return np.log((g["bn_perp_bid"] + g["bn_perp_ask"]).to_numpy() / 2)


def rolling_median(x: np.ndarray, w: int, min_n: int) -> np.ndarray:
    return pl.Series(x).rolling_median(window_size=w, min_samples=min_n).to_numpy()


def acf(x: np.ndarray, lags: list[int]) -> dict[int, float]:
    x = x - np.nanmean(x)
    v = np.nanmean(x * x)
    out = {}
    for L in lags:
        a, b = x[L:], x[:-L]
        ok = np.isfinite(a) & np.isfinite(b)
        out[L] = float(np.mean(a[ok] * b[ok]) / v) if ok.sum() > 100 else float("nan")
    return out


def measure(day: str, strikes: dict[int, float]) -> tuple[list[dict], pl.DataFrame]:
    g = day_frame(day)
    t = g["t"].to_numpy()
    n = len(t)
    mid = lambda c: (g[f"{c}_bid"] + g[f"{c}_ask"]).to_numpy() / 2  # noqa: E731
    lnP, lnS, lnC = np.log(mid("bn_perp")), np.log(mid("bn_spot")), np.log(mid("cb"))
    lnCL = np.log(g["chainlink_px"].to_numpy())
    beta = BP * np.log(mid("usdt"))  # 1e4 ln(USDT/USD), D-050's β
    win = g["win"].to_numpy()
    win = np.where(np.isfinite(win.astype(float)), win, (t // NS) // 900 * 900).astype(np.int64)
    secs_in = (t - win * NS) / NS
    tau = 900.0 - secs_in
    sec_rows = np.arange(0, n, 10)
    S = t[sec_rows] // NS  # whole seconds of the day

    # -- the basis on the receive grid (what the harness sees) --
    b_raw = BP * (lnP - lnCL)

    # -- venue-aligned at 1 s: CL(S) vs perp at receive S − 0.4 s --
    clp = g.select("chainlink_ts_price", "chainlink_px").drop_nulls().unique("chainlink_ts_price").sort("chainlink_ts_price")
    cl_sec = (clp["chainlink_ts_price"].to_numpy() // NS).astype(np.int64)
    cl_px = clp["chainlink_px"].to_numpy()
    cl_at = np.full(len(S), np.nan)
    pos = np.searchsorted(cl_sec, S)
    hit = (pos < len(cl_sec)) & (cl_sec[np.minimum(pos, len(cl_sec) - 1)] == S)
    cl_at[hit] = cl_px[pos[hit]]
    perp_rows = sec_rows - 4  # receive S − 0.4 s
    perp_al = np.where(perp_rows >= 0, lnP[np.maximum(perp_rows, 0)], np.nan)
    b_al = BP * (perp_al - np.log(cl_at))
    b_raw_s = b_raw[sec_rows]
    beta_s = beta[sec_rows]

    # -- slow states known at t: trailing medians of the venue-aligned 1 s series, shifted by 2 s (Chainlink's value for
    #    second S reaches us ~1.1 s after S, p99 ~2.5 s), so the state at receive second S uses b_al(S' ≤ S − 2) only.
    #    Why venue-aligned and not the receive series: a late Chainlink delivery (11-24: delays of tens of seconds for
    #    hours) turns the receive-clock basis into "BTC's move since the last delivery" (sd 9 bp that day); the
    #    price-second alignment is immune to our pipe.
    def known(x: np.ndarray, lag: int = 2) -> np.ndarray:
        return np.r_[np.full(lag, np.nan), x[:-lag]]
    b_known = known(b_al)
    b_med60 = rolling_median(b_known, 60, 30)
    b_med15 = rolling_median(b_known, 900, 450)
    b_med1h = rolling_median(b_known, 3600, 1800)
    beta_med60 = rolling_median(beta_s, 60, 30)
    # S3-style split (D-050): perp + β̃ − median_15min(perp + β̃ − CL) → the correction subtracted from ln perp is med15(b + β̃) − β̃
    prem_live = b_known + beta_med60  # perp − CL after the currency, per second
    prem_med15 = rolling_median(prem_live, 900, 450)
    corr_s3 = prem_med15 - beta_med60

    # -- decomposition at 1-min means (S3 §4): currency + premium --
    minute = (S // 60).astype(np.int64)
    pc = BP * (lnP - lnC)[sec_rows]  # perp − Coinbase
    sc = BP * (lnS - lnC)[sec_rows]  # spot − Coinbase
    ps = BP * (lnP - lnS)[sec_rows]  # perp − spot
    ccl = BP * (lnC - lnCL)[sec_rows]  # Coinbase − Chainlink (both USD; receive-grid timing inside)
    dm = pl.DataFrame({"minute": minute, "b_al": b_al, "b_raw": b_raw_s, "beta": beta_s, "pc": pc, "sc": sc, "ps": ps, "ccl": ccl})
    dm = dm.group_by("minute").agg(pl.all().mean()).sort("minute").with_columns(
        (pl.col("pc") + pl.col("beta")).alias("prem_perp"), (pl.col("sc") + pl.col("beta")).alias("prem_spot"), pl.lit(day).alias("day"))

    rows: list[dict] = []

    def put(kind: str, key: str, **kw):
        rows.append({"day": day, "kind": kind, "key": key, **{k: (float(v) if v is not None else None) for k, v in kw.items()}})

    # 1 · level statistics per day
    for name, x in (("b_raw_100ms", b_raw), ("b_raw_1s", b_raw_s), ("b_al_1s", b_al), ("b_med60", b_med60), ("b_med15", b_med15), ("b_med1h", b_med1h),
                    ("beta", beta_s), ("minus_beta", -beta_s), ("prem_perp_1min", dm["prem_perp"].to_numpy()), ("prem_spot_1min", dm["prem_spot"].to_numpy()),
                    ("perp_minus_spot_1min", dm["ps"].to_numpy()), ("cb_minus_cl_1min", dm["ccl"].to_numpy()), ("perp_minus_cb_1min", dm["pc"].to_numpy())):
        xx = x[np.isfinite(x)]
        if len(xx):
            put("level", name, n=len(xx), mean=xx.mean(), sd=xx.std(), p5=np.percentile(xx, 5), p50=np.median(xx), p95=np.percentile(xx, 95))
    # regression of b (1-min means) on −β: slope should be ≈ 1 if the currency carries the level (S3 found −0.97 … −1.05 on β)
    ok = np.isfinite(dm["b_al"].to_numpy()) & np.isfinite(dm["beta"].to_numpy())
    if ok.sum() > 30:
        X, Y = -dm["beta"].to_numpy()[ok], dm["b_al"].to_numpy()[ok]
        sl = np.cov(X, Y)[0, 1] / np.var(X, ddof=1) if np.var(X) > 0 else float("nan")
        put("reg", "b_on_minus_beta_1min", n=ok.sum(), slope=sl, r2=np.corrcoef(X, Y)[0, 1] ** 2 if np.var(X) > 0 else float("nan"))

    # autocorrelation (1 s series) and half-life from the 1-min means
    for name, x, lags in (("b_al_1s", b_al, [1, 2, 5, 10, 30, 60, 300, 900, 1800, 3600]), ("b_med60", b_med60, [60, 300, 900, 1800, 3600])):
        for L, r in acf(x, lags).items():
            put("acf", f"{name}@{L}", lag_s=L, rho=r)
    bm = dm["b_al"].to_numpy()
    r1 = acf(bm, [1, 15, 60])
    put("acf", "b_1min@1", lag_s=60, rho=r1[1]); put("acf", "b_1min@15", lag_s=900, rho=r1[15]); put("acf", "b_1min@60", lag_s=3600, rho=r1[60])
    if np.isfinite(r1[1]) and 0 < r1[1] < 1:
        put("halflife", "b_1min_ar1_min", hl_min=-np.log(2) / np.log(r1[1]), rho1=r1[1])

    # the increments: sd of changes of b vs of BTC at 1 s, 60 s, 900 s (P14)
    lnP_s = lnP[sec_rows]
    for L in (1, 60, 900):
        for name, x in (("b_al", b_al), ("b_med60", b_med60), ("beta", beta_s), ("lnB_bp", BP * lnP_s)):
            d = x[L:] - x[:-L]
            d = d[np.isfinite(d)]
            if len(d):
                put("incr", f"{name}@{L}", lag_s=L, sd=d.std(), n=len(d))

    # within-window drift: b_state(t) − b_state(window start), sd by minute into the window (sums → pooled)
    win_s = win[sec_rows]
    start = np.r_[True, win_s[1:] != win_s[:-1]]
    start_idx = np.maximum.accumulate(np.where(start, np.arange(len(S)), 0))
    full_start = (S - win_s) == 0  # the window's first second is on this day
    seen_start = np.maximum.accumulate(np.where(start & full_start, 1, 0)) > 0
    min_in = ((S - win_s) // 60).astype(int)
    for name, x in (("b_al", b_al), ("b_med60", b_med60), ("b_med15", b_med15), ("b_med1h", b_med1h), ("beta", beta_s), ("corr_s3", corr_s3)):
        dx = x - x[start_idx]
        for m in range(15):
            mk = (min_in == m) & np.isfinite(dx) & seen_start
            if mk.sum() > 10:
                put("window_drift", f"{name}@{m:02d}", minute=m, n=mk.sum(), ss=(dx[mk] ** 2).sum(), s=dx[mk].sum(), max_abs=np.abs(dx[mk]).max())

    # funding cycle: premium (1-min) by hour-of-day mod 8 (Binance funding 00/08/16 UTC) and by hour of day
    hr = ((dm["minute"].to_numpy() * 60) % 86400) / 3600.0
    for name, x in (("prem_perp", dm["prem_perp"].to_numpy()), ("perp_minus_spot", dm["ps"].to_numpy()), ("b_al", dm["b_al"].to_numpy()), ("minus_beta", -dm["beta"].to_numpy())):
        for h8 in range(8):
            mk = (np.floor(hr) % 8 == h8) & np.isfinite(x)
            if mk.sum():
                put("funding8", f"{name}@{h8}", h8=h8, n=mk.sum(), s=x[mk].sum(), ss=(x[mk] ** 2).sum())
        for h in range(24):
            mk = (np.floor(hr) == h) & np.isfinite(x)
            if mk.sum():
                put("hour", f"{name}@{h:02d}", hour=h, n=mk.sum(), s=x[mk].sum(), ss=(x[mk] ** 2).sum())

    # 2 · the strike: CL at the start second vs K, perp at the start vs K
    for W in np.unique(win_s[full_start]):
        K = strikes.get(int(W))
        if K is None:
            continue
        i = int(np.searchsorted(S, W))
        if i >= len(S) or S[i] != W:
            continue
        e_cl = BP * (np.log(cl_at[i]) - np.log(K))
        e_perp_al = BP * (perp_al[i] - np.log(K))
        e_perp_recv = BP * (lnP[sec_rows[i]] - np.log(K))
        put("strike", str(int(W)), e_cl_bp=e_cl, e_perp_al_bp=e_perp_al, e_perp_recv_bp=e_perp_recv, b_al_bp=b_al[i], b_raw_bp=b_raw_s[i],
            b_med60_bp=b_med60[i], b_med15_bp=b_med15[i], b_med1h_bp=b_med1h[i], diff_check=(e_perp_al - e_cl) - b_al[i])

    # 3 · what the basis does to the slope, on the 100 ms receive grid as the harness does it
    pt = prev_tail(day)
    lnB_sec = lnP_s if pt is None else np.r_[pt, lnP_s]
    sig = trailing_sigma(lnB_sec, SIGMA_WINDOW_S, SIGMA_MIN_OBS)[-len(S):]
    sigma = sig[np.arange(n) // 10]
    Kw = np.array([strikes.get(int(w), np.nan) for w in win])
    teff = tau_eff(tau, TWAP_D, TWAP_LEN)
    sv_bp = BP * sigma * np.sqrt(teff)
    up = np.arange(n) // 10
    corr = {"a_raw": np.zeros(n), "b_med15": b_med15[up] / BP, "c_live": b_raw / BP, "c2_med60": b_med60[up] / BP,
            "c3_med1h": b_med1h[up] / BP, "d_s3": corr_s3[up] / BP}  # c_live: lnP − b_raw = the Chainlink level known at t
    sp, pm = {}, {}
    for L in LEVELS:
        sp[L], pm[L] = slope_logodds(lnP - corr[L], Kw, sigma, teff)
    pm_bid, pm_ask, pm_ts = g["pm_bid"].to_numpy(), g["pm_ask"].to_numpy(), g["pm_ts_recv"].to_numpy().astype(float)
    book_ok = np.isfinite(pm_bid) & np.isfinite(pm_ask) & (pm_bid > 0) & (pm_ask < 1) & (pm_bid < pm_ask) & ((t - pm_ts) / NS <= 10)
    pmid = np.where(book_ok, (pm_bid + pm_ask) / 2, np.nan)
    x = np.log(np.clip(pmid, 1e-3, 1 - 1e-3) / (1 - np.clip(pmid, 1e-3, 1 - 1e-3)))
    base = np.isfinite(lnP) & np.isfinite(b_raw) & np.isfinite(sigma) & np.isfinite(Kw) & (teff > 0) & (secs_in >= 30) & np.isfinite(corr["b_med15"])
    with np.errstate(all="ignore"):
        err_sd = np.abs(b_raw) / sv_bp  # the raw level error in units of σ√τ_eff
    d_a = lnP - np.log(Kw); d_c = lnP - b_raw / BP - np.log(Kw)
    side_diff = np.sign(d_a) != np.sign(d_c)
    with np.errstate(all="ignore"):
        rel_s = np.abs(sp["a_raw"] - sp["c_live"]) / sp["c_live"]
    rel_s = np.where(np.isfinite(rel_s), rel_s, np.nan)
    dist = np.abs(pmid - 0.5)
    for key, lo, hi in tau_buckets():
        mk = base & (tau >= lo) & (tau < hi)
        if mk.sum() < 100:
            continue
        rec = dict(tau_lo=lo, tau_hi=hi, n=mk.sum(), err_sd_med=np.nanmedian(err_sd[mk]), err_sd_p90=np.nanpercentile(err_sd[mk], 90),
                   sv_bp_med=np.median(sv_bp[mk]), side_diff=side_diff[mk].mean(), rel_s_med=np.nanmedian(rel_s[mk]), rel_s_p90=np.nanpercentile(rel_s[mk], 90),
                   abs_b_med=np.median(np.abs(b_raw[mk])))
        mb = mk & book_ok
        rec["n_book"] = mb.sum()
        for L in LEVELS:  # each level on its own finite rows (a 60 s / 1 h state can be missing where the 15-min one is not)
            e = 100 * (pm[L][mb] - pmid[mb]); e = e[np.isfinite(e)]
            rec[f"ss_{L}"] = (e * e).sum(); rec[f"sabs_{L}"] = np.abs(e).sum(); rec[f"n_{L}"] = len(e)
        put("tau", key, **rec)
        for plo, phi in PB:  # by moneyness of the mid
            mm = mb & (dist >= plo) & (dist < phi)
            if mm.sum() < 50:
                continue
            r2 = dict(tau_lo=lo, tau_hi=hi, p_lo=plo, p_hi=phi, n_book=mm.sum())
            for L in LEVELS:
                e = 100 * (pm[L][mm] - pmid[mm]); e = e[np.isfinite(e)]
                r2[f"ss_{L}"] = (e * e).sum(); r2[f"n_{L}"] = len(e)
            put("tau_p", f"{key}|{plo:.2f}", **r2)

    # 4 · pass-through β = Σ m y / Σ m² per τ bucket, m0 = s·(lnB_t − lnB_{t−0.2 s}) with s from each level
    dln = np.full(n, np.nan); dln[2:] = lnP[2:] - lnP[:-2]
    same2 = np.r_[False, False, win[2:] == win[:-2]]
    for h, k in HS.items():
        y = np.full(n, np.nan); y[:-k] = x[k:] - x[:-k]
        yok = np.zeros(n, bool); yok[:-k] = (win[k:] == win[:-k]) & book_ok[k:] & book_ok[:-k]
        for L in ("a_raw", "c_live", "b_med15", "c2_med60"):
            m = sp[L] * dln
            okm = base & yok & same2 & np.isfinite(m) & np.isfinite(y)
            for key, lo, hi in tau_buckets():
                mk = okm & (tau >= lo) & (tau < hi)
                if mk.sum() < 100:
                    continue
                a, yy = m[mk], y[mk]
                put("pass", f"{L}|{h}|{key}", level_i=LEVELS.index(L), h=h, tau_lo=lo, tau_hi=hi, n=mk.sum(), smy=(a * yy).sum(), smm=(a * a).sum(), syy=(yy * yy).sum())

    series = pl.DataFrame({"S": S, "day": day, "b_raw": b_raw_s, "b_al": b_al, "b_med60": b_med60, "b_med15": b_med15, "b_med1h": b_med1h, "beta": beta_s,
                           "beta_med60": beta_med60, "prem_live": prem_live, "corr_s3": corr_s3, "pc": pc, "ps": ps, "sc": sc, "ccl": ccl,
                           "lnB": lnP_s, "win": win_s, "sigma_bp": BP * sig})
    return rows, series


def main(days: list[str]) -> None:
    strikes = load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
    cells_f, ser_f = OUT / "basis_cells.csv", Path("reports/fv/basis_series_1s.parquet")
    cells = pl.read_csv(cells_f) if cells_f.exists() else None
    ser = pl.read_parquet(ser_f) if ser_f.exists() else None
    for day in days:
        rows, s = measure(day, strikes)
        r = pl.DataFrame(rows, infer_schema_length=None)
        cells = r if cells is None else pl.concat([cells.filter(pl.col("day") != day), r], how="diagonal_relaxed")
        ser = s if ser is None else pl.concat([ser.filter(pl.col("day") != day), s])
        cells.write_csv(cells_f); ser.write_parquet(ser_f)
        print(day, "done", len(rows), "cells", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
