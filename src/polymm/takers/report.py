"""summary.md and the figures of the taker study.

Reads reports/takers/{wallets.parquet, fills.parquet, tables/*.csv, checks.json, build_checks.json}; writes
    reports/takers/summary.md
    research/takers/{concentration,timing_by_class,cancel_rule,maker_ex_topk,by_day}.png + the small tables as CSV
Why the PNGs go to research/: reports/ is gitignored (data-sized), research/ holds what a reader needs to see.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib
import numpy as np
import polars as pl

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .build import POST_MS, PRE_MS  # noqa: E402

COL = {"follower": "#f47c8c", "flat": "#8b8b95", "small": "#5ab0f0", "noise": "#3dd6c0", "informed_other": "#a78bfa",
       "sniper": "#f5c451", "impact": "#c0c0c0", "anticipator": "#f5c451"}
plt.rcParams.update({"figure.facecolor": "#15161a", "axes.facecolor": "#15161a", "axes.edgecolor": "#444", "axes.labelcolor": "#ddd",
                     "xtick.color": "#bbb", "ytick.color": "#bbb", "text.color": "#ddd", "grid.color": "#333", "font.size": 9,
                     "legend.facecolor": "#1d1e24", "legend.edgecolor": "#444"})


def _md(df: pl.DataFrame, cols: list[str] | None = None, nd: int = 2) -> str:
    df = df.select(cols) if cols else df
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns) + "\n"
    rows = []
    for r in df.iter_rows():
        cells = []
        for v in r:
            if isinstance(v, float):
                cells.append("" if v != v else (f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.{nd}f}"))
            else:
                cells.append(str(v) if v is not None else "")
        rows.append("| " + " | ".join(cells) + " |")
    return head + "\n".join(rows) + "\n"


def _short(w: pl.Expr) -> pl.Expr:
    return w.str.slice(0, 6) + "…" + w.str.slice(-4)


def fig_concentration(conc: pl.DataFrame, fig: Path) -> None:
    f, ax = plt.subplots(figsize=(7, 4))
    for m, c, lab in (("a60_usd", "#f47c8c", "adverse selection at 60 s"), ("a1_usd", "#f5c451", "at 1 s")):
        d = conc.filter((pl.col("measure") == m) & (pl.col("top_k") > 0) & (pl.col("top_k") <= 300))
        ax.plot(d["top_k"], d["pct_of_total"], "o-", color=c, label=f"{lab}: % of makers' total")
    d = conc.filter((pl.col("measure") == "a60_usd") & (pl.col("top_k") > 0) & (pl.col("top_k") <= 300))
    ax.plot(d["top_k"], d["pct_of_volume"], "s--", color="#8b8b95", label="their share of taker volume")
    ax.set_xscale("log"); ax.set_xlabel("top-k taker wallets (ranked by USD taken)"); ax.set_ylabel("%"); ax.grid(True, alpha=.4)
    ax.axhline(100, color="#555", lw=.8); ax.legend(loc="lower right"); ax.set_title("Who takes the makers' term ②: concentration by wallet, 13 days")
    f.tight_layout(); f.savefig(fig / "concentration.png", dpi=150); plt.close(f)


def fig_timing(bc: pl.DataFrame, fig: Path) -> None:
    f, ax = plt.subplots(figsize=(8, 4.2))
    pre = [m for m in PRE_MS if f"r_pre_{m}" in bc.columns]
    post = [m for m in POST_MS if f"r_post_{m}" in bc.columns]
    for r in bc.iter_rows(named=True):
        c = COL.get(r["cls"], "#ddd")
        x = [-m / 1000 for m in pre][::-1] + [m / 1000 for m in post]
        y = [r[f"r_pre_{m}"] for m in pre][::-1] + [r[f"r_post_{m}"] for m in post]
        ax.plot(x, y, "o-", color=c, ms=3, label=f'{r["cls"]} ({r["vol_pct"]:.0f} % of volume, a60 {r["a60"]:.2f} ¢)')
    ax.set_xscale("symlog", linthresh=0.1); ax.axvline(0, color="#777", lw=.8); ax.grid(True, alpha=.4)
    ax.set_xlabel("seconds relative to the fill (left: BTC move before, right: after)")
    ax.set_ylabel("BTC move in the taker's direction, bps (mean per fill)")
    ax.set_title("Timing signature by class: how much BTC had moved before they hit, and after"); ax.legend(fontsize=7)
    f.tight_layout(); f.savefig(fig / "timing_by_class.png", dpi=150); plt.close(f)


def fig_cancel(fc: pl.DataFrame, fig: Path) -> None:
    f, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4))
    cols = {250: "#5ab0f0", 500: "#3dd6c0", 1000: "#a78bfa", 2000: "#f47c8c", 5000: "#f5c451"}
    for wm, c in cols.items():
        d = fc.filter(pl.col("window_ms") == wm).sort("vol_in_pct")
        a1.plot(d["vol_in_pct"], d["a60_in_pct"], "o-", color=c, ms=3, label=f"window {wm} ms")
        for r in d.iter_rows(named=True):
            if r["x_bps"] in (1, 3):
                a1.annotate(f'{r["x_bps"]} bp', (r["vol_in_pct"], r["a60_in_pct"]), fontsize=6, color=c, xytext=(3, 3), textcoords="offset points")
        a2.plot(d["vol_in_pct"], d["maker_net60_out_c"], "o-", color=c, ms=3, label=f"window {wm} ms")
    a1.plot([0, 40], [0, 40], "--", color="#555", lw=.8); a1.set_xlabel("volume the maker gives up, %"); a1.set_ylabel("adverse selection at 60 s avoided, %")
    a1.set_title("Cancel rule: BTC moved ≥ x bps against the quote in the last window"); a1.grid(True, alpha=.4); a1.legend(fontsize=7)
    a2.axhline(0.04, color="#555", lw=.8); a2.set_xlabel("volume the maker gives up, %"); a2.set_ylabel("maker net at 60 s on the rest, ¢/share")
    a2.set_title("What the average maker nets on the fills that remain"); a2.grid(True, alpha=.4)
    f.tight_layout(); f.savefig(fig / "cancel_rule.png", dpi=150); plt.close(f)


def fig_ex_topk(conc: pl.DataFrame, fig: Path) -> None:
    d = conc.filter((pl.col("measure") == "a60_usd") & (pl.col("top_k") <= 100))
    f, ax = plt.subplots(figsize=(6.5, 3.8))
    ax.plot(d["top_k"], d["maker_net60_ex_topk_c"], "o-", color="#3dd6c0", label="maker net at 60 s without those wallets' fills")
    ax.plot(d["top_k"], d["maker_a60_ex_topk_c"], "s--", color="#f47c8c", label="adverse selection at 60 s on the rest")
    ax.set_xscale("symlog", linthresh=1); ax.axhline(0, color="#555", lw=.8); ax.set_xlabel("top-k taker wallets removed (ranked by USD taken at 60 s)")
    ax.set_ylabel("¢ per share"); ax.grid(True, alpha=.4); ax.legend(fontsize=7); ax.set_title("Counterfactual: the maker's book without the top-k takers")
    f.tight_layout(); f.savefig(fig / "maker_ex_topk.png", dpi=150); plt.close(f)


def fig_by_day(bd: pl.DataFrame, fig: Path) -> None:
    f, ax = plt.subplots(figsize=(8, 3.8))
    x = np.arange(bd.height); bottom_p = np.zeros(bd.height); bottom_n = np.zeros(bd.height)
    for c in ("follower", "small", "flat", "informed_other", "noise"):
        v = bd[f"{c}_usd"].to_numpy() if f"{c}_usd" in bd.columns else np.zeros(bd.height)
        pos, neg = np.clip(v, 0, None), np.clip(v, None, 0)
        ax.bar(x, pos, bottom=bottom_p, color=COL[c], label=c, width=.7); ax.bar(x, neg, bottom=bottom_n, color=COL[c], width=.7)
        bottom_p += pos; bottom_n += neg
    ax.set_xticks(x); ax.set_xticklabels([d[5:] for d in bd["date"]], rotation=45); ax.set_ylabel("USD taken from makers at 60 s")
    ax.set_title("Makers' adverse selection per day, by taker class"); ax.grid(True, axis="y", alpha=.4); ax.legend(fontsize=7, ncol=5)
    f.tight_layout(); f.savefig(fig / "by_day.png", dpi=150); plt.close(f)


def report(out: Path, fig: Path) -> None:
    fig.mkdir(parents=True, exist_ok=True)
    w = pl.read_parquet(out / "wallets.parquet")
    bc = pl.read_csv(out / "tables" / "by_class.csv")
    conc = pl.read_csv(out / "tables" / "concentration.csv")
    fc = pl.read_csv(out / "tables" / "filter_curve.csv")
    bd = pl.read_csv(out / "tables" / "by_day.csv")
    rh = pl.read_csv(out / "tables" / "reaction_hist.csv")
    cl = pl.read_csv(out / "tables" / "clusters.csv")
    ck = json.loads((out / "checks.json").read_text())
    bk = json.loads((out / "build_checks.json").read_text())
    fig_concentration(conc, fig); fig_timing(bc, fig); fig_cancel(fc, fig); fig_ex_topk(conc, fig); fig_by_day(bd, fig)
    for t in ("by_class", "concentration", "filter_curve", "by_day", "reaction_hist", "clusters"):
        shutil.copy(out / "tables" / f"{t}.csv", fig / f"{t}.csv")
    top = (w.sort("a60_usd", descending=True).head(25).with_columns(_short(pl.col("wallet")).alias("wallet"))
           .select("wallet", "cls", "fills", "days", "vol_share_pct", "tM1", "tM60", "tM60_lo", "tM60_hi", "a60", "a60_usd", "fee_usd", "res_usd",
                   "r_pre_300", "r_pre_1000", "r_pre_5000", "r_post_5000", "react_ms_80", "size_p50", "modal_clip_share", "one_sided",
                   "interarrival_s_p50", "days_pos60", "maker_style"))
    top.write_csv(fig / "top25_takers.csv")
    fol = (w.filter(pl.col("cls") == "follower").sort("a60_usd", descending=True).with_columns(_short(pl.col("wallet")).alias("wallet"))
           .select("wallet", "fills", "days", "vol_share_pct", "tM1", "tM60", "tM60_lo", "a60", "a60_usd", "fee_usd", "r_pre_300", "r_pre_1000",
                   "r_pre_5000", "r_post_5000", "react_ms_80", "size_p50", "modal_clip_share", "one_sided", "hours_entropy", "interarrival_s_p50", "days_pos60"))
    fol.write_csv(fig / "followers.csv")
    pers = ck["persistence"]
    tot60, tot1 = ck["total_a60_usd"], ck["total_a1_usd"]
    c60 = {r["top_k"]: r for r in conc.filter(pl.col("measure") == "a60_usd").iter_rows(named=True)}
    rule = {(r["window_ms"], r["x_bps"]): r for r in fc.iter_rows(named=True)}
    rh_p = rh.pivot(index="fill_react_ms", on="cls", values="pct").sort("fill_react_ms")
    md = f"""# BTC 15m takers by wallet: who takes the makers' adverse selection, how fast, and can it be filtered

