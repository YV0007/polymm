"""S3 of the nowcast plan: the settlement currency (D-050).

    polymm-feeds s3 --days 2026-11-13,2026-11-14,2026-11-15 [--out research/s3]

The market settles on Chainlink BTC/USD; our fastest sources (Binance perp and spot, OKX, Bybit) quote
BTC in USDT. Since  ln(BTC/USD) = ln(BTC/USDT) + ln(USDT/USD),  a USDT venue reads high by
−β_t, with β_t = 10⁴ · ln(USDT/USD) from Coinbase's USDT-USD book (recorded in `grid_100ms`, `usdt_*`).
The perps add their own premium over spot (funding). Three measurements and one decision:

  1. β_t itself: level, range, how often and how far it moves at 1 s … 1 h, next to BTC's own moves.
  2. The gaps: each USDT venue minus Coinbase BTC-USD, and the composite minus Chainlink (b_t), split
     into the currency part (−β_t) and a premium; how much of each gap β_t explains, in levels and in
     15-minute changes.
  3. The settlement rebuild of S2 from the venues alone, under four conversions: none; the S2 slow level
     (trailing 15-min median of composite − Chainlink); live β_t plus a slow premium; and a
     Chainlink-free one anchored on Coinbase USD. Error vs finalPrice, and 1 s tracking of Chainlink.
  Decision rule (plan): correct USDT venues by β_t live if β_t's 1–60 s moves are comparable to BTC's at
  those horizons; otherwise treat the conversion as a slow level inside a window.

Clocks: venues and USDT-USD on their own stamps (D-046), Chainlink on its second.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import polars as pl

from .grid import NS, STEP_NS
from .s0_report import _md, read_day, series_on_venue_clock
from .s2_settlement import (TW_LEN, WIN_S, at_seconds, composite_100ms, load_oracles, resolved_windows,
                            window_means)

log = logging.getLogger(__name__)

USDT_VENUES = ["bn_perp", "bn_spot", "okx", "bybit"]
HORIZONS_S = [1, 10, 60, 300, 900, 3600]
USDT_MAX_AGE_BINS = 6000  # a USDT-USD quote counts as current for 10 minutes: the book is quiet, not stale
CL_LAG_BINS = 6  # Chainlink ≈ composite 0.57 s earlier (S2): 6 bins of 100 ms
LABEL = {"bn_perp": "Binance perp", "bn_spot": "Binance spot", "okx": "OKX perp", "bybit": "Bybit perp", "cb": "Coinbase BTC-USD", "comp": "composite (perp/OKX/Bybit)"}


# ---- data ---------------------------------------------------------------------------------------


def usdt_series(root: Path, days: list[str], t0_ns: int, n: int) -> np.ndarray:
    """β on the venue-time 100 ms axis of `composite_100ms`: 10⁴ · ln(USDT-USD mid), bp.
    Why no clean-window mask: the feed has no clean-window rules (it is not a price source of the grid's
    venue set); a quiet stablecoin book is still valid, so the last quote holds for 10 minutes."""
    out = np.full(n, np.nan)
    for d in days:
        g = read_day(root, d, ["usdt_ts_venue", "usdt_bid", "usdt_ask"])
        if not g.height:
            continue
        t = g["t"].to_numpy()
        bins = np.arange(t[0], t[-1] + STEP_NS, STEP_NS)
        mid = ((g["usdt_bid"] + g["usdt_ask"]) / 2).to_numpy()
        tv = g["usdt_ts_venue"].fill_null(0).to_numpy()
        v = series_on_venue_clock(tv, 1e4 * np.log(np.where(mid > 0, mid, np.nan)), np.ones(len(tv), bool), bins, USDT_MAX_AGE_BINS)
        i = ((bins - t0_ns) // STEP_NS).astype(np.int64)
        ok = (i >= 0) & (i < n)
        out[i[ok]] = np.where(np.isfinite(v[ok]), v[ok], out[i[ok]])
    return out


def per_second(secs: np.ndarray, t0_ns: int, V: dict, beta100: np.ndarray, O: dict) -> dict[str, np.ndarray]:
    """Everything on whole seconds (bp). Venues and β at the second's venue time; Chainlink as printed;
    'comp_cl' = the composite 0.57 s earlier, i.e. what Chainlink shows now (S2)."""
    S = {v: at_seconds(t0_ns, V[v], secs) for v in USDT_VENUES + ["cb", "comp"]}
    S["comp_cl"] = at_seconds(t0_ns, V["comp"], secs, -CL_LAG_BINS)
    S["beta"] = at_seconds(t0_ns, beta100, secs)
    S["cl"] = 1e4 * np.log(O["chainlink"]["value"])
    return S


def minute_means(x: np.ndarray) -> np.ndarray:
    """Mean per whole minute (NaN unless ≥ 50 of its 60 seconds exist). Why: the gaps compare venues that
    are up to a second apart in timing; a minute average removes that and keeps the slow currency level."""
    n = len(x) // 60
    m = x[: n * 60].reshape(n, 60)
    ok = np.isfinite(m).sum(1) >= 50
    out = np.full(n, np.nan)
    out[ok] = np.nanmean(m[ok], axis=1)
    return out


# ---- 1. β itself --------------------------------------------------------------------------------


def beta_levels(secs: np.ndarray, beta: np.ndarray) -> pl.DataFrame:
    day = secs // 86400
    rows = []
    for d in np.unique(day):
        b = beta[(day == d)]
        b = b[np.isfinite(b)]
        if len(b) < 3600:
            continue
        ch = np.r_[False, b[1:] != b[:-1]]
        rows.append({"day": str(np.datetime64(int(d), "D")), "seconds": len(b), "median_bp": round(float(np.median(b)), 2), "p05_bp": round(float(np.percentile(b, 5)), 2),
                     "p95_bp": round(float(np.percentile(b, 95)), 2), "min_bp": round(float(b.min()), 2), "max_bp": round(float(b.max()), 2),
                     "changes_per_hour": round(float(ch.sum()) / (len(b) / 3600), 1), "usdt_usd_median": round(float(np.exp(np.median(b) / 1e4)), 5)})
    return pl.DataFrame(rows)


def horizon_table(beta: np.ndarray, btc: np.ndarray) -> pl.DataFrame:
    """Size of β's moves vs BTC's (Binance perp) over the same horizons: std and the 99th percentile of
    |change|, and β's share of BTC's std. The decision rule reads the 1–60 s rows."""
    rows = []
    for h in HORIZONS_S:
        db, dp = beta[h:] - beta[:-h], btc[h:] - btc[:-h]
        ok = np.isfinite(db) & np.isfinite(dp)
        db, dp = db[ok], dp[ok]
        rows.append({"horizon_s": h, "n": int(ok.sum()), "beta_std_bp": round(float(db.std()), 3), "btc_std_bp": round(float(dp.std()), 2),
                     "beta_share_of_btc_std": round(float(db.std() / dp.std()), 4), "beta_p99_abs_bp": round(float(np.percentile(np.abs(db), 99)), 3),
                     "beta_max_abs_bp": round(float(np.abs(db).max()), 3), "share_beta_moved": round(float(np.mean(db != 0)), 3)})
    return pl.DataFrame(rows)


# ---- 2. the gaps --------------------------------------------------------------------------------


def _ols(x: np.ndarray, y: np.ndarray) -> tuple[float, float, float, int]:
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) < 30:
        return np.nan, np.nan, np.nan, len(x)
    A = np.column_stack([np.ones(len(x)), x])
    b, *_ = np.linalg.lstsq(A, y, rcond=None)
    r2 = 1 - ((y - A @ b) ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return float(b[0]), float(b[1]), float(r2), len(x)


def gap_table(S: dict[str, np.ndarray]) -> tuple[pl.DataFrame, dict]:
    """Per gap: its median level, the median currency part −β and the premium left after it, and the
    regression of the gap on β in 1-minute levels and in 15-minute changes (slope −1 = moves one for
    one with the currency; R² = share of its variation the currency explains).
        USDT venue − Coinbase USD  = −β + premium_venue
        composite − Chainlink      = −β + premium_comp + (Chainlink's own deviation)"""
    m = {k: minute_means(v) for k, v in S.items()}
    gaps = {**{f"{v} − cb": m[v] - m["cb"] for v in USDT_VENUES}, "comp − chainlink": m["comp_cl"] - m["cl"], "cb − chainlink": m["cb"] - m["cl"]}
    rows, series = [], {}
    for name, g in gaps.items():
        usd_only = name == "cb − chainlink"  # both in USD: β should not matter
        prem = g if usd_only else g + m["beta"]
        a, s1, r1, n1 = _ols(m["beta"], g)
        d15 = lambda x: x[15:] - x[:-15]  # noqa: E731
        _, s15, r15, n15 = _ols(d15(m["beta"]), d15(g))
        rows.append({"gap": name, "minutes": n1, "median_bp": round(float(np.nanmedian(g)), 2), "currency_part_bp": None if usd_only else round(float(np.nanmedian(-m["beta"])), 2),
                     "premium_bp": round(float(np.nanmedian(prem)), 2), "premium_p05_bp": round(float(np.nanpercentile(prem, 5)), 2), "premium_p95_bp": round(float(np.nanpercentile(prem, 95)), 2),
                     "slope_on_beta_levels": round(s1, 3), "r2_levels": round(r1, 3), "slope_on_beta_15min_changes": round(s15, 3), "r2_15min_changes": round(r15, 3)})
        series[name] = g
    series["beta"] = m["beta"]
    return pl.DataFrame(rows), series


def within_window(secs: np.ndarray, beta: np.ndarray, sigma2: np.ndarray) -> pl.DataFrame:
    """How much β moves inside a 15-minute window (start → end), next to the settlement's own uncertainty
    at the window start, σ√(900 s). If the first is a small fraction of the second, a level fixed at the
    window start is enough."""
    t0 = int(secs[0])
    rows = []
    for st in range(int((secs[0] // WIN_S + 1) * WIN_S), int(secs[-1]) - WIN_S, WIN_S):
        i0, i1 = st - t0, st + WIN_S - t0
        if np.isfinite(beta[i0]) and np.isfinite(beta[i1]) and np.isfinite(sigma2[i0]):
            rows.append({"start": st, "beta_change_bp": beta[i1] - beta[i0], "sd_15min_bp": float(np.sqrt(sigma2[i0] * WIN_S))})
    W = pl.DataFrame(rows)
    a = W["beta_change_bp"].abs()
    return pl.DataFrame([{"windows": W.height, "median_abs_beta_change_bp": round(float(a.median()), 3), "p95_abs_beta_change_bp": round(float(a.quantile(0.95)), 3),
                          "max_abs_beta_change_bp": round(float(a.max()), 3), "median_settlement_sd_bp": round(float(W["sd_15min_bp"].median()), 1),
                          "p95_ratio_change_to_sd": round(float((a / W["sd_15min_bp"]).quantile(0.95)), 4)}])


# ---- 3. the decision test: rebuild the settlement from the venues -------------------------------


def trailing_median(x: np.ndarray, window_s: int = 900, min_s: int = 300) -> np.ndarray:
    """Median of the previous `window_s` seconds, excluding the current one (known at s)."""
    return pl.Series(x).rolling_median(window_size=window_s, min_samples=min_s).shift(1).to_numpy()


def conversions(S: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """The venue composite moved to Chainlink's USD level four ways (all log bp, all lagged 0.57 s):
      none        the USDT composite as is
      slow_level  minus the trailing 15-min median of (composite − Chainlink)   [S2's method]
      live_beta   plus β live, minus the trailing 15-min median of what remains  [currency live, premium slow]
      live_beta_60s_median  the same with β smoothed by a trailing 60 s median (drops thin-book blips)
      coinbase    minus the trailing 15-min median of (composite − Coinbase), minus the trailing median of
                  (Coinbase − Chainlink) over 1 h  [USD anchor from an exchange; Chainlink only for its small offset]"""
    c, cl, b, cb = S["comp_cl"], S["cl"], S["beta"], S["cb"]
    out = {"none": c.copy(), "slow_level": c - trailing_median(c - cl)}
    rest = c + b - cl
    out["live_beta"] = c + b - trailing_median(rest)
    # Why a smoothed variant: the USDT-USD book is thin; on 11-15 two prints jumped 2.5 and 5.8 bp for 2–4 s
    # (05:51, 12:08). Raw β would pass those into the nowcast as fake BTC moves; a 60 s trailing median of β
    # keeps the currency level and drops the blips
    bs = trailing_median(b, 60, 30)
    out["live_beta_60s_median"] = c + bs - trailing_median(c + bs - cl)
    out["coinbase"] = c - trailing_median(c - cb) - trailing_median(cb - cl, 3600, 900)
    return out


def rebuild_test(secs: np.ndarray, S: dict, conv: dict, W: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """For each conversion: (a) 1 s tracking of Chainlink, |converted composite − Chainlink| (median, p95);
    (b) the S2 settlement rebuild, mean of the converted composite over [T−62, T−3] vs finalPrice."""
    t0 = int(secs[0])
    track, reb = [], []
    for name, x in conv.items():
        e = x - S["cl"]
        ok = np.isfinite(e)
        track.append({"conversion": name, "seconds": int(ok.sum()), "median_abs_bp": round(float(np.median(np.abs(e[ok]))), 3), "p95_abs_bp": round(float(np.percentile(np.abs(e[ok]), 95)), 3),
                      "mean_bp": round(float(e[ok].mean()), 3)})
        tw = window_means(np.exp(x / 1e4), 3)
        errs = []
        for r in W.filter(pl.col("final").is_not_null()).iter_rows(named=True):
            i = r["end"] - t0
            if 0 <= i < len(tw) and np.isfinite(tw[i]):
                errs.append(1e4 * np.log(tw[i] / r["final"]))
        a = np.abs(np.array(errs))
        reb.append({"conversion": name, "windows": len(errs), "median_abs_bp": round(float(np.median(a)), 3), "p95_abs_bp": round(float(np.percentile(a, 95)), 3),
                    "max_abs_bp": round(float(a.max()), 3), "within_0.5bp_pct": round(100 * float((a < 0.5).mean()), 1), "mean_bp": round(float(np.mean(errs)), 3)})
    return pl.DataFrame(track), pl.DataFrame(reb)


# ---- plots --------------------------------------------------------------------------------------


def plot_levels(secs: np.ndarray, series: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    n = len(series["beta"])
    tm = (secs[0] // 60 * 60 + 60 * np.arange(n)).astype("datetime64[s]")
    fig, ax = plt.subplots(2, 1, figsize=(13, 7.5), sharex=True)
    a = ax[0]
    a.plot(tm, -series["beta"], color="#2ca02c", lw=1.6, label="−β: what USDT/USD adds to a USDT price (Coinbase USDT-USD)")
    a.plot(tm, series["bn_spot − cb"], color="#ff7f0e", lw=1, alpha=0.8, label="Binance spot − Coinbase BTC-USD")
    a.plot(tm, series["bn_perp − cb"], color="#d62728", lw=1, alpha=0.8, label="Binance perp − Coinbase BTC-USD")
    a.plot(tm, series["comp − chainlink"], color="#000000", lw=1, alpha=0.8, label="composite − Chainlink")
    a.axhline(0, color="grey", lw=0.5)
    a.set_ylabel("bp (1-minute means)")
    a.set_title("USDT venues read above USD by the USDT/USD rate: the gaps follow −β", fontsize=10.5)
    a.legend(fontsize=8, ncol=2)
    b = ax[1]
    b.plot(tm, series["bn_perp − cb"] + series["beta"], color="#d62728", lw=1, label="Binance perp premium (gap + β)")
    b.plot(tm, series["bn_spot − cb"] + series["beta"], color="#ff7f0e", lw=1, label="Binance spot premium (gap + β)")
    b.plot(tm, series["comp − chainlink"] + series["beta"], color="#000000", lw=1, label="composite − Chainlink, currency removed")
    b.plot(tm, series["cb − chainlink"], color="#9467bd", lw=1, label="Coinbase − Chainlink (both USD)")
    b.axhline(0, color="grey", lw=0.5)
    b.set_ylabel("bp left after the currency")
    b.set_title("What is left once the currency is taken out: the perp premium and venue offsets", fontsize=10.5)
    b.legend(fontsize=8, ncol=2)
    b.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d %H:%M"))
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out / "currency_gaps.png", dpi=130)
    plt.close(fig)


def plot_horizons(ht: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 5))
    x = ht["horizon_s"].to_numpy()
    ax.loglog(x, ht["btc_std_bp"], "o-", color="#d62728", label="BTC (Binance perp): std of the move")
    ax.loglog(x, ht["beta_std_bp"], "s-", color="#2ca02c", label="USDT/USD (β): std of the move")
    p99 = ht["beta_p99_abs_bp"].to_numpy()
    # Why mask zeros: at 1 s β moves in under 1 % of seconds, so its 99th percentile is exactly 0, which a
    # log axis cannot draw (it would plunge off the chart)
    ax.loglog(x[p99 > 0], p99[p99 > 0], "s:", color="#2ca02c", alpha=0.6, label="USDT/USD: 99th percentile |move| (0 at 1 s)")
    for xi, s in zip(x, ht["beta_share_of_btc_std"]):
        ax.annotate(f"{100 * s:.1f} %", (xi, float(ht.filter(pl.col("horizon_s") == xi)["beta_std_bp"][0])), textcoords="offset points", xytext=(4, -12), fontsize=8, color="#2ca02c")
    ax.set_xlabel("horizon, s (log)")
    ax.set_ylabel("bp (log)")
    ax.set_title("How fast the currency moves next to BTC (labels: β's std as % of BTC's)", fontsize=10.5)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "currency_horizons.png", dpi=130)
    plt.close(fig)


# ---- run ----------------------------------------------------------------------------------------


def run(root: Path, days: list[str], out: Path) -> Path:
    from .s2_settlement import trailing_sigma2

    out.mkdir(parents=True, exist_ok=True)
    secs, O = load_oracles(root, days)
    t0_ns, V = composite_100ms(root, days)
    beta100 = usdt_series(root, days, t0_ns, len(V["comp"]))
    S = per_second(secs, t0_ns, V, beta100, O)
    md = [f"# S3 tables — {', '.join(days)} (venue clocks, D-046)", ""]
    lv = beta_levels(secs, S["beta"])
    md += ["## β = 10⁴·ln(USDT/USD) from Coinbase USDT-USD, per day", _md(lv),
           "A USDT price reads high by −β: with USDT at 0.9993 USD, BTC/USDT is 7 bp above BTC/USD."]
    ht = horizon_table(S["beta"], S["bn_perp"])
    md += ["## How far β moves vs BTC over the same horizon", _md(ht)]
    gt, series = gap_table(S)
    md += ["## The gaps (1-minute means): level, currency part, premium; regression on β", _md(gt),
           "slope −1 with high R² = the gap moves one for one with the currency; premium = gap + β (what is left)."]
    s2 = trailing_sigma2(secs, S["cl"])
    wt = within_window(secs, S["beta"], s2)
    md += ["## β inside a 15-minute window vs the settlement's uncertainty at the window start", _md(wt)]
    W = resolved_windows(secs, Path("research/s2/windows.parquet"))
    conv = conversions(S)
    tr, rb = rebuild_test(secs, S, conv, W)
    md += ["## Tracking Chainlink each second with the converted composite (lagged 0.57 s)", _md(tr),
           "## Rebuilding finalPrice from the venues under each conversion (mean over [T−62, T−3])", _md(rb)]
    plot_levels(secs, series, out)
    plot_horizons(ht, out)
    (out / "tables.md").write_text("\n".join(md))
    for name, df in (("beta_levels", lv), ("beta_horizons", ht), ("gaps", gt), ("within_window", wt), ("tracking", tr), ("rebuild", rb)):
        df.write_csv(out / f"{name}.csv")
    json.dump({"days": days, "windows": W.height}, (out / "headline.json").open("w"))
    return out / "tables.md"
