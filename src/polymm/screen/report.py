"""summary.md and figures of the venue screen. Reads reports/screen/{markets,families}.parquet + checks.json;
writes research/screen/{summary.md, *.csv, *.png}. Dark style as in polymm.takers.report."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import numpy as np
import polars as pl

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams.update({"figure.facecolor": "#15161a", "axes.facecolor": "#15161a", "axes.edgecolor": "#444", "axes.labelcolor": "#ddd",
                     "xtick.color": "#bbb", "ytick.color": "#bbb", "text.color": "#ddd", "grid.color": "#333", "font.size": 9,
                     "legend.facecolor": "#1d1e24", "legend.edgecolor": "#444"})
PAL = ["#f47c8c", "#5ab0f0", "#3dd6c0", "#a78bfa", "#f5c451", "#8b8b95", "#ff9f6b", "#6bd36b", "#e06bd3", "#6bc7e0"]


def _f(x):
    return '' if x is None else f'{x:.2f}'


def _md(df: pl.DataFrame, cols: list[str] | None = None, nd: int = 2) -> str:
    df = df.select(cols) if cols else df
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns) + "\n"
    rows = []
    for r in df.iter_rows():
        cells = []
        for v in r:
            if isinstance(v, float):
                cells.append("" if v != v else (f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.{nd}f}"))
            elif isinstance(v, str):
                cells.append(v[:60])
            else:
                cells.append(str(v) if v is not None else "")
        rows.append("| " + " | ".join(cells) + " |")
    return head + "\n".join(rows) + "\n"


def _group(f: str) -> str:
    return "sports" if f.startswith("sports") else ("crypto_updown" if f.startswith("crypto_updown") else f)


def fig_scatter(m: pl.DataFrame, fig: Path) -> None:
    d = m.filter(pl.col("h_c").is_not_null() & pl.col("a30_c").is_not_null())
    f, ax = plt.subplots(figsize=(8, 5.2))
    groups = sorted(set(_group(x) for x in d["family"]))
    for i, g in enumerate(groups):
        dd = d.filter(pl.col("family").map_elements(_group, return_dtype=pl.Utf8) == g)
        ax.scatter(dd["h_c"], dd["a30_c"], s=8 + 3 * np.sqrt(dd["usd_per_h"].to_numpy()), color=PAL[i % len(PAL)], alpha=.7, label=g, edgecolors="none")
    lim = max(float(d["h_c"].quantile(.98)), float(d["a30_c"].quantile(.98)), 1)
    ax.plot([-1, lim], [-1, lim], "--", color="#666", lw=.8)
    ax.set_xlim(-1, lim); ax.set_ylim(-lim / 2, lim)
    ax.set_xlabel("half-spread earned h, ¢ per share (tape proxy)"); ax.set_ylabel("price impact after 30 min a₃₀, ¢ per share")
    ax.set_title("Every sampled market: spread earned vs adverse selection (below the line = the maker keeps something)")
    ax.grid(True, alpha=.4); ax.legend(fontsize=7, ncol=2)
    f.tight_layout(); f.savefig(fig / "spread_vs_impact.png", dpi=150); plt.close(f)


def fig_families(fa: pl.DataFrame, fig: Path) -> None:
    # Why M_star: the 30-minute markout does not exist for a 15-minute market; τ* is 30 min or the longest horizon the market allows
    d = fa.filter(pl.col("M_star_c").is_not_null() & (pl.col("marked") >= 3)).sort("M_star_c")
    f, ax = plt.subplots(figsize=(8, 0.28 * d.height + 1.5))
    y = np.arange(d.height)
    ax.barh(y, d["M_star_c"], color=["#3dd6c0" if v > 0 else "#f47c8c" for v in d["M_star_c"]])
    ax.barh(y, d["rebate_c"], left=d["M_star_c"], color="#f5c451", alpha=.6, label="rebate estimate")
    ax.set_yticks(y); ax.set_yticklabels([f'{a} ({int(b)} mkts, {int(r)} with CI > 0, {int(l)} < 0)' for a, b, r, l in zip(d["family"], d["marked"], d["M_star_ci_above_0"], d["M_star_ci_below_0"])], fontsize=7)
    ax.axvline(0, color="#777", lw=.8); ax.set_xlabel("markout at τ* (30 min or the longest the market allows), ¢/share, vol.-weighted")
    ax.set_title("What the average resting maker keeps per share, by family"); ax.grid(True, axis="x", alpha=.4); ax.legend(fontsize=7)
    f.tight_layout(); f.savefig(fig / "families_markout.png", dpi=150); plt.close(f)


def fig_score(m: pl.DataFrame, fig: Path) -> None:
    # Why score_lo: ranking by the lower interval bound is the conservative desk habit; a point estimate from one afternoon ranks noise first
    d = m.filter(pl.col("ranked")).sort("score_lo", descending=True).head(30)
    f, ax = plt.subplots(figsize=(8, 7))
    y = np.arange(d.height)[::-1]
    # Why clip: the point estimate uses the full sample while lo/hi are bootstrap quantiles; with few hour blocks they can straddle it
    err = np.clip(np.vstack([(d["score"] - d["score_lo"]).to_numpy(), (d["score_hi"] - d["score"]).to_numpy()]), 0, None)
    ax.barh(y, d["score"], xerr=err, color="#5ab0f0", ecolor="#999", capsize=2)
    ax.set_yticks(y); ax.set_yticklabels([f'{q[:38]} [{fam}]' for q, fam in zip(d["question"], d["family"])], fontsize=6)
    ax.axvline(0, color="#777", lw=.8); ax.set_xlabel("score: % of 1 000 USD per day (maker markout + rebate + reward share), 95 % interval")
    ax.set_title("Top 30 markets by score per unit of capital"); ax.grid(True, axis="x", alpha=.4)
    f.tight_layout(); f.savefig(fig / "top30_score.png", dpi=150); plt.close(f)


def fig_jumps(m: pl.DataFrame, fig: Path) -> None:
    d = m.filter(pl.col("jumps_per_h").is_not_null() & pl.col("spread_ticks").is_not_null())
    f, ax = plt.subplots(figsize=(8, 5))
    groups = sorted(set(_group(x) for x in d["family"]))
    for i, g in enumerate(groups):
        dd = d.filter(pl.col("family").map_elements(_group, return_dtype=pl.Utf8) == g)
        ax.scatter(dd["spread_ticks"] + 0.5, dd["jumps_per_h"] + 0.05, s=10 + 3 * np.sqrt(dd["usd_per_h"].to_numpy()), color=PAL[i % len(PAL)], alpha=.7, label=g, edgecolors="none")
    ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlabel("quoted spread, ticks (+0.5)"); ax.set_ylabel("5-min price moves ≥ 1 tick, per hour (+0.05)")
    ax.set_title("Room to quote vs how often the price moves a tick (bubble = USD/h traded)"); ax.grid(True, alpha=.4, which="both"); ax.legend(fontsize=7, ncol=2)
    f.tight_layout(); f.savefig(fig / "spread_vs_jumps.png", dpi=150); plt.close(f)


def report(out: Path, fig: Path) -> None:
    fig.mkdir(parents=True, exist_ok=True)
    m = pl.read_parquet(out / "markets.parquet")
    fa = pl.read_parquet(out / "families.parquet")
    ck = json.loads((out / "checks.json").read_text())
    u = pl.read_parquet(out / "universe.parquet")
    fig_scatter(m, fig); fig_families(fa, fig); fig_score(m, fig); fig_jumps(m, fig)
    fa.write_csv(fig / "families.csv")
    mcols = ["question", "family", "usd_per_h", "trade_usd_p50", "spread_ticks", "depth_touch_usd", "h_c", "a1_c", "a30_c", "M30_c", "M30_lo", "M30_hi",
             "rebate_c", "top10_taker_share", "jumps_per_h", "reward_usd_day", "days_to_end", "fill_share", "pnl_usd_day", "score", "score_lo", "score_hi"]
    top = m.filter(pl.col("ranked")).sort("score_lo", descending=True).head(30).select(mcols)
    bot = m.filter(pl.col("ranked")).sort("score_hi").head(10).select(mcols)
    top.write_csv(fig / "top30_markets.csv"); bot.write_csv(fig / "bottom10_markets.csv")
    m.select([c for c in m.columns if not c.startswith("_")]).write_csv(fig / "markets.csv")
    uni = (u.filter(~pl.col("closed_window")).group_by("family").agg(pl.len().alias("markets"), pl.col("volume24h").sum().alias("volume24h"),
                                                                   pl.col("reward_usd_day").sum().alias("reward_usd_day"), pl.col("fees_enabled").mean().alias("fees_share"))
           .sort("volume24h", descending=True))
    cal = ck["calibration_btc_15m"]
    btc = fa.filter(pl.col("family") == "crypto_updown_btc_15m")
    md = f"""# Venue screen: where a maker's edge per unit of capital looks best, from public tape only