Days: {bk['dates'][0]} → {bk['dates'][1]} ({bk['days']} days). {bk['prints']:,} prints, {bk['prints_with_wallet']:,} with the taker's wallet
({100*bk['prints_with_wallet']/bk['prints']:.2f} %), {bk['wallets']:,} taker wallets. Source: Data API taker rows joined to the stage 4 fill table
(pre-trade book, mids later) and to Binance spot trades on Binance's own clock. Fill time = Polymarket's match time.

Units: ¢ per share unless marked USD or bps. Taker view: tM_τ = 100 d (m_τ − P) is what the taker is up τ s after the fill against the mid, after
paying the half-spread; the makers' adverse selection on that fill is a_τ = tM_τ + h (D-045's term ②, attributed to the counterparty). bps = BTC
log-return × 10⁴ in the taker's direction; r_pre_Δ over the Δ ms before the fill, r_post_Δ after. Intervals: 95 %, 15-min markets resampled.

## Headline

- Makers' adverse selection summed over every fill: **{tot1:,.0f} USD at 1 s, {tot60:,.0f} USD at 60 s** over 13 days (≈ {tot60/13:,.0f} USD/day at 60 s);
  takers paid {ck['total_taker_fee_usd']:,.0f} USD of taker fees for it.
- **Concentration (60 s):** top 10 wallets take {c60[10]['pct_of_total']:.0f} % with {c60[10]['pct_of_volume']:.0f} % of volume; top 20 take {c60[20]['pct_of_total']:.0f} %
  with {c60[20]['pct_of_volume']:.0f} %; top 50 take {c60[50]['pct_of_total']:.0f} % with {c60[50]['pct_of_volume']:.0f} %; the top 100 ({c60[100]['pct_of_volume']:.0f} % of volume) take **all of it**:
  without their fills the makers' term ② at 60 s is {c60[100]['maker_a60_ex_topk_c']:.2f} ¢ and the average maker nets {c60[100]['maker_net60_ex_topk_c']:.2f} ¢/share
  instead of {c60[0]['maker_net60_ex_topk_c']:.2f}. Everyone else (≈ 7 900 wallets, 65 % of volume) is noise in the sense that matters: the spread covers them.
