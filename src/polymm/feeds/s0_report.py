"""S0 report (D-044): what the 100 ms grid, the clean windows and the staleness tables say.

    polymm-feeds s0 --days 2026-11-13,2026-11-14 [--out research/s0] [--example 2026-11-14T14:30:00]

Reads the local tables (data/feeds/tables/{grid_100ms, feeds_staleness, feeds_clean_windows,
feeds_reconnects}) and writes PNGs + `tables.md` (every number of the research note) to --out.
Why a report module and not a notebook: the same numbers are recomputed on every new day by
one command, and the note quotes them by name.
"""
from __future__ import annotations

import io
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import polars as pl

from .grid import COLS, NS, REF_COLS, REFS, RULES, SOURCES, STEP_NS

log = logging.getLogger(__name__)

LABEL = {"bn_perp": "Binance perp", "bn_spot": "Binance spot", "okx": "OKX perp", "bybit": "Bybit perp", "cb": "Coinbase BTC-USD", "hl": "Hyperliquid",
         "chainlink": "Chainlink (PolyBolt)", "pyth": "Pyth (PolyBolt)", "twap60": "TWAP60 (PolyBolt)", "rtds_chainlink": "Chainlink (RTDS)", "pm": "Polymarket 15m Up"}
COLOR = {"bn_perp": "#d62728", "bn_spot": "#ff7f0e", "okx": "#1f77b4", "bybit": "#17becf", "cb": "#2ca02c", "hl": "#9467bd",
         "chainlink": "#000000", "pyth": "#8c564b", "twap60": "#7f7f7f", "rtds_chainlink": "#bcbd22", "pm": "#e377c2"}
PRICE = {**{s: f"{s}_micro" for s in SOURCES}, **{r: f"{r}_px" for r in REFS}}
VENUE_SET = ["bn_perp", "bn_spot", "okx", "bybit", "cb", "chainlink"]  # the proposed first venue set (checkpoint)


def _t(day: str) -> int:
    return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()) * NS


def grid_files(root: Path, day: str) -> list[Path]:
    return sorted((root / "feeds" / "tables" / "grid_100ms" / f"dt={day}").rglob("*.parquet"))


def read_day(root: Path, day: str, cols: list[str]) -> pl.DataFrame:
    f = grid_files(root, day)
    return pl.scan_parquet(f).select(["t"] + cols).collect() if f else pl.DataFrame()


def read_table(root: Path, table: str, days: list[str]) -> pl.DataFrame:
    fs = [p for d in days for p in (root / "feeds" / "tables" / table / f"dt={d}").rglob("*.parquet")]
    return pl.read_parquet(fs) if fs else pl.DataFrame()


# ---- 1. coverage and clean windows ----------------------------------------------------------------


def coverage(ws: pl.DataFrame, days: list[str]) -> pl.DataFrame:
    """Per source × day: hours with data, % of time clean, closed seconds by reason."""
    rows = []
    for d in days:
        t0, t1 = _t(d), _t(d) + 86400 * NS
        w = ws.filter((pl.col("t0") < t1) & (pl.col("t1") > t0)).with_columns(
            (pl.min_horizontal(pl.col("t1"), pl.lit(t1)) - pl.max_horizontal(pl.col("t0"), pl.lit(t0))).alias("len"))
        for src in w["source"].unique().sort().to_list():
            x = w.filter(pl.col("source") == src)
            span = float(x["len"].sum()) / NS
            nodata = float(x.filter(pl.col("reason") == "no_data")["len"].sum()) / NS
            have = span - nodata
            clean = float(x.filter(pl.col("clean"))["len"].sum()) / NS
            by = {r: float(x.filter(pl.col("reason") == r)["len"].sum()) / NS for r in ("reconnect", "silence", "seq", "stale", "short")}
            cnt = {f"n_{r}": int(x.filter(pl.col("reason") == r).height) for r in ("reconnect", "silence", "seq", "stale")}
            rows.append({"day": d, "source": src, "hours_with_data": round(have / 3600, 2), "clean_pct": round(100 * clean / have, 2) if have else None,
                         "n_clean_windows": int(x.filter(pl.col("clean")).height),
                         "longest_clean_min": round(float(x.filter(pl.col("clean"))["len"].max() or 0) / NS / 60, 1),
                         **{f"s_{k}": round(v, 1) for k, v in by.items()}, **cnt})
    return pl.DataFrame(rows)