Universe: {u.filter(~pl.col('closed_window')).height:,} open markets (Gamma, top of the venue by 24 h volume; offsets past ~2 000 are refused and the tail trades ≈ 0)
plus the last closed windows of every crypto Up/Down series (BTC/ETH/SOL/XRP × 15m/1h; 64 for BTC 15m, the calibration family, 8 otherwise). Sampled {m.height} markets across {fa.height} families:
per market the YES book, the price history (1 min for 24 h, 5 min for 7 d), the last ≤ 3 000 taker trades with wallets, open interest.
{ck['with_book']} with a two-sided book, {ck['with_tape']} with ≥ 20 trades inside the 1-minute history, {ck['with_M30']} with a 30-minute markout.

Units: ¢ per share; USD/h = taker volume on the pulled tape; score = % of 1 000 USD per day. Definitions and the approximation in
`src/polymm/screen/measure.py`: h = half-spread earned against the mid before the trade (1-minute price-history point, or the tape mid: columns ht/at/Mt), a_τ = price move after τ,
M_τ = h − a_τ = the maker's markout (① + ②), reb = rebate estimate (④, part); intervals: 95 %, hour-blocks resampled.

## Calibration on BTC 15m (the family whose true numbers we know)

| estimator | windows | h | a at 1 min | M at 1 min | a at 5 min | M at 5 min |
|---|---|---|---|---|---|---|
| history mid (1-minute price-history point) | {cal['markets']} | {_f(cal['history_mid']['h_c'])} | {_f(cal['history_mid']['a1_c'])} | {_f(cal['history_mid']['M1_c'])} | | |
| tape mid (last buy and sell prints) | {cal['markets']} | {_f(cal['tape_mid']['h_c'])} | {_f(cal['tape_mid']['a1_c'])} | {_f(cal['tape_mid']['M1_c'])} | {_f(cal['tape_mid']['a5_c'])} | {_f(cal['tape_mid']['M5_c'])} |
| book-based truth (D-045, 9 days, 1.27 M maker fills) | | 0.84 | 0.79 (60 s) | +0.05 (60 s) | | |

