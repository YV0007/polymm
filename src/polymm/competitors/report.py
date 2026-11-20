"""summary.md and figures of the competitor study -> research/competitors/ (reports/ is gitignored)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import matplotlib
import numpy as np
import polars as pl

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams.update({"figure.facecolor": "#15161a", "axes.facecolor": "#15161a", "axes.edgecolor": "#444", "axes.labelcolor": "#ddd",
                     "xtick.color": "#bbb", "ytick.color": "#bbb", "text.color": "#ddd", "grid.color": "#333", "font.size": 9,
                     "legend.facecolor": "#1d1e24", "legend.edgecolor": "#444"})
STYLE_COL = {"two-sided": "#3dd6c0", "mixed": "#f5c451", "one-sided": "#f47c8c"}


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


def fig_race(j: pl.DataFrame, fig: Path) -> None:
    f, ax = plt.subplots(figsize=(7, 4))
    for c, col, lab in (("dt_touch_ms", "#3dd6c0", "stale touch repriced or gone"), ("dt_trade_ms", "#f47c8c", "first taker trade on the stale side")):
        x = np.sort(j[c].drop_nulls().to_numpy())
        y = np.arange(1, len(x) + 1) / j.height          # Why divide by all jumps: the curve then shows the share that never happened within 10 s
        ax.step(x, y, where="post", color=col, label=lab)
    ax.set_xscale("log"); ax.set_xlim(10, 10_000); ax.set_ylim(0, 1); ax.grid(True, alpha=.4)
    ax.set_xlabel("ms after the Binance 1 s move crossed 3 bps (venue clocks)"); ax.set_ylabel("share of jumps")
    ax.set_title(f"The race after a Binance jump, {j.height:,} jumps, 13 days"); ax.legend(loc="lower right")
    f.tight_layout(); f.savefig(fig / "race_ecdf.png", dpi=150); plt.close(f)


def fig_pickoff(w: pl.DataFrame, fig: Path) -> None:
    d = w.filter(pl.col("fills") >= 2000)
    f, ax = plt.subplots(figsize=(7.5, 4.5))
    for st, col in STYLE_COL.items():
        g = d.filter(pl.col("style") == st)
        ax.scatter(100 * g["in_2000_1_vol_share"], g["M60"], s=20 + 40 * g["vol_share_pct"], color=col, alpha=.8, label=st, edgecolors="#111")
    ax.axvline(16.6, color="#777", lw=.8, ls="--"); ax.text(16.8, ax.get_ylim()[1] * .9, "all fills: 16.6 %", color="#aaa", fontsize=7)
    ax.axhline(0, color="#555", lw=.8); ax.grid(True, alpha=.4)
    ax.set_xlabel("share of the maker's volume filled while BTC had moved ≥ 1 bp against it in the last 2 s, %")
    ax.set_ylabel("maker net at 60 s, ¢ per share"); ax.set_title("Do the incumbents cancel on Binance? Makers with ≥ 2 000 fills, size = volume share")
    ax.legend(); f.tight_layout(); f.savefig(fig / "makers_pickoff.png", dpi=150); plt.close(f)


def fig_level_spread(lv: pl.DataFrame, sp: pl.DataFrame, fig: Path) -> None:
    f, axs = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, t, key, title in ((axs[0], lv, "level", "by the maker's level vs the pre-trade touch"), (axs[1], sp, "spread", "by the pre-trade spread")):
        x = np.arange(t.height); wd = .26
        for i, (c, col, lab) in enumerate((("h", "#8b8b95", "spread earned h"), ("a60", "#f47c8c", "adverse selection a60"), ("M60", "#3dd6c0", "net M60"))):
            ax.bar(x + (i - 1) * wd, t[c], wd, color=col, label=lab)
        ax.set_xticks(x); ax.set_xticklabels([f'{k}\n{v:.0f} % vol' for k, v in zip(t[key], t["vol_pct"])]); ax.axhline(0, color="#555", lw=.8)
        ax.set_ylabel("¢ per share"); ax.set_title(title); ax.grid(True, axis="y", alpha=.4)
    axs[0].legend(fontsize=7); f.tight_layout(); f.savefig(fig / "by_level_spread.png", dpi=150); plt.close(f)


def fig_minute(mn: pl.DataFrame, fig: Path) -> None:
    f, ax = plt.subplots(figsize=(7.5, 3.8))
    m = mn.filter(pl.col("minute") < 14)
    for c, col, lab in (("h", "#8b8b95", "spread earned h"), ("a60", "#f47c8c", "adverse selection a60"), ("M60", "#3dd6c0", "net M60"), ("reb", "#a78bfa", "rebate (est.)")):
        ax.plot(m["minute"], m[c], "o-", color=col, ms=3, label=lab)
    ax.axhline(0, color="#555", lw=.8); ax.set_xlabel("minute of the 15-minute window"); ax.set_ylabel("¢ per share"); ax.grid(True, alpha=.4)
    ax.set_title("Maker economics by minute (minute 14 has no 60 s markout)"); ax.legend(fontsize=7)
    f.tight_layout(); f.savefig(fig / "by_minute.png", dpi=150); plt.close(f)


def fig_edge_day(bd: pl.DataFrame, fig: Path) -> None:
    f, ax = plt.subplots(figsize=(8, 3.8))
    x = np.arange(bd.height); wd = .27
    ax.bar(x - wd, bd["net60_usd"], wd, color="#8b8b95", label="all makers, net at 60 s")
    ax.bar(x, bd["top10_twosided_net60_usd"] + bd["top10_twosided_reb_usd"], wd, color="#3dd6c0", label="top 10 two-sided makers, net + rebate")
    ax.bar(x + wd, -bd["in_state_net60_usd"], wd, color="#f5c451", label="what a Binance cancel (≥ 1 bp, 2 s) would have kept, all makers")
    ax.set_xticks(x); ax.set_xticklabels([d[5:] for d in bd["date"]], rotation=45); ax.axhline(0, color="#555", lw=.8); ax.set_ylabel("USD per day")
    ax.grid(True, axis="y", alpha=.4); ax.legend(fontsize=7); ax.set_title("The incumbents' money per day")
    f.tight_layout(); f.savefig(fig / "edge_by_day.png", dpi=150); plt.close(f)


def report(out: Path, fig: Path) -> None:
    fig.mkdir(parents=True, exist_ok=True)
    w = pl.read_parquet(out / "makers.parquet")
    j = pl.read_parquet(out / "jumps.parquet").filter(pl.col("thr") == 3.0)
    T = {k: pl.read_csv(out / "tables" / f"{k}.csv") for k in ("by_level", "by_spread", "by_minute", "by_style", "by_day_edge", "state_all",
                                                              "race_by_day", "race_by_size", "race_by_phase", "race_by_thr", "race_by_spread")}
    ck = json.loads((out / "checks.json").read_text()); bk = json.loads((out / "build_checks.json").read_text()); rk = json.loads((out / "race_checks.json").read_text())
    fig_race(j, fig); fig_pickoff(w, fig); fig_level_spread(T["by_level"], T["by_spread"], fig); fig_minute(T["by_minute"], fig); fig_edge_day(T["by_day_edge"], fig)
    for k, t in T.items():
        t.write_csv(fig / f"{k}.csv")
    short = lambda df: df.with_columns((pl.col("wallet").str.slice(0, 6) + "…" + pl.col("wallet").str.slice(-4)).alias("wallet"))
    cols = ["wallet", "style", "fills", "days", "vol_share_pct", "h", "M1", "M60", "M60_lo", "M60_hi", "a60", "net60_usd", "reb_usd", "one_sided", "modal_clip_share",
            "size_p50", "one_tick_share", "touch_share", "behind_share", "improving_share", "hours_entropy", "last2min_share", "in_2000_1_vol_share",
            "in_2000_1_a60_share", "in_2000_1_M60_in", "in_2000_1_M60_out", "days_pos60", "taker_cls"]
    top_vol = short(w.sort("vol_share_pct", descending=True).head(25)).select(cols); top_vol.write_csv(fig / "top25_by_volume.csv")
    top_two = short(w.filter(pl.col("style") == "two-sided").sort("net60_usd", descending=True).head(15)).select(cols); top_two.write_csv(fig / "top15_two_sided.csv")
    bottom = short(w.sort("net60_usd").head(10)).select(cols)
    r = w.filter(pl.col("fills") >= 200); two = r.filter(pl.col("style") == "two-sided")
    grp = lambda g: dict(n=g.height, vol=float(g["vol_share_pct"].sum()), h=float((g["h"] * g["shares"]).sum() / g["shares"].sum()),
                         a60=float((g["a60"] * g["shares"]).sum() / g["shares"].sum()), M60=float((g["M60"] * g["shares"]).sum() / g["shares"].sum()),
                         in_vol=float((g["in_2000_1_vol_share"] * g["shares"]).sum() / g["shares"].sum()),
                         M60_in=float((g["in_2000_1_M60_in"] * g["shares"] * g["in_2000_1_vol_share"]).sum() / (g["shares"] * g["in_2000_1_vol_share"]).sum()),
                         behind=float((g["behind_share"] * g["shares"]).sum() / g["shares"].sum()), last2=float((g["last2min_share"] * g["shares"]).sum() / g["shares"].sum()),
                         net=float(g["net60_usd"].sum()), reb=float(g["reb_usd"].sum()))
    win, lose, flat = grp(two.filter(pl.col("M60_lo") > 0)), grp(two.filter(pl.col("M60_hi") < 0)), grp(two.filter((pl.col("M60_lo") <= 0) & (pl.col("M60_hi") >= 0)))
    wl = pl.DataFrame([{"group": k, **v} for k, v in (("winners (95 % above 0)", win), ("flat", flat), ("losers (95 % below 0)", lose))])
    st = {r["state"]: r for r in T["state_all"].iter_rows(named=True)}
    rd = T["race_by_thr"].filter(pl.col("thr") == 3.0).row(0, named=True)
    days = bk["days"]; two_day = (ck["two_sided_net60_usd"] + ck["two_sided_reb_usd"]) / days
    md = f"""# Who we compete against on BTC 15m: the incumbent makers, their pick-off exposure, and the race after a Binance jump