- **Persistence:** ranked on days 1–6, checked on days 7–13: Spearman {pers['spearman_a1_usd']:.2f} on USD taken; the first half's top 20 are still positive
  {pers['top20_h1_still_positive_h2']}/20 in the second half and take {pers['top20_share_of_h2_total_pct']:.0f} % of its total. The toxic wallets are the same wallets.
- **Who they are (classes below):** the money is in the **followers**: {int(bc.filter(pl.col('cls')=='follower')['wallets'][0])} wallets, {bc.filter(pl.col('cls')=='follower')['vol_pct'][0]:.0f} % of volume,
  a₆₀ = {bc.filter(pl.col('cls')=='follower')['a60'][0]:.2f} ¢/share, {bc.filter(pl.col('cls')=='follower')['a60_usd'][0]:,.0f} USD ({100*bc.filter(pl.col('cls')=='follower')['a60_usd'][0]/tot60:.0f} % of the total). They trade in the direction BTC
  moved over the previous 0.5–5 s (mean pre-move {bc.filter(pl.col('cls')=='follower')['r_pre_1000'][0]:.2f} bps at 1 s, {bc.filter(pl.col('cls')=='follower')['r_pre_5000'][0]:.2f} at 5 s, against {bc.filter(pl.col('cls')=='flat')['r_pre_1000'][0]:.2f} / {bc.filter(pl.col('cls')=='flat')['r_pre_5000'][0]:.2f} for the crowd), every day,
  round the clock, in regular clips. **No sub-second snipers of any weight exist**: no wallet with ≥ 100 fills is both informed and reacting within 500 ms
  of the move; the fastest 2 s of a BTC move is not where the money is taken.
