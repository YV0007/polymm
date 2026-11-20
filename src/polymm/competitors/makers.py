"""Per-maker profiles on BTC 15m: how the incumbents quote, where they get picked off, and what a Binance-aware
quoter would have kept.

Reads reports/competitors/maker_fills.parquet (build.py); writes makers.parquet, tables/*.csv, checks.json.
Units: ¢ per share unless USD. Maker view (D-024): h spread earned, M_τ markout, a_τ = h − M_τ adverse selection.
"in-state" = BTC had moved ≥ x bps AGAINST the maker's fill over (t − Δ, t − 150 ms]: a Binance-aware maker would
have cancelled that quote (the takers study, D-055, measured the same state from the other side).
Why fill-weighted for timing and size-weighted for money: when is per decision, how much is per share.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl

from .build import STATES

MIN_FILLS = 200
B = 1000
SEED = 7
MAIN = "in_2000_1"      # Why: the state D-055 found best on the trade-off (30 % of term ② for 17 % of volume)


def _wmean(c: str) -> pl.Expr:
    return (pl.col(c) * pl.col("size")).sum() / pl.col("size").filter(pl.col(c).is_not_null()).sum()


def _usd(c: str) -> pl.Expr:
    return (pl.col(c) * pl.col("size")).sum() / 100


def _boot(num: np.ndarray, den: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    w = rng.poisson(1.0, size=(B, num.size))
    d = w @ den
    r = np.where(d > 0, (w @ num) / np.where(d > 0, d, 1), np.nan)
    return float(np.nanpercentile(r, 2.5)), float(np.nanpercentile(r, 97.5))


def _entropy(h: pl.Expr) -> pl.Expr:
    return h.value_counts().struct.field("count").cast(pl.Float64).map_batches(
        lambda s: pl.Series([float(-(p := s.to_numpy() / s.sum()) @ np.log(p) / np.log(24))]), returns_scalar=True)


def state_split(f: pl.DataFrame, st: str) -> list[pl.Expr]:
    """Volume, loss and net in / out of a Binance-move state."""
    i, o = pl.col(st), ~pl.col(st)
    return [
        (pl.col("size").filter(i).sum() / pl.col("size").sum()).alias(f"{st}_vol_share"),
        ((pl.col("size") * pl.col("a60")).filter(i).sum() / (pl.col("size") * pl.col("a60")).sum()).alias(f"{st}_a60_share"),
        ((pl.col("size") * pl.col("a60")).filter(i).sum() / pl.col("size").filter(i).sum()).alias(f"{st}_a60_in"),
        ((pl.col("size") * pl.col("a60")).filter(o).sum() / pl.col("size").filter(o).sum()).alias(f"{st}_a60_out"),
        ((pl.col("size") * pl.col("M60")).filter(i).sum() / pl.col("size").filter(i).sum()).alias(f"{st}_M60_in"),
        ((pl.col("size") * pl.col("M60")).filter(o).sum() / pl.col("size").filter(o).sum()).alias(f"{st}_M60_out"),
        ((pl.col("size") * pl.col("M60")).filter(i).sum() / 100).alias(f"{st}_M60_in_usd"),   # what cancelling would have saved (if < 0)
    ]


def profile(f: pl.DataFrame) -> pl.DataFrame:
    f = f.with_columns(pl.col("size").round(0).alias("clip"), (pl.col("tte_s") <= 120).alias("last2"))
    g = f.group_by("wallet").agg(
        pl.len().alias("fills"), pl.col("condition_id").n_unique().alias("markets"), pl.col("date").n_unique().alias("days"),
        pl.col("size").sum().alias("shares"), (pl.col("size") * pl.col("P")).sum().alias("usd"),
        _wmean("h").alias("h"), *[_wmean(f"M{k}").alias(f"M{k}") for k in (1, 5, 60)], *[_wmean(f"a{k}").alias(f"a{k}") for k in (1, 5, 60)],
        _wmean("reb").alias("reb"), _usd("M1").alias("net1_usd"), _usd("M60").alias("net60_usd"), _usd("h").alias("h_usd"), _usd("a60").alias("a60_usd"),
        _usd("reb").alias("reb_usd"), _usd("M_res").alias("res_usd"),
        pl.col("spread_c").mean().alias("spread_c"), (pl.col("spread_c") <= 1.05).mean().alias("one_tick_share"),
        (pl.col("size").filter(pl.col("level") == "touch").sum() / pl.col("size").sum()).alias("touch_share"),
        (pl.col("size").filter(pl.col("level") == "behind").sum() / pl.col("size").sum()).alias("behind_share"),
        (pl.col("size").filter(pl.col("level") == "improving").sum() / pl.col("size").sum()).alias("improving_share"),
        (pl.col("clip").value_counts(sort=True).struct.field("count").first() / pl.len()).alias("modal_clip_share"),
        pl.col("size").median().alias("size_p50"), _entropy(pl.col("hour")).alias("hours_entropy"),
        (pl.col("size").filter(pl.col("last2")).sum() / pl.col("size").sum()).alias("last2min_share"),
        pl.col("r_pre_1000").mean().alias("r_pre_1000_against"), pl.col("r_pre_5000").mean().alias("r_pre_5000_against"),
        *[e for d, x in STATES for e in state_split(f, f"in_{d}_{x}")],
    )
    im = (f.group_by("wallet", "condition_id").agg((pl.col("s") * pl.col("size")).sum().abs().alias("net"), pl.col("size").sum().alias("sz"))
          .group_by("wallet").agg((pl.col("net").sum() / pl.col("sz").sum()).alias("one_sided")))
    dp = (f.group_by("wallet", "date").agg((pl.col("size") * pl.col("M60")).sum().alias("d60"))
          .group_by("wallet").agg((pl.col("d60") > 0).sum().alias("days_pos60")))
    g = g.join(im, on="wallet", how="left").join(dp, on="wallet", how="left")
    g = g.with_columns((100 * pl.col("shares") / g["shares"].sum()).alias("vol_share_pct"),
                       pl.when(pl.col("one_sided") < 0.3).then(pl.lit("two-sided")).when(pl.col("one_sided") < 0.7).then(pl.lit("mixed"))
                         .otherwise(pl.lit("one-sided")).alias("style"))
    rng = np.random.default_rng(SEED)
    per = f.group_by("wallet", "condition_id").agg(pl.col("size").sum().alias("sz"), (pl.col("size") * pl.col("M60")).sum().alias("s60"),
                                                   (pl.col("size") * pl.col("M1")).sum().alias("s1"))
    rows = []
    for (wal,), gg in per.filter(pl.col("wallet").is_in(g.filter(pl.col("fills") >= MIN_FILLS)["wallet"].implode())).group_by("wallet"):
        sz = gg["sz"].to_numpy()
        lo60, hi60 = _boot(gg["s60"].to_numpy(), sz, rng)
        lo1, hi1 = _boot(gg["s1"].to_numpy(), sz, rng)
        rows.append((wal, lo1, hi1, lo60, hi60))
    ci = pl.DataFrame(rows, schema=["wallet", "M1_lo", "M1_hi", "M60_lo", "M60_hi"], orient="row")
    return g.join(ci, on="wallet", how="left")


def by_slice(f: pl.DataFrame, key: pl.Expr, name: str) -> pl.DataFrame:
    tot = f["size"].sum()
    return (f.with_columns(key.alias(name)).group_by(name).agg(
        pl.len().alias("fills"), (100 * pl.col("size").sum() / tot).alias("vol_pct"), _wmean("h").alias("h"), _wmean("M1").alias("M1"),
        _wmean("M60").alias("M60"), _wmean("a1").alias("a1"), _wmean("a60").alias("a60"), _wmean("reb").alias("reb"), _usd("M60").alias("net60_usd"),
        _usd("reb").alias("reb_usd"), (pl.col("size").filter(pl.col(MAIN)).sum() / pl.col("size").sum()).alias("in_state_vol_share"),
        ((pl.col("size") * pl.col("a60")).filter(pl.col(MAIN)).sum() / (pl.col("size") * pl.col("a60")).sum()).alias("in_state_a60_share"),
        ((pl.col("size") * pl.col("M60")).filter(~pl.col(MAIN)).sum() / pl.col("size").filter(~pl.col(MAIN)).sum()).alias("M60_out_of_state"))
        .sort(name))


def by_day_edge(f: pl.DataFrame, w: pl.DataFrame) -> pl.DataFrame:
    """Per day: all makers' spread, net, rebate (USD); the top two-sided makers' net; what the Binance cancel state
    cost everyone (the in-state net at 60 s, negative = money a cancel would have kept) and the spread forgone."""
    top = w.filter((pl.col("style") == "two-sided") & (pl.col("fills") >= 2000)).sort("net60_usd", descending=True).head(10)["wallet"].implode()
    return f.group_by("date").agg(
        _usd("h").alias("spread_usd"), _usd("M60").alias("net60_usd"), _usd("reb").alias("reb_usd"),
        (pl.col("size") * pl.col("M60")).filter(pl.col("wallet").is_in(top)).sum().truediv(100).alias("top10_twosided_net60_usd"),
        (pl.col("size") * pl.col("reb")).filter(pl.col("wallet").is_in(top)).sum().truediv(100).alias("top10_twosided_reb_usd"),
        (pl.col("size") * pl.col("M60")).filter(pl.col(MAIN)).sum().truediv(100).alias("in_state_net60_usd"),
        (pl.col("size") * pl.col("h")).filter(pl.col(MAIN)).sum().truediv(100).alias("in_state_spread_usd"),
        (pl.col("size").filter(pl.col(MAIN)).sum() / pl.col("size").sum()).alias("in_state_vol_share"),
    ).sort("date")


def run(out: Path) -> dict:
    f = pl.read_parquet(out / "maker_fills.parquet")
    w = profile(f)
    tk = Path("reports/takers/wallets.parquet")
    if tk.exists():
        t = pl.read_parquet(tk).select("wallet", pl.col("cls").alias("taker_cls"), pl.col("fills").alias("taker_fills"), pl.col("a60_usd").alias("taker_a60_usd"))
        w = w.join(t, on="wallet", how="left")
    pp = Path("reports/participants/wallets.parquet")
    if pp.exists():
        p = pl.read_parquet(pp).select("wallet", pl.col("style").alias("style_d045"), pl.col("net60_c").alias("net60_c_d045"))
        w = w.join(p, on="wallet", how="left")
    w.write_parquet(out / "makers.parquet")
    (out / "tables").mkdir(exist_ok=True)
    tabs = {
        "by_level": by_slice(f, pl.col("level"), "level"),
        "by_spread": by_slice(f, pl.when(pl.col("spread_c") <= 1.05).then(pl.lit("1 tick")).when(pl.col("spread_c") <= 2.05).then(pl.lit("2 ticks")).otherwise(pl.lit("3+ ticks")), "spread"),
        "by_minute": by_slice(f, pl.col("minute").clip(0, 14), "minute"),
        "by_style": by_slice(f.join(w.select("wallet", "style"), on="wallet", how="left"), pl.col("style").fill_null("small"), "style"),
        "by_day_edge": by_day_edge(f, w),
        "state_all": pl.DataFrame([{"state": f"in_{d}_{x}", **{k: float(v) for k, v in zip(
            ["vol_share", "a60_share", "a60_in", "a60_out", "M60_in", "M60_out", "M60_in_usd"],
            f.select(state_split(f, f"in_{d}_{x}")).row(0))}} for d, x in STATES]),
    }
    for k, t in tabs.items():
        t.write_csv(out / "tables" / f"{k}.csv")
    ranked = w.filter(pl.col("fills") >= MIN_FILLS)
    two = ranked.filter(pl.col("style") == "two-sided")
    checks = {"maker_fills": f.height, "wallets": w.height, "ranked": ranked.height, "ranked_vol_pct": round(float(ranked["vol_share_pct"].sum()), 1),
              "two_sided": two.height, "two_sided_vol_pct": round(float(two["vol_share_pct"].sum()), 1),
              "two_sided_net60_usd": round(float(two["net60_usd"].sum()), 0), "two_sided_reb_usd": round(float(two["reb_usd"].sum()), 0),
              "all_net60_usd": round(float(w["net60_usd"].sum()), 0), "all_spread_usd": round(float(w["h_usd"].sum()), 0),
              "all_a60_usd": round(float(w["a60_usd"].sum()), 0), "all_reb_usd": round(float(w["reb_usd"].sum()), 0),
              "sum_net_equals_fills": bool(abs(float(w["net60_usd"].sum()) - float((f["M60"] * f["size"]).sum() / 100)) < 1),
              "makers_also_takers_ranked": int((ranked["taker_fills"].fill_null(0) >= 100).sum()) if "taker_fills" in ranked.columns else None}
    (out / "checks.json").write_text(json.dumps(checks, indent=1))
    return checks