Days: {bk['dates'][0]} → {bk['dates'][1]} ({days}). {bk['maker_fills']:,} maker fills (one per print × maker wallet) from {bk['maker_wallets']:,} wallets, the Data API's
rows minus the taker row, priced on the stage 4 book (D-024, D-045 join: maker sizes add up to the print on {100*bk['maker_size_eq_print']:.0f} % of matches, sides agree {100*bk['side_agrees']:.0f} %).
Binance spot on its venue clock around every fill; fill time = Polymarket match time. Units: ¢ per share unless USD or bps. Maker view: h spread earned,
M_τ markout (terms ① + ②), a_τ = h − M_τ adverse selection, reb = estimated maker rebate (not counted in net). "in-state" = BTC had moved ≥ 1 bp against the
maker's fill over the last 2 s, ending 150 ms before the fill (the state a Binance-aware maker cancels in; D-055's rule from the taker side).

## Headline

- **The maker population earns the rebate and nothing else.** Spread earned {ck['all_spread_usd']:,.0f} USD, adverse selection {ck['all_a60_usd']:,.0f}, net at 60 s
  **{ck['all_net60_usd']:,.0f} USD** ({bk['mean_M60_c']:+.3f} ¢/share) over {days} days; estimated rebates {ck['all_reb_usd']:,.0f}. {ck['ranked']} wallets with ≥ 200 fills carry {ck['ranked_vol_pct']:.0f} % of maker volume.