- The second block is **diffuse**: {int(bc.filter(pl.col('cls')=='small')['wallets'][0]):,} small wallets (< 100 fills, {bc.filter(pl.col('cls')=='small')['vol_pct'][0]:.0f} % of volume) take {bc.filter(pl.col('cls')=='small')['a60_usd'][0]:,.0f} USD at
  a₆₀ = {bc.filter(pl.col('cls')=='small')['a60'][0]:.2f} ¢ with **no Binance timing signature** (pre-move ≈ 0), and the 1 093 "flat" wallets ({bc.filter(pl.col('cls')=='flat')['vol_pct'][0]:.0f} % of volume) take {bc.filter(pl.col('cls')=='flat')['a60_usd'][0]:,.0f} USD at
  {bc.filter(pl.col('cls')=='flat')['a60'][0]:.2f} ¢, which the spread roughly covers. Three whales with < 75 fills each took {w.filter(pl.col('cls')=='small').sort('a60_usd', descending=True).head(3)['a60_usd'].sum():,.0f} USD in 1 000-share clips.
- **Filterability (the cancel rule, implementable: Binance move measured up to 150 ms before the fill):** "BTC moved ≥ 1 bp against the quote in the last 2 s"
  removes {rule[(2000,1)]['a60_in_pct']:.0f} % of the adverse selection at 60 s for {rule[(2000,1)]['vol_in_pct']:.0f} % of the volume and lifts the average maker's 60 s net on the rest from
  {c60[0]['maker_net60_ex_topk_c']:.2f} to {rule[(2000,1)]['maker_net60_out_c']:.2f} ¢/share; ≥ 1 bp in the last 1 s: {rule[(1000,1)]['a60_in_pct']:.0f} % for {rule[(1000,1)]['vol_in_pct']:.0f} % ({rule[(1000,1)]['maker_net60_out_c']:.2f} ¢); ≥ 1 bp in 5 s: {rule[(5000,1)]['a60_in_pct']:.0f} % for {rule[(5000,1)]['vol_in_pct']:.0f} %.
  The rule catches the followers ({rule[(2000,1)]['toxic_vol_in_pct']:.0f} % of their volume is in-state at 2 s / 1 bp) and nothing of the diffuse block.

**Reading for the plan.** Term ② on BTC 15m is half concentrated and half diffuse. The concentrated half is a Binance-lag phenomenon on a 0.5–5 s
scale, not a millisecond race: it is exactly what the fair-value forecast (gap feature, D-054) and a Binance-conditioned cancel rule address, and these
numbers are the benchmark it has to beat (avoid ≥ 30 % of a₆₀ for ≤ 17 % of volume). The diffuse half has no timing signature in our data and is
the floor the spread has to cover; it is the α of Glosten–Milgrom for this market, ≈ {100*(bc.filter(pl.col('cls')=='small')['a60_usd'][0]+bc.filter(pl.col('cls')=='flat')['a60_usd'][0])/tot60:.0f} % of the money on ≈ 75 % of the volume.

## By class