def intersection(ws: pl.DataFrame, sources: list[str], days: list[str]) -> pl.DataFrame:
    """Seconds where every source in `sources` is clean, per day, and the longest such stretch."""
    rows = []
    for d in days:
        t0, t1 = _t(d), _t(d) + 86400 * NS
        secs = np.ones(86400, dtype=bool)
        have = np.zeros(86400, dtype=bool)
        for src in sources:
            x = ws.filter((pl.col("source") == src) & (pl.col("t0") < t1) & (pl.col("t1") > t0))
            ok = np.zeros(86400, dtype=bool)
            for r in x.iter_rows(named=True):
                a, b = max(r["t0"], t0), min(r["t1"], t1)
                if r["reason"] != "no_data":
                    have[(a - t0) // NS:(b - t0 + NS - 1) // NS] = True
                if r["clean"]:
                    ok[(a - t0) // NS:(b - t0) // NS] = True
            secs &= ok
        runs = np.diff(np.concatenate([[0], secs.astype(int), [0]]))
        starts, ends = np.where(runs == 1)[0], np.where(runs == -1)[0]
        lens = ends - starts
        rows.append({"day": d, "sources": "+".join(sources), "recorded_h": round(have.sum() / 3600, 2), "all_clean_h": round(secs.sum() / 3600, 2),
                     "all_clean_pct_of_recorded": round(100 * secs.sum() / max(have.sum(), 1), 1), "n_stretches": int(len(lens)),
                     "longest_min": round(float(lens.max()) / 60, 1) if len(lens) else 0.0,
                     "stretches_ge_15min": int((lens >= 900).sum())})
    return pl.DataFrame(rows)


def plot_coverage(ws: pl.DataFrame, days: list[str], out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    srcs = [s for s in SOURCES + REFS if s in ws["source"].unique().to_list()]
    fig, axes = plt.subplots(len(days), 1, figsize=(13, 0.42 * len(srcs) * len(days) + 1.2 * len(days)), squeeze=False)
    colors = {"clean": "#2ca02c", "reconnect": "#d62728", "silence": "#ff7f0e", "seq": "#9467bd", "stale": "#1f77b4", "no_data": "#dddddd", "short": "#999999"}
    for ax, d in zip(axes[:, 0], days):
        t0 = _t(d)
        for i, src in enumerate(srcs):
            x = ws.filter((pl.col("source") == src) & (pl.col("t0") < t0 + 86400 * NS) & (pl.col("t1") > t0))
            for r in x.iter_rows(named=True):
                a = (max(r["t0"], t0) - t0) / NS / 3600
                b = (min(r["t1"], t0 + 86400 * NS) - t0) / NS / 3600
                key = "clean" if r["clean"] else r["reason"].split("+")[0]
                ax.barh(i, max(b - a, 0.004), left=a, height=0.7, color=colors.get(key, "#333"), linewidth=0)
        ax.set_yticks(range(len(srcs))); ax.set_yticklabels([LABEL[s] for s in srcs], fontsize=8)
        ax.set_xlim(0, 24); ax.set_xlabel("UTC hour"); ax.set_title(f"{d}: clean windows per source (green = usable)", fontsize=10)
        ax.invert_yaxis()
    axes[0, 0].legend(handles=[Patch(color=c, label=k) for k, c in colors.items()], fontsize=7, ncol=7, loc="upper right")
    fig.tight_layout(); fig.savefig(out / "coverage.png", dpi=130); plt.close(fig)


# ---- 2. staleness ---------------------------------------------------------------------------------


def staleness_pooled(st: pl.DataFrame) -> pl.DataFrame:
    """n-weighted p50, worst-hour p99, pooled negative share per source (over all days)."""
    return (st.group_by("source").agg(pl.col("n").sum().alias("n"), ((pl.col("p50") * pl.col("n")).sum() / pl.col("n").sum()).alias("p50_ms"),
                                       ((pl.col("p95") * pl.col("n")).sum() / pl.col("n").sum()).alias("p95_ms"), pl.col("p99").max().alias("p99_worst_hour_ms"),
                                       pl.col("p01").min().alias("p01_min_hour_ms"), pl.col("min").min().alias("min_ms"), pl.col("max").max().alias("max_ms"),
                                       ((pl.col("neg_share") * pl.col("n")).sum() / pl.col("n").sum()).alias("neg_share"), pl.col("hour").n_unique().alias("hours"))
            .sort("p50_ms").with_columns(pl.col("p50_ms", "p95_ms", "p99_worst_hour_ms", "p01_min_hour_ms", "min_ms", "max_ms").round(1), pl.col("neg_share").round(4)))


def plot_staleness(st: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    srcs = [s for s in SOURCES + REFS if s in st["source"].unique().to_list()]
    # hour-of-day shape: p50 and p99 per source, days overlaid as thin lines, mean as thick
    fig, axes = plt.subplots(2, 1, figsize=(11, 8), sharex=True)
    for ax, q in zip(axes, ("p50", "p99")):
        for s in srcs:
            x = st.filter(pl.col("source") == s)
            for d in x["day"].unique().sort().to_list():
                y = x.filter(pl.col("day") == d).sort("hour")
                ax.plot(y["hour"], y[q], color=COLOR[s], alpha=0.35, lw=0.8)
            m = x.group_by("hour").agg(pl.col(q).mean()).sort("hour")
            ax.plot(m["hour"], m[q], color=COLOR[s], lw=2, label=LABEL[s])
        ax.set_yscale("log"); ax.set_ylabel(f"{q} staleness, ms (log)"); ax.grid(alpha=0.3, which="both")
    axes[0].set_title("Staleness = our receive stamp − venue stamp, by UTC hour (thin: each day, thick: mean)")
    axes[1].set_xlabel("UTC hour"); axes[0].legend(fontsize=7, ncol=3); axes[1].set_xticks(range(0, 24, 2))
    fig.tight_layout(); fig.savefig(out / "staleness_hourly.png", dpi=130); plt.close(fig)
    # quantile ladder per source (pooled over hours by n-weight)
    fig, ax = plt.subplots(figsize=(10, 4.5))
    qs = ["p01", "p05", "p25", "p50", "p75", "p95", "p99"]
    pooled = st.group_by("source").agg([((pl.col(q) * pl.col("n")).sum() / pl.col("n").sum()).alias(q) for q in qs])
    for i, s in enumerate(srcs):
        r = pooled.filter(pl.col("source") == s)
        if r.height:
            ax.plot(range(len(qs)), [r[q][0] for q in qs], marker="o", color=COLOR[s], label=LABEL[s])
    ax.set_xticks(range(len(qs))); ax.set_xticklabels(qs); ax.set_yscale("log"); ax.set_ylabel("ms (log)"); ax.grid(alpha=0.3, which="both")
    ax.set_title("Staleness quantiles per source (pooled over hours)"); ax.legend(fontsize=7, ncol=2)
    fig.tight_layout(); fig.savefig(out / "staleness_quantiles.png", dpi=130); plt.close(fig)


# ---- 3. on the grid: age, gaps, anomalies, lead–lag teaser ----------------------------------------


def _clean_mask(ws: pl.DataFrame, srcs: list[str], t: pl.Series) -> pl.Series:
    """True where every source in srcs is clean at grid time t (sorted)."""
    ok = np.ones(t.len(), dtype=bool)
    tv = t.to_numpy()
    for s in srcs:
        m = np.zeros(t.len(), dtype=bool)
        for r in ws.filter((pl.col("source") == s) & pl.col("clean")).iter_rows(named=True):
            a, b = np.searchsorted(tv, r["t0"], side="left"), np.searchsorted(tv, r["t1"], side="left")
            m[a:b] = True
        ok &= m
    return pl.Series(ok)


def age_table(root: Path, ws: pl.DataFrame, days: list[str]) -> pl.DataFrame:
    """How old is each source's quote at a random clean grid point: p50/p90/p99 and P(age > 1 s)."""
    rows = []
    for d in days:
        g = read_day(root, d, [f"{s}_ts_recv" for s in SOURCES + REFS] + ["pm_ts_recv"])
        if not g.height:
            continue
        for s in SOURCES + REFS + ["pm"]:
            col = f"{s}_ts_recv"
            m = _clean_mask(ws, [s], g["t"]) if s != "pm" else pl.Series(np.ones(g.height, dtype=bool))
            a = g.filter(m & pl.col(col).is_not_null()).select(((pl.col("t") - pl.col(col)) / 1e6).alias("age"))["age"]
            if a.len():
                rows.append({"day": d, "source": s, "grid_pts": a.len(), "age_p50_ms": round(float(a.quantile(0.5)), 0), "age_p90_ms": round(float(a.quantile(0.9)), 0),
                             "age_p99_ms": round(float(a.quantile(0.99)), 0), "share_age_gt_1s": round(float((a > 1000).mean()), 4),
                             "share_age_gt_5s": round(float((a > 5000).mean()), 4), "null_share": round(float(g[col].null_count() / g.height), 4)})
    return pl.DataFrame(rows)


def gaps_table(root: Path, ws: pl.DataFrame, days: list[str]) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Each source's price against Binance perp's microprice, in bp, on clean grid points of both:
    mean, std, p01, p99; and 1-min means of a few gaps for the chart."""
    rows, series = [], []
    for d in days:
        cols = list(dict.fromkeys(list(PRICE.values()) + ["usdt_bid", "usdt_ask", "pm_mid"]))
        g = read_day(root, d, cols)
        if not g.height or g["bn_perp_micro"].null_count() == g.height:
            continue
        base = pl.col("bn_perp_micro")
        for s in SOURCES + REFS:
            if s == "bn_perp":
                continue
            m = _clean_mask(ws, ["bn_perp", s], g["t"])
            x = g.filter(m).select("t", ((pl.col(PRICE[s]) / base - 1) * 1e4).alias("bp"), ((pl.col("usdt_bid") + pl.col("usdt_ask")) / 2).alias("usdt")).drop_nulls(["bp"])
            if not x.height:
                continue
            bp = x["bp"]
            r = {"day": d, "source": s, "n": bp.len(), "mean_bp": round(float(bp.mean()), 2), "std_bp": round(float(bp.std()), 2),
                 "p01_bp": round(float(bp.quantile(0.01)), 2), "p99_bp": round(float(bp.quantile(0.99)), 2)}
            if s == "cb":  # Coinbase quotes USD; the others USDT: remove the USDT/USD basis
                adj = x.with_columns((pl.col("bp") - (pl.col("usdt") - 1) * 1e4).alias("adj")).drop_nulls(["adj"])["adj"]
                r["mean_bp_usdt_adjusted"] = round(float(adj.mean()), 2) if adj.len() else None
                r["usdt_usd_mean"] = round(float(x["usdt"].mean()), 5) if x["usdt"].null_count() < x.height else None
            rows.append(r)
            if s in ("cb", "okx", "chainlink", "pyth", "hl"):
                series.append(x.with_columns(pl.lit(s).alias("source"), pl.lit(d).alias("day"), (pl.col("t") // (60 * NS) * 60).alias("minute"))
                              .group_by("day", "source", "minute").agg(pl.col("bp").mean().alias("bp")))
    return pl.DataFrame(rows), (pl.concat(series) if series else pl.DataFrame())


def plot_gaps(series: pl.DataFrame, out: Path) -> None:
    if not series.height:
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    days = series["day"].unique().sort().to_list()
    fig, axes = plt.subplots(len(days), 1, figsize=(12, 3.2 * len(days)), squeeze=False, sharey=True)
    for ax, d in zip(axes[:, 0], days):
        t0 = _t(d) // NS
        for s in ("okx", "cb", "hl", "chainlink", "pyth"):
            x = series.filter((pl.col("day") == d) & (pl.col("source") == s)).sort("minute")
            if x.height:
                ax.plot((x["minute"] - t0) / 3600, x["bp"], lw=0.8, color=COLOR[s], label=LABEL[s])
        ax.axhline(0, color="k", lw=0.6); ax.set_xlim(0, 24); ax.set_ylabel("gap to Binance perp micro, bp"); ax.set_title(f"{d}: 1-minute mean gaps", fontsize=10)
        ax.grid(alpha=0.3)
    axes[0, 0].legend(fontsize=7, ncol=5); axes[-1, 0].set_xlabel("UTC hour")
    fig.tight_layout(); fig.savefig(out / "gaps_day.png", dpi=130); plt.close(fig)


def anomalies(root: Path, ws: pl.DataFrame, days: list[str]) -> pl.DataFrame:
    """Things that should not happen, counted on the grid inside the source's clean windows:
    crossed or locked books, non-positive sizes, 100 ms moves above 30 bp (on a fresh update),
    prices outside ±2 % of Binance perp, Polymarket one-sided books (bid 0 or ask 1: legal,
    counted, not an error) and crossed ones, Chainlink (PolyBolt) vs Chainlink (RTDS) disagreement
    beyond float noise."""
    rows = []
    for d in days:
        need = []
        for s in SOURCES:
            need += [f"{s}_bid", f"{s}_ask", f"{s}_bid_sz", f"{s}_ask_sz", f"{s}_ts_recv", f"{s}_micro"]
        for r in REFS:
            need += [f"{r}_px", f"{r}_ts_price", f"{r}_ts_recv"]
        need += ["pm_bid", "pm_ask", "win"]
        g0 = read_day(root, d, need)
        if not g0.height:
            continue
        for s in SOURCES:
            g = g0.filter(_clean_mask(ws, [s, "bn_perp"], g0["t"]))
            b, a, bs, as_ = (pl.col(f"{s}_{c}") for c in ("bid", "ask", "bid_sz", "ask_sz"))
            fresh = pl.col(f"{s}_ts_recv").diff() > 0  # a new update landed in this bin
            ret = (pl.col(f"{s}_micro") / pl.col(f"{s}_micro").shift(1) - 1).abs() * 1e4
            x = g.select(
                (b >= a).sum().alias("crossed_or_locked"), ((bs <= 0) | (as_ <= 0)).sum().alias("nonpos_size"),
                (fresh & (ret > 30)).sum().alias("jumps_gt_30bp_100ms"), (fresh & (ret > 100)).sum().alias("jumps_gt_100bp_100ms"),
                ((pl.col(f"{s}_micro") / pl.col("bn_perp_micro") - 1).abs() > 0.02).sum().alias("outside_2pct_of_perp"),
                pl.col(f"{s}_ts_recv").diff().filter(pl.col(f"{s}_ts_recv").diff() > 0).count().alias("bins_with_update"))
            rows.append({"day": d, "source": s, **x.row(0, named=True)})
        for r in REFS:
            g = g0.filter(_clean_mask(ws, [r, "bn_perp"], g0["t"]))
            fresh = pl.col(f"{r}_ts_recv").diff() > 0
            ret = (pl.col(f"{r}_px") / pl.col(f"{r}_px").shift(1) - 1).abs() * 1e4
            x = g.select((fresh & (ret > 30)).sum().alias("jumps_gt_30bp_100ms"), (fresh & (ret > 100)).sum().alias("jumps_gt_100bp_100ms"),
                         ((pl.col(f"{r}_px") / pl.col("bn_perp_micro") - 1).abs() > 0.02).sum().alias("outside_2pct_of_perp"),
                         fresh.sum().alias("bins_with_update"),
                         # ts_price going backwards: a replayed or reordered value
                         (pl.col(f"{r}_ts_price").diff() < 0).sum().alias("ts_price_backwards"))
            rows.append({"day": d, "source": r, **x.row(0, named=True)})
        g = g0
        pm = g.select((pl.col("pm_bid") >= pl.col("pm_ask")).sum().alias("crossed_or_locked"),
                      ((pl.col("pm_bid") <= 0) | (pl.col("pm_ask") >= 1)).sum().alias("one_sided_bins"),
                      pl.col("win").n_unique().alias("windows"), pl.col("win").filter(pl.col("pm_bid").is_not_null()).n_unique().alias("windows_with_quotes"))
        rows.append({"day": d, "source": "pm", **pm.row(0, named=True)})
        # the two Chainlink feeds: same ts_price → same value (beyond float noise)?
        both = g.filter(pl.col("chainlink_ts_price").is_not_null() & pl.col("rtds_chainlink_ts_price").is_not_null() & (pl.col("chainlink_ts_price") == pl.col("rtds_chainlink_ts_price")))
        if both.height:
            rows.append({"day": d, "source": "chainlink_vs_rtds", "bins_same_ts_price": both.height,
                         "value_differs": int(((both["chainlink_px"] - both["rtds_chainlink_px"]).abs() > 1e-6).sum()),
                         "rtds_minus_polybolt_recv_ms_p50": round(float(((both["rtds_chainlink_ts_recv"] - both["chainlink_ts_recv"]) / 1e6).quantile(0.5)), 0)})
    return pl.DataFrame(rows, infer_schema_length=None)


def _venue_series(g: pl.DataFrame, ws: pl.DataFrame, s: str, bins: np.ndarray, max_fill: int = 50, price: str | None = None) -> np.ndarray:
    """Log price of one source on a VENUE-time 100 ms clock: bin b holds the last update the venue
    stamped at or before b, whatever time it reached us.

    Why rebuild from the grid's stamps: the grid keeps each update's venue stamp, so taking the rows
    where that stamp changes recovers the updates (minus ones superseded inside the same 100 ms
    receive bin, whose stamps are within ~100 ms too). Refs use ts_price (the oracle second), which
    is the time the value is FOR. Fill stops after `max_fill` bins and at unclean updates, so a
    feed outage is a gap, not a flat line. `price` picks another column than the microprice (S1 uses mid)."""
    tv = g[f"{s}_ts_price" if s in REFS else f"{s}_ts_venue"].to_numpy()
    px = g[price or PRICE[s]].cast(pl.Float64).to_numpy()
    clean = _clean_mask(ws, [s], g["t"]).to_numpy()
    return series_on_venue_clock(tv, np.log(np.where(px > 0, px, np.nan)), clean, bins, max_fill)


def series_on_venue_clock(tv: np.ndarray, val: np.ndarray, clean: np.ndarray, bins: np.ndarray, max_fill: int) -> np.ndarray:
    """Core of `_venue_series`: stamps `tv` (ns, one per grid row, repeated while the quote stands),
    values `val` and a clean flag per row → the value known at each venue-time bin, forward-filled
    at most `max_fill` bins and only from clean updates."""
    new = np.r_[True, tv[1:] != tv[:-1]] & (tv > 0) & np.isfinite(val)
    if not new.any():
        return np.full(len(bins), np.nan)
    tv, lp, cl = tv[new].astype(np.int64), val[new], clean[new]
    vb = -(-tv // STEP_NS) * STEP_NS  # ceil to the bin edge: the update is known "at" that bin
    order = np.argsort(vb, kind="stable")
    vb, lp, cl = vb[order], lp[order], cl[order]
    last = np.r_[vb[1:] != vb[:-1], True]  # last update per bin
    vb, lp, cl = vb[last], lp[last], cl[last]
    idx = np.searchsorted(bins, vb)
    keep = (idx < len(bins)) & (bins[np.minimum(idx, len(bins) - 1)] == vb)
    out = np.full(len(bins), np.nan)
    src = np.full(len(bins), -1)
    src[idx[keep]] = np.arange(len(vb))[keep]
    # forward fill with a limit, carrying the clean flag of the update that filled the bin
    pos = np.where(src >= 0, np.arange(len(bins)), -1)
    pos = np.maximum.accumulate(pos)
    has = pos >= 0
    j = src[np.where(has, pos, 0)]
    ok = has & (np.arange(len(bins)) - pos <= max_fill) & (j >= 0)
    ok[ok] &= cl[j[ok]]
    out[ok] = lp[j[ok]]
    return out


def _xcorr(base: np.ndarray, y: np.ndarray, max_lag: int) -> dict[int, float]:
    """Correlation of 100 ms returns at lags −max_lag..max_lag (k > 0: y moves k bins after base)."""
    rb, ry = np.diff(base), np.diff(y)
    cs = {}
    for k in range(-max_lag, max_lag + 1):
        a, b = (rb[: len(rb) - k], ry[k:]) if k >= 0 else (rb[-k:], ry[: len(ry) + k])
        o = np.isfinite(a) & np.isfinite(b)
        if o.sum() >= 1000:
            cs[k] = float(np.corrcoef(a[o], b[o])[0, 1])
    return cs


def leadlag_clocks(root: Path, ws: pl.DataFrame, days: list[str], max_lag: int = 50) -> pl.DataFrame:
    """The lead–lag teaser on both clocks, side by side, ±5 s.

    receive: every source on our 100 ms receive grid (what we knew when; includes our delivery delay).
    venue:   every source on its own stamp (who moved first at the source; the economics).
    The difference between the two best lags is, to first order, the difference in delivery delay."""
    srcs = [s for s in SOURCES + REFS if s not in ("bn_perp", "twap60")]
    cols = list(dict.fromkeys([c for s in ["bn_perp"] + srcs for c in (PRICE[s], f"{s}_ts_price" if s in REFS else f"{s}_ts_venue")]))
    rows = []
    for d in days:
        g = read_day(root, d, cols)
        if g.height < 10_000:
            continue
        t = g["t"].to_numpy()
        bins = np.arange(t[0], t[-1] + STEP_NS, STEP_NS)
        # receive clock: the grid itself, NaN outside each source's own clean windows
        def recv(s):
            v = g[PRICE[s]].cast(pl.Float64).to_numpy().copy()
            v[~_clean_mask(ws, [s], g["t"]).to_numpy() | ~(v > 0)] = np.nan
            full = np.full(len(bins), np.nan)
            full[np.searchsorted(bins, t)] = np.log(v)
            return full
        rb, vb_ = recv("bn_perp"), _venue_series(g, ws, "bn_perp", bins)
        for s in srcs:
            for clock, base, y in (("receive", rb, recv(s)), ("venue", vb_, _venue_series(g, ws, s, bins))):
                cs = _xcorr(base, y, max_lag)
                if not cs:
                    continue
                k = max(cs, key=cs.get)
                rows.append({"day": d, "source": s, "clock": clock, "best_lag_ms": k * 100, "corr_at_best": round(cs[k], 3),
                             "corr_at_0": round(cs.get(0, float("nan")), 3), "at_window_edge": abs(k) == max_lag,
                             "sum_corr_lag_gt0": round(sum(v for kk, v in cs.items() if kk > 0), 3),
                             "sum_corr_lag_lt0": round(sum(v for kk, v in cs.items() if kk < 0), 3)})
    return pl.DataFrame(rows)


# ---- 4. examples ----------------------------------------------------------------------------------


def plot_example(root: Path, when: str, out: Path, span_s: float = 10.0) -> dict:
    """All sources for `span_s` seconds from `when` (ISO UTC), in bp relative to Binance perp's
    micro at the start: the picture of lead, lag, tick size and the oracle stairs."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    t0 = int(datetime.fromisoformat(when).replace(tzinfo=timezone.utc).timestamp() * NS)
    day = datetime.fromtimestamp(t0 / NS, tz=timezone.utc).strftime("%Y-%m-%d")
    cols = list(dict.fromkeys(list(PRICE.values()) + [f"{s}_bid" for s in SOURCES] + [f"{s}_ask" for s in SOURCES] + [f"{s}_ts_recv" for s in SOURCES + REFS] + ["pm_bid", "pm_ask", "pm_mid"]))
    g = pl.scan_parquet(grid_files(root, day)).select(["t"] + cols).filter((pl.col("t") >= t0) & (pl.col("t") < t0 + int(span_s * NS))).collect()
    if not g.height:
        return {}
    ref = float(g["bn_perp_micro"][0])
    x = (g["t"] - t0).to_numpy() / NS
    fig, axes = plt.subplots(2, 1, figsize=(12, 8), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    ax = axes[0]
    for s in SOURCES + REFS:
        y = (g[PRICE[s]].to_numpy() / ref - 1) * 1e4
        ax.step(x, y, where="post", color=COLOR[s], lw=1.6 if s == "bn_perp" else 1.0, label=LABEL[s], alpha=0.95 if s in VENUE_SET else 0.6)
    bid = (g["bn_perp_bid"].to_numpy() / ref - 1) * 1e4
    ask = (g["bn_perp_ask"].to_numpy() / ref - 1) * 1e4
    ax.fill_between(x, bid, ask, step="post", color=COLOR["bn_perp"], alpha=0.08, label="Binance perp bid–ask")
    ax.set_ylabel("bp vs Binance perp micro at t=0"); ax.grid(alpha=0.3); ax.legend(fontsize=7, ncol=4)
    ax.set_title(f"{when}Z: every source on the 100 ms grid ({span_s:.0f} s)")
    ax2 = axes[1]
    pm = g.select("t", "pm_bid", "pm_ask", "pm_mid")
    ax2.step(x, pm["pm_bid"].to_numpy(), where="post", color=COLOR["pm"], lw=1, label="Polymarket 15m Up bid")
    ax2.step(x, pm["pm_ask"].to_numpy(), where="post", color=COLOR["pm"], lw=1, ls="--", label="ask")
    ax2.set_ylabel("Polymarket Up price"); ax2.set_xlabel("seconds"); ax2.grid(alpha=0.3); ax2.legend(fontsize=7)
    fig.tight_layout(); fig.savefig(out / "example_10s.png", dpi=130); plt.close(fig)
    # the same rows as text: first 2 s, a few sources
    show = ["t", "bn_perp_bid", "bn_perp_ask", "bn_perp_micro", "bn_perp_ts_recv", "okx_micro", "okx_ts_recv", "cb_micro", "chainlink_px", "chainlink_ts_recv", "pm_bid", "pm_ask"]
    head = g.select(show).head(20).with_columns([((pl.col("t") - t0) / NS).alias("sec")]
                                                 + [((pl.col("t") - pl.col(c)) / 1e6).round(0).alias(c.replace("_ts_recv", "_age_ms")) for c in show if c.endswith("_ts_recv")])
    head = head.select(["sec", "bn_perp_bid", "bn_perp_ask", "bn_perp_micro", "bn_perp_age_ms", "okx_micro", "okx_age_ms", "cb_micro", "chainlink_px", "chainlink_age_ms", "pm_bid", "pm_ask"])
    return {"ref": ref, "rows": head}


def busiest_10s(root: Path, day: str) -> str:
    """The 10 s window with the largest |move| of Binance perp's micro on `day` (ISO start)."""
    g = read_day(root, day, ["bn_perp_micro"]).with_columns((pl.col("t") // (10 * NS)).alias("w"))
    x = g.group_by("w").agg(((pl.col("bn_perp_micro").max() / pl.col("bn_perp_micro").min() - 1) * 1e4).alias("range_bp")).sort("range_bp", descending=True)
    w = int(x["w"][0])
    return datetime.fromtimestamp(w * 10, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def raw_to_grid_example(root: Path, when: str, n_raw: int = 6) -> dict:
    """The same second three ways: raw frames (as received), parsed rows, grid rows."""
    import zstandard as zstd

    t0 = int(datetime.fromisoformat(when).replace(tzinfo=timezone.utc).timestamp() * NS)
    dt = datetime.fromtimestamp(t0 / NS, tz=timezone.utc)
    day, hour = dt.strftime("%Y-%m-%d"), dt.strftime("%H")
    out: dict = {}
    for feed in ("binance_perp_bbo", "okx", "polybolt"):
        d = root / "feeds" / "raw" / feed / f"dt={day}" / f"hour={hour}"
        lines = []
        for f in sorted(d.glob("*.jsonl.zst")) if d.exists() else []:
            with open(f, "rb") as fh, zstd.ZstdDecompressor().stream_reader(fh) as r:
                for line in io.TextIOWrapper(r, encoding="utf-8"):
                    ts = int(line.split("\t", 1)[0])
                    if ts >= t0 and len(lines) < n_raw:
                        lines.append(line.rstrip("\n")[:220])
                    if len(lines) >= n_raw:
                        break
            if len(lines) >= n_raw:
                break
        out[f"raw_{feed}"] = lines
    for table, src in (("binance_perp_bbo", "bn_perp"), ("okx_bbo", "okx"), ("poly_reference_price", "chainlink")):
        fs = sorted((root / "feeds" / "tables" / table / f"dt={day}" / f"hour={hour}").glob("*.parquet"))
        if fs:
            q = pl.scan_parquet(fs).filter((pl.col("ts_recv") >= t0) & (pl.col("ts_recv") < t0 + NS))
            if table == "poly_reference_price":
                q = q.filter(pl.col("source") == "chainlink")
            out[f"parsed_{table}"] = q.head(n_raw).collect()
    return out


# ---- driver ----------------------------------------------------------------------------------------


# ---- 7. price-move distribution: fat tails, signature plot, intraday vol ----------------------------

RET_SOURCES = ["bn_perp", "okx", "cb", "hl", "chainlink"]
HORIZONS_S = [0.1, 0.2, 0.5, 1, 2, 5, 10, 30, 60, 120, 300]


def _logp_day(root: Path, ws: pl.DataFrame, day: str, s: str) -> tuple[np.ndarray, np.ndarray]:
    """Grid time and log price of one source, NaN outside its own clean windows.

    Why per-source clean (not the joint mask): these are single-venue statistics; requiring all six
    venues clean would throw away a venue's good minutes because another one reconnected."""
    g = read_day(root, day, [PRICE[s]])
    if not g.height:
        return np.array([], dtype=np.int64), np.array([])
    p = g[PRICE[s]].cast(pl.Float64).to_numpy().copy()
    p[~(p > 0)] = np.nan
    lp = np.log(p)
    lp[~_clean_mask(ws, [s], g["t"]).to_numpy()] = np.nan
    return g["t"].to_numpy(), lp


def _rets(t: np.ndarray, lp: np.ndarray, k: int, overlap: bool) -> np.ndarray:
    """Log returns over k grid steps, only where both ends are clean and exactly k steps apart.

    Why the time check: a grid day can miss an hour (not built yet), and a difference across that
    hole would be one enormous fake return, exactly the kind of point that fakes a fat tail."""
    if len(t) <= k:
        return np.array([])
    r = lp[k:] - lp[:-k]
    ok = (t[k:] - t[:-k] == k * STEP_NS) & np.isfinite(r)
    if not overlap:
        # Why non-overlapping for kurtosis: overlapping returns share increments, which biases
        # higher moments; for variance (signature plot) overlap is fine and halves the noise.
        ok &= (np.arange(len(r)) % k) == 0
    return r[ok]


def _exkurt(x: np.ndarray) -> float:
    x = x - x.mean()
    m2 = np.mean(x ** 2)
    return float(np.mean(x ** 4) / m2 ** 2 - 3.0) if m2 > 0 else float("nan")


def returns_stats(root: Path, ws: pl.DataFrame, days: list[str]) -> tuple[pl.DataFrame, dict]:
    """Per source and horizon: σ (bp), excess kurtosis, share of |z| > 4 and of zero moves,
    and variance per second (for the signature plot). Pooled over days."""
    rows, keep = [], {}
    for s in RET_SOURCES:
        tl = [_logp_day(root, ws, d, s) for d in days]
        for h in HORIZONS_S:
            k = int(round(h / (STEP_NS / NS)))
            if s == "chainlink" and h < 1:
                continue  # Why: Chainlink updates once a second; sub-second returns are ~all zero
            r_no = np.concatenate([_rets(t, lp, k, False) for t, lp in tl])
            r_ov = np.concatenate([_rets(t, lp, k, True) for t, lp in tl])
            if len(r_no) < 200:
                continue
            sd = r_no.std()
            z = (r_no - r_no.mean()) / sd if sd > 0 else r_no * 0
            rows.append({"source": s, "h_s": h, "n": len(r_no), "sigma_bp": round(sd * 1e4, 3),
                         "exkurt": round(_exkurt(r_no), 1), "p_abs_z_gt4": round(float(np.mean(np.abs(z) > 4)), 5),
                         "zero_share": round(float(np.mean(r_no == 0)), 3),
                         "var_per_s_bp2": float(np.mean(r_ov ** 2) * 1e8 / h)})
            if s == "bn_perp" and h in (0.1, 1, 60):
                keep[h] = z
    st = pl.DataFrame(rows)
    # intraday: σ of 1 s Binance perp returns per UTC hour and day
    hv = []
    for d in days:
        t, lp = _logp_day(root, ws, d, "bn_perp")
        if not len(t):
            continue
        r = lp[10:] - lp[:-10]
        ok = (t[10:] - t[:-10] == 10 * STEP_NS) & np.isfinite(r)
        hr = ((t[10:] // NS) % 86400) // 3600
        for h in np.unique(hr[ok]):
            x = r[ok & (hr == h)]
            if len(x) > 600:
                hv.append({"day": d, "hour": int(h), "sigma_1s_bp": round(float(np.sqrt(np.mean(x ** 2))) * 1e4, 3), "n": len(x)})
    return st, {"z": keep, "hourly": pl.DataFrame(hv)}


def plot_returns(st: pl.DataFrame, extra: dict, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(2, 2, figsize=(13, 9))
    # (a) standardised Binance perp returns vs a Gaussian, log density
    a = ax[0, 0]
    bins = np.linspace(-12, 12, 97)
    mid = (bins[1:] + bins[:-1]) / 2
    for h, c in ((0.1, "#d62728"), (1, "#1f77b4"), (60, "#2ca02c")):
        z = extra["z"].get(h)
        if z is None:
            continue
        cnt, _ = np.histogram(z, bins=bins)
        dens = cnt / (len(z) * (bins[1] - bins[0]))
        k = st.filter((pl.col("source") == "bn_perp") & (pl.col("h_s") == h))["exkurt"].item()
        keep = cnt >= 3  # Why: a bin with 1–2 returns draws a flat "floor" that is sample size, not shape
        a.semilogy(mid[keep], dens[keep], ".-", color=c, ms=3, lw=1, label=f"{h:g} s returns (excess kurtosis {k:.0f})")
    a.semilogy(mid, np.exp(-mid ** 2 / 2) / np.sqrt(2 * np.pi), "k--", lw=1, label="Gaussian")
    a.set_ylim(1e-7, 1)
    a.set_xlabel("return / its own σ")
    a.set_ylabel("density (log)")
    a.set_title("Binance perp: tails vs a Gaussian")
    a.legend(fontsize=8)
    # (b) excess kurtosis vs horizon
    b = ax[0, 1]
    for s in RET_SOURCES:
        x = st.filter(pl.col("source") == s).sort("h_s")
        b.loglog(x["h_s"], x["exkurt"], "o-", color=COLOR[s], ms=4, label=LABEL[s])
    b.set_xlabel("return horizon, s (log)")
    b.set_ylabel("excess kurtosis (log; Gaussian = 0)")
    b.set_title("Fat tails shrink as the horizon grows")
    b.legend(fontsize=8)
    # (c) signature plot: variance per second relative to the 5-minute value
    c = ax[1, 0]
    for s in RET_SOURCES:
        x = st.filter(pl.col("source") == s).sort("h_s")
        ref = x.filter(pl.col("h_s") == 300)["var_per_s_bp2"]
        if not ref.len():
            continue
        c.semilogx(x["h_s"], x["var_per_s_bp2"] / ref.item(), "o-", color=COLOR[s], ms=4, label=LABEL[s])
    c.axhline(1, color="k", lw=0.8)
    c.set_xlabel("sampling interval, s (log)")
    c.set_ylabel("variance per second / 5-min value")
    c.set_title("Signature plot: 1 = random walk, >1 = noise, <1 = smoothing or lag")
    c.legend(fontsize=8)
    # (d) intraday σ
    d = ax[1, 1]
    hv = extra["hourly"]
    if hv.height:
        for day in hv["day"].unique().sort():
            x = hv.filter(pl.col("day") == day).sort("hour")
            d.plot(x["hour"], x["sigma_1s_bp"], lw=0.8, alpha=0.6, label=day)
        m = hv.group_by("hour").agg(pl.col("sigma_1s_bp").mean()).sort("hour")
        d.plot(m["hour"], m["sigma_1s_bp"], "k-", lw=2.2, label="mean")
    # Why 14:30 / 21:00: US equities open 09:30 and close 16:00 New York time, which is UTC-5 in
    # winter (UTC-4 in summer, so the lines move an hour earlier from March to November).
    for hh, lab in ((14.5, "US open"), (21, "US close")):
        d.axvline(hh, color="grey", lw=0.7, ls="--")
        d.text(hh + 0.15, d.get_ylim()[0] + 0.03, lab, fontsize=7, color="grey", va="bottom")
    d.set_xlabel("UTC hour")
    d.set_ylabel("σ of 1 s returns, bp")
    d.set_title("Binance perp volatility by hour of day")
    d.set_xticks(range(0, 24, 2))
    d.legend(fontsize=7, loc="upper center", ncol=2)
    for x in ax.flat:
        x.grid(alpha=0.3, which="both")
    fig.tight_layout()
    fig.savefig(out / "returns.png", dpi=110)
    plt.close(fig)


def _md(df: pl.DataFrame) -> str:
    if not df.height:
        return "_(empty)_\n"
    cols = df.columns
    L = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in df.iter_rows():
        L.append("| " + " | ".join("" if v is None else (f"{v:.8g}" if isinstance(v, float) else str(v)) for v in r) + " |")
    return "\n".join(L) + "\n"


def run(root: Path, days: list[str], out: Path, example: str | None = None) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    ws = read_table(root, "feeds_clean_windows", days)
    st = read_table(root, "feeds_staleness", days)
    rec = read_table(root, "feeds_reconnects", days)
    md = [f"# S0 tables — {', '.join(days)}", ""]
    inv = []
    for d in days:
        fs = grid_files(root, d)
        inv.append({"day": d, "grid_hours": len(fs), "grid_rows": sum(pl.scan_parquet(f).select(pl.len()).collect().item() for f in fs),
                    "grid_MB": round(sum(f.stat().st_size for f in fs) / 1e6, 1)})
    md += ["## Inventory", _md(pl.DataFrame(inv))]
    if rec.height:
        md += ["## Reconnects per feed and day", _md(rec.with_columns(pl.from_epoch(pl.col("ts_recv") // NS, time_unit="s").dt.strftime("%Y-%m-%d").alias("day"))
                                                     .group_by("day", "feed").len().sort("day", "feed"))]
    cov = coverage(ws, days)
    md += ["## Clean-window coverage per source and day", _md(cov)]
    inter = intersection(ws, VENUE_SET, days)
    md += ["## Intersection of the proposed first venue set", _md(inter)]
    md += ["## Staleness pooled per source", _md(staleness_pooled(st))]
    md += ["## Staleness per source and hour (p50 / p99 ms)", _md(st.select("source", "day", "hour", "n", "p50", "p99", "neg_share").sort("source", "day", "hour"))]
    plot_coverage(ws, days, out)
    plot_staleness(st, out)
    age = age_table(root, ws, days)
    md += ["## Quote age at a clean grid point", _md(age)]
    gaps, series = gaps_table(root, ws, days)
    md += ["## Gaps to Binance perp microprice (bp, clean points of both)", _md(gaps)]
    plot_gaps(series, out)
    an = anomalies(root, ws, days)
    md += ["## Anomaly counts", _md(an)]
    ll = leadlag_clocks(root, ws, days)
    md += ["## Lead–lag teaser vs Binance perp, both clocks (100 ms returns, ±5 s; + = source lags)",
           "venue = each source on its own timestamp (the economics, D-046); receive = our 100 ms receive grid (includes our delivery delay)",
           _md(ll.sort("source", "clock", "day"))]
    rs, rx = returns_stats(root, ws, days)
    md += ["## Price-move distribution (per-source clean, pooled days)", _md(rs.drop("var_per_s_bp2")),
           "## Binance perp σ of 1 s returns by UTC hour", _md(rx["hourly"])]
    plot_returns(rs, rx, out)
    when = example or busiest_10s(root, days[-1])
    ex = plot_example(root, when, out)
    md += [f"## Example window: {when}Z (busiest 10 s of {days[-1]} by Binance perp range)"]
    if ex:
        md += [f"reference price {ex['ref']:.1f}", "", _md(ex["rows"])]
    r2g = raw_to_grid_example(root, when)
    for k, v in r2g.items():
        md += [f"### {k}", ""]
        if isinstance(v, list):
            md += ["```", *v, "```", ""]
        else:
            md += [_md(v)]
    (out / "tables.md").write_text("\n".join(md))
    for name, df in (("coverage", cov), ("intersection", inter), ("staleness_pooled", staleness_pooled(st)), ("age", age), ("gaps", gaps), ("anomalies", an), ("leadlag_clocks", ll), ("returns", rs), ("vol_by_hour", rx["hourly"])):
        if df.height:
            df.write_csv(out / f"{name}.csv")
    return out / "tables.md"