- **The 103 two-sided makers (51 % of volume) net {ck['two_sided_net60_usd']:,.0f} USD + {ck['two_sided_reb_usd']:,.0f} rebate ≈ {two_day:,.0f} USD/day for the whole group**,
  {win['n']} of them significantly positive ({win['vol']:.0f} % of volume, +{win['M60']:.2f} ¢/share, {win['net']:,.0f} USD + {win['reb']:,.0f} rebate), {lose['n']} significantly negative ({lose['vol']:.1f} % of volume), the rest flat.
  The largest (`0x7e53…a456`, 3.7 % of volume) nets +0.49 ¢ [0.30, 0.60] + 0.22 rebate ≈ {(5697+3077)/days:,.0f} USD/day.
- **The race after a Binance jump is won by the makers.** {rk['jumps_3bp']:,} jumps of ≥ 3 bps in 1 s: the stale touch is repriced or gone after **{rd['dt_touch_ms_p50']:.0f} ms** (p25 {rd['dt_touch_ms_p25']:.0f}, p75 {rd['dt_touch_ms_p75']:.0f}),
  the first taker trade on the stale side comes after {rd['dt_trade_ms_p50']:.0f} ms; takers win the race on {100*rd['takers_win']:.0f} % of jumps, but the money at stake is small:
  the stale-side fills before the touch moved cost the makers {rk['a60_usd_before_touch_3bp']:,.0f} USD of adverse selection over {days} days (stake proxy {rk['stake_usd_3bp']:,.0f}), **≈ {100*rk['a60_usd_before_touch_3bp']/ck['all_a60_usd']:.0f} % of term ②**.
  Jumps are handled; the money leaks in the slow 0.5–5 s drift (D-055's followers).
- **The incumbents do not use a Binance cancel.** In-state volume share is {100*st['in_2000_1']['vol_share']:.1f} % over all fills; the significant winners sit at {100*win['in_vol']:.1f} %, the flat
  two-sided makers at {100*flat['in_vol']:.1f} %, the losers at {100*lose['in_vol']:.1f} % (figure). The winners even net +{win['M60_in']:.2f} ¢ on their in-state fills; the losers −{-lose['M60_in']:.2f}. Winning is not about
  cancelling on Binance; it is about what the quote looks like (level, spread state, minute) and whom it meets.
- **Where the money is left.** In-state fills carry {100*st['in_2000_1']['a60_share']:.0f} % of all adverse selection on {100*st['in_2000_1']['vol_share']:.0f} % of volume and net **{st['in_2000_1']['M60_in']:.2f} ¢/share**
  (= {-st['in_2000_1']['M60_in_usd']:,.0f} USD over {days} days, {-st['in_2000_1']['M60_in_usd']/days:,.0f} USD/day across all makers, that a cancel would have kept; 1 s / 1 bp: {-st['in_1000_1']['M60_in_usd']:,.0f} USD on {100*st['in_1000_1']['vol_share']:.0f} % of volume).
  For a maker with 3 % of the volume that is ≈ {-st['in_1000_1']['M60_in_usd']/days*0.03:,.0f} USD/day, ≈ +{-st['in_1000_1']['M60_in_usd']/ (bk['maker_fills'] and (w['shares'].sum())) * 100:.2f} ¢ per share on everything it trades. Beyond that: fills **behind the touch** (swept levels, 13 % of volume) net +{T['by_level'].filter(pl.col('level')=='behind')['M60'][0]:.2f} ¢ while
  fills at the touch net {T['by_level'].filter(pl.col('level')=='touch')['M60'][0]:+.2f} and price-improving fills {T['by_level'].filter(pl.col('level')=='improving')['M60'][0]:+.2f}; books of **3+ ticks** net +{T['by_spread'].filter(pl.col('spread')=='3+ ticks')['M60'][0]:.2f} ¢ (6 % of volume) against {T['by_spread'].filter(pl.col('spread')=='1 tick')['M60'][0]:+.2f} at 1 tick (87 %);
  **minutes 8–11 lose** ({T['by_minute'].filter(pl.col('minute')==9)['M60'][0]:+.2f} ¢ at minute 9) while minutes 12–13 and 0 earn (+{T['by_minute'].filter(pl.col('minute')==13)['M60'][0]:.2f}, +{T['by_minute'].filter(pl.col('minute')==0)['M60'][0]:.2f}).

**Reading for the plan.** The competition is a few dozen round-the-clock bots quoting the 1-tick touch, fast enough on jumps (250 ms) and not reading
Binance for cancels; as a group they clear ≈ 0 before rebates. The free money is not in speed: it is (1) the slow-drift state, worth ≈ 0.1 ¢ per share on
everything a Binance-aware quoter trades (≈ 2.5 k USD/day across the market), (2) quoting deeper than the touch and in wide-spread states, where fills
net +0.5 to +1.2 ¢, (3) not quoting minutes 8–11 and quoting 12–13. These are exactly the levers of the fair-value harness (where to centre) and of the
quoting rules on top of it. The rebate, ≈ 0.22 ¢/share, is bigger than any of the incumbents' net edge except the very top.

## The incumbents (makers with ≥ 200 fills)

{_md(T['by_style'])}
Two-sided makers split by the 95 % interval on their 60 s net:

{_md(wl)}
Top 25 by volume:

{_md(top_vol)}
Top 15 two-sided by USD net at 60 s:

{_md(top_two)}
Bottom 10 by USD:

{_md(bottom)}
![pickoff](../../research/competitors/makers_pickoff.png)

## The race after a Binance jump

Jump = first Binance tick at which |1 s move| crosses the threshold, 3 s refractory, Binance venue clock; the window's Up token; stale side = the ask for an
up-move, the bid for a down-move. t_touch = first top-of-book change removing the stale level, t_trade = first taker trade on the stale side; takers win if
t_trade ≤ t_touch. "touch never moved" = no change within 10 s (a 3 bp move is < ½ tick far from p = 0.5, and in the last 2 min the book is pinned).
Caveat: Polymarket ms vs Binance µs, both venue clocks, no measured offset (NTP-level). 11-06 is a partial recording day.

{_md(T['race_by_thr'])}
{_md(T['race_by_size'])}
{_md(T['race_by_phase'])}
{_md(T['race_by_spread'])}
{_md(T['race_by_day'])}
![race](../../research/competitors/race_ecdf.png)

## Where the money is left

Binance-move states over all maker fills (vol_share = share of volume in state, a60_share = share of adverse selection, M60_in = net per share in state,
M60_in_usd = net USD in state over {days} days: the negative of what a cancel in that state would have kept):

{_md(T['state_all'], nd=3)}
By level, spread and minute:

{_md(T['by_level'])}
{_md(T['by_spread'])}
{_md(T['by_minute'])}
![level spread](../../research/competitors/by_level_spread.png) ![minute](../../research/competitors/by_minute.png)

Per day: all makers' spread, net and rebate; the top 10 two-sided makers' net; the in-state net (negative = money a Binance cancel keeps):

{_md(T['by_day_edge'])}
![edge](../../research/competitors/edge_by_day.png)

## Checks

- Maker sizes sum to the print on {100*bk['maker_size_eq_print']:.0f} % of matches; maker side agrees with the stage 4 side on {100*bk['side_agrees']:.0f} %; sign test (sale at/above the prior ask, purchase at/below the bid) {100*bk['sign_ok']:.1f} %.
- Σ over wallets of net USD = Σ over fills: {ck['sum_net_equals_fills']}. All-maker a60 {bk['mean_a60_c']:.3f} ¢ and net {bk['mean_M60_c']:+.3f} ¢ reproduce D-045 / D-055 (taker tM60 = −{bk['mean_M60_c']:.3f}).
- Mean BTC pre-move against the maker over the last 1 s, all fills: {bk['mean_r_pre_1000_against_bps']:+.2f} bps (the takers' +0.25 from the other side, up to the maker-row weighting).
- {ck['makers_also_takers_ranked']} of the {ck['ranked']} ranked makers also take ≥ 100 times (taker class in the tables).

## Limits

13 days; mid as the markout reference; rebates estimated from the fee schedule, liquidity rewards invisible; one firm may run several wallets; the
"what a cancel keeps" number assumes the cancelled quote is simply not filled (no queue simulation, no re-entry); the race uses the first threshold
crossing as the jump time, so reaction times include the remainder of the move; venue clocks without a measured offset.
"""
    (out / "summary.md").write_text(md); shutil.copy(out / "summary.md", fig / "summary.md")
    print(md[:4000])