Classes (wallets with ≥ 100 fills; rules on the 95 % intervals): **follower** = up at 60 s and BTC had moved in its direction over the previous 1 s;
**sniper** = follower reacting within 500 ms of the move (none found); **anticipator** = up at 60 s, BTC moves in its direction in the next 5 s, no
pre-move (none found); **informed_other** = up at 60 s, no Binance signature; **impact** = up at 1 s, down at 60 s (own impact, reverts); **noise** = down
at 60 s; **flat** = interval covers 0; **small** = < 100 fills. Why the 60 s interval decides "informed": a large order moves the mid itself, so a
positive 1 s markout can be the taker's own impact; by 60 s impact has reverted. tM_fair = the same markout against the BTC-implied fair value (not moved by the order).

{_md(bc, ['cls', 'wallets', 'fills', 'vol_pct', 't_h', 'tM1', 'tM5', 'tM60', 'tM1_fair', 'tM60_fair', 'a1', 'a60', 'a1_usd', 'a60_usd', 'fee_usd', 'res_usd', 'size_p50', 'last2_fill_share'])}
Timing signature (mean BTC move in the taker's direction, bps):

{_md(bc, ['cls', 'r_pre_150', 'r_pre_300', 'r_pre_500', 'r_pre_1000', 'r_pre_2000', 'r_pre_5000', 'r_pre_60000', 'r_post_500', 'r_post_1000', 'r_post_5000', 'r_post_60000'])}
![timing](../../research/takers/timing_by_class.png)

Reaction time, fills after a ≥ 3 bps BTC move over the last 2 s: share of each class's fills by the smallest window that already held 80 % of the move
(small = the move was a jump just before the fill). The shape is mostly the shape of a BTC move, the same for everyone; followers are only slightly earlier.

{_md(rh_p, nd=1)}
## Concentration

{_md(conc.filter(pl.col('measure') == 'a60_usd'), ['top_k', 'usd', 'pct_of_total', 'pct_of_positive', 'pct_of_volume', 'maker_net60_ex_topk_c', 'maker_a60_ex_topk_c'])}
![concentration](../../research/takers/concentration.png) ![ex topk](../../research/takers/maker_ex_topk.png)

Per day (USD at 60 s by class; top20_pct = share of the day's total taken by the 20 wallets ranked on all days):

{_md(bd)}
![by day](../../research/takers/by_day.png)

## Top 25 takers by USD at 60 s

{_md(top)}
## The followers

{_md(fol)}
## The cancel rule, measured

State = BTC moved ≥ x bps in the direction that makes the hit quote stale, over (t − window, t − 150 ms]. vol_in = share of taker volume in that
state (what the maker gives up by not being there), a60_in = share of the makers' adverse selection at 60 s that sat in the state, a1_in_c / a1_out_c =
adverse selection at 1 s per share in / out of state, maker_net60_out_c = the average maker's net at 60 s on the fills outside the state (all fills: {c60[0]['maker_net60_ex_topk_c']:.2f}),
toxic_vol_in = share of the informed classes' volume caught.

{_md(fc)}
![cancel rule](../../research/takers/cancel_rule.png)

## k-means (5 clusters, standardised behaviour + markouts, no labels)

{_md(cl, nd=2)}
## Checks

- Direction: the API's taker side and token agree with stage 4's taker_dir on {100*bk['dir_agrees']:.1f} % of fills; the YES token is "Up" on {100*bk['yes_is_up']:.0f} %; API size = print size on {100*bk['api_size_eq_print_size']:.0f} %.
- Binance price found at every fill time ({100*(1-bk['binance_missing_S_t']):.1f} %); market-wide mean pre-move at 1 s {bk['mean_r_pre_1000_bps']:+.2f} bps (takers lean with the last second of BTC), post-move {bk['mean_r_post_1000_bps']:+.2f}.
- Σ over wallets of a₁ USD equals Σ over fills: {ck['sum_wallet_a1_equals_fill_a1']}. Market-wide taker tM1 {bk['mean_tM1_c']:+.3f} ¢ (= −D-045's maker M1 within rounding), tM60 {bk['mean_tM60_c']:+.3f}.
- Classified: {ck['classified']} wallets with ≥ 100 fills = {ck['classified_vol_pct']:.0f} % of volume.

## Limits

13 days; mid as the reference for markouts (the fair-value version is shown and agrees); two venue clocks compared without a measured offset (NTP-level,
a few ms, far below the 0.5–5 s timing found); one firm may run several wallets, so concentration is a lower bound; the cancel rule is measured on
fills that happened, not simulated with queue position (a maker who cancels also loses the fills that would have been good); liquidity rewards invisible.
"""
    (out / "summary.md").write_text(md)
    shutil.copy(out / "summary.md", fig / "summary.md")
    print(md[:3000])