Read the rest of the tables with these rows in mind: the history mid overstates the spread and the impact on a market that moves
every second (a 1-minute point is stale), the tape mid lands within 0.1 ¢ of the true half-spread and within 0.1–0.7 ¢ of the true
markout. The score uses the tape mid where the tape allows it (`mid_used`), the history mid otherwise.

## Families (volume-weighted over the sampled markets)

{_md(fa, ['family', 'markets', 'marked', 'ranked', 'usd_per_h', 'oi_usd', 'reward_usd_day', 'fees_share', 'tick', 'spread_ticks', 'depth_touch_usd', 'trade_usd_p50', 'h_c', 'a30_c', 'M30_c', 'ht_c', 'at30_c', 'Mt30_c', 'M_star_c', 'M_star_ci_above_0', 'M_star_ci_below_0', 'rebate_c', 'top10_taker_share', 'jumps_per_h', 'days_to_end', 'fill_usd_day_median', 'score_pnl_median', 'score_reward_median', 'score_median', 'score_max', 'score_ci_above_0'])}
![families](../../research/screen/families_markout.png) ![scatter](../../research/screen/spread_vs_impact.png)

Universe by family (all open markets, not only the sample):

{_md(uni)}
## Top 30 markets by score per capital (ranked by the lower 95 % bound; ≥ 50 marked trades over ≥ 4 hours)

{_md(top)}
![top30](../../research/screen/top30_score.png)

## Bottom 10 (by the upper bound)

{_md(bot)}
## Room to quote vs jumps

![jumps](../../research/screen/spread_vs_jumps.png)

## Checks

{json.dumps(ck, indent=1, default=str)}
"""
    (out / "summary.md").write_text(md)
    (fig / "summary.md").write_text(md)
    print(md[:2500])
