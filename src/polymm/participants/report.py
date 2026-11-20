"""Per-wallet league table of BTC 15m makers: who earns from spread minus adverse selection.

Reads reports/participants/maker_fills.parquet (makers.py) and writes
    wallets.parquet   one row per maker wallet (all wallets; the ranking uses >= MIN_FILLS)
    summary.md        quantiles, top / bottom 10, persistence, checks
    checks.json       the numbers behind the checks

Headline horizon: 60 s (D-024), with 1 s beside it (stage 4's tau*). Counted P&L = terms 1 + 2,
the markout; the rebate is shown as an estimate; resolution P&L is shown, never counted (D-039).

Why intervals by MARKET (15-minute window) and not by fill: fills of one wallet inside one window
share the same price path, so they are not independent; resampling whole windows keeps that
dependence in the interval. Days would be the safer cluster but give only 9 resamples per wallet.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl

MIN_FILLS = 200
B = 1000
TAUS = (1, 5, 60)
H1_DAYS = ("2026-11-06", "2026-11-07", "2026-11-08", "2026-11-09", "2026-11-10")
SEED = 7


def _boot_ci(num: np.ndarray, den: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    """95 % interval of sum(num) / sum(den) with whole markets resampled (Poisson bootstrap).
    Why Poisson weights: each market gets a Poisson(1) count, which approximates resampling with
    replacement and vectorises to one matrix product per wallet."""
    w = rng.poisson(1.0, size=(B, num.size))
    d = w @ den
    r = np.where(d > 0, (w @ num) / np.where(d > 0, d, 1), np.nan)
    return float(np.nanpercentile(r, 2.5)), float(np.nanpercentile(r, 97.5))


def wallet_table(f: pl.DataFrame, takers: pl.DataFrame | None) -> pl.DataFrame:
    sw = lambda c: (pl.col("size") * pl.col(c)).sum() / pl.col("size").sum()
    usd = lambda c: (pl.col("size") * pl.col(c)).sum() / 100
    w = f.group_by("wallet").agg(
        pl.len().alias("fills"), pl.col("condition_id").n_unique().alias("markets"), pl.col("date").n_unique().alias("days"),
        pl.col("size").sum().alias("shares"), (pl.col("size") * pl.col("mk_price")).sum().alias("usd_volume"),
        sw("h").alias("h_c"), *[sw(f"a{k}").alias(f"a{k}_c") for k in TAUS], *[sw(f"M{k}").alias(f"net{k}_c") for k in TAUS],
        sw("reb").alias("reb_c"), *[usd(f"M{k}").alias(f"net{k}_usd") for k in TAUS], usd("h").alias("h_usd"),
        usd("reb").alias("reb_usd"), usd("M_res").alias("res_usd"),
        (pl.col("size") * (pl.col("tte_s") <= 120)).sum().alias("_last2"),
    ).with_columns((pl.col("_last2") / pl.col("shares")).alias("last2min_share")).drop("_last2")
    # one-sidedness: per (wallet, market) |net YES bought| / shares, volume-weighted over markets.
    # 0 = bought and sold equally in every window (a market maker), 1 = only one direction (a bettor
    # whose limit orders happened to rest).
    im = (f.group_by("wallet", "condition_id").agg((pl.col("s") * pl.col("size")).sum().abs().alias("net"), pl.col("size").sum().alias("sz"))
          .group_by("wallet").agg((pl.col("net").sum() / pl.col("sz").sum()).alias("one_sided")))
    w = w.join(im, on="wallet", how="left")
    # robustness without any interval maths: on how many of its active days was the wallet up at 60 s
    dp = (f.group_by("wallet", "date").agg((pl.col("size") * pl.col("M60")).sum().alias("d"))
          .group_by("wallet").agg((pl.col("d") > 0).sum().alias("days_pos")))
    w = w.join(dp, on="wallet", how="left").with_columns(
        # Why these cut-offs: below 0.3 the wallet bought and sold within the same windows most of
        # the time (quoting both sides); above 0.7 it almost only added to one side (a bettor)
        pl.when(pl.col("one_sided") < 0.3).then(pl.lit("two-sided"))
          .when(pl.col("one_sided") < 0.7).then(pl.lit("mixed")).otherwise(pl.lit("one-sided")).alias("style"))
    tot = w["shares"].sum()
    w = w.with_columns((100 * pl.col("shares") / tot).alias("vol_share_pct"))
    if takers is not None and takers.height:
        tk = takers.group_by("wallet").agg(pl.col("taker_size").sum().alias("taker_shares"))
        w = (w.join(tk, on="wallet", how="left").with_columns(pl.col("taker_shares").fill_null(0))
             .with_columns((pl.col("taker_shares") / (pl.col("taker_shares") + pl.col("shares"))).alias("taker_share")))
    # intervals for the ranked wallets
    rng = np.random.default_rng(SEED)
    per_mkt = f.group_by("wallet", "condition_id").agg(pl.col("size").sum().alias("sz"),
                                                       *[(pl.col("size") * pl.col(f"M{k}")).sum().alias(f"sM{k}") for k in (1, 60)])
    ci = []
    ranked = set(w.filter(pl.col("fills") >= MIN_FILLS)["wallet"].to_list())
    for (wal,), g in per_mkt.filter(pl.col("wallet").is_in(list(ranked))).group_by("wallet"):
        den = g["sz"].to_numpy()
        lo1, hi1 = _boot_ci(g["sM1"].to_numpy(), den, rng)
        lo60, hi60 = _boot_ci(g["sM60"].to_numpy(), den, rng)
        ci.append({"wallet": wal, "net1_lo": lo1, "net1_hi": hi1, "net60_lo": lo60, "net60_hi": hi60})
    w = w.join(pl.DataFrame(ci), on="wallet", how="left") if ci else w
    return w.sort("net60_usd", descending=True)


def persistence(f: pl.DataFrame) -> dict:
    """Does the ranking repeat? Rank wallets on days 1-5, check them on days 6-9."""
    half = pl.when(pl.col("date").is_in(list(H1_DAYS))).then(pl.lit("h1")).otherwise(pl.lit("h2"))
    g = (f.with_columns(half.alias("half")).group_by("wallet", "half")
         .agg(pl.len().alias("n"), ((pl.col("size") * pl.col("M60")).sum() / pl.col("size").sum()).alias("c"),
              ((pl.col("size") * pl.col("M60")).sum() / 100).alias("usd")))
    p = g.pivot(on="half", index="wallet", values=["n", "c", "usd"]).drop_nulls()
    p = p.filter((pl.col("n_h1") >= 100) & (pl.col("n_h2") >= 100))
    rho = p.select(pl.corr("c_h1", "c_h2", method="spearman")).item() if p.height > 2 else None
    top = p.sort("usd_h1", descending=True).head(10)
    bot = p.sort("usd_h1").head(10)
    return {"wallets_in_both_halves": p.height, "spearman_cents_h1_h2": None if rho is None else round(rho, 3),
            "top10_h1": {"usd_h1": round(top["usd_h1"].sum(), 1), "usd_h2": round(top["usd_h2"].sum(), 1),
                         "positive_in_h2": int((top["usd_h2"] > 0).sum())},
            "bottom10_h1": {"usd_h1": round(bot["usd_h1"].sum(), 1), "usd_h2": round(bot["usd_h2"].sum(), 1),
                            "positive_in_h2": int((bot["usd_h2"] > 0).sum())},
            "positive_h1_positive_h2": int(((p["c_h1"] > 0) & (p["c_h2"] > 0)).sum()),
            "positive_h1": int((p["c_h1"] > 0).sum())}


def reproduce_stage4(f: pl.DataFrame) -> pl.DataFrame:
    """Check 1: all makers together must give the stage 4 average on the same prints.
    The stage 4 row prices the whole print at the print price; ours prices each maker at its own
    price, so the two differ only where a sweep filled makers at different levels."""
    ours = f.group_by("date").agg(*[((pl.col("size") * pl.col(f"M{k}")).sum() / pl.col("size").sum()).alias(f"ours_M{k}") for k in (1, 60)])
    pr = f.unique(subset=["tx_hash"])
    s4 = pr.group_by("date").agg(*[((pl.col("print_size") * pl.col(f"M{k}_mid")).sum() / pl.col("print_size").sum()).alias(f"stage4_M{k}") for k in (1, 60)],
                                 pl.len().alias("prints"))
    return ours.join(s4, on="date").sort("date")


def _short(a: str) -> str:
    return f"{a[:6]}…{a[-4:]}"


def _fmt_table(df: pl.DataFrame) -> str:
    cols = df.columns
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in df.iter_rows():
        lines.append("| " + " | ".join(f"{v:,.2f}" if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else str(v) for v in r) + " |")
    return "\n".join(lines)


def report(out: Path) -> None:
    f = pl.read_parquet(out / "maker_fills.parquet")
    tk = pl.read_parquet(out / "taker_fills.parquet") if (out / "taker_fills.parquet").exists() else None
    bc = json.loads((out / "build_checks.json").read_text())
    f = f.filter(pl.col("M60").is_not_null() & pl.col("M1").is_not_null())
    w = wallet_table(f, tk)
    w.write_parquet(out / "wallets.parquet")
    r = w.filter(pl.col("fills") >= MIN_FILLS)
    qs = (0.1, 0.25, 0.5, 0.75, 0.9)
    quant = pl.DataFrame({"quantile": [f"p{int(q * 100)}" for q in qs],
                          **{c: [float(r[c].quantile(q, "linear")) for q in qs]
                             for c in ("net1_c", "net60_c", "h_c", "a60_c", "net60_usd", "reb_usd", "fills")}})
    agg = f.select(pl.len().alias("fills"), pl.col("size").sum().alias("shares"), *[((pl.col("size") * pl.col(c)).sum() / pl.col("size").sum()).alias(c)
                                                                                   for c in ("h", "a1", "a60", "M1", "M5", "M60", "reb")])
    pers = persistence(f)
    rep = reproduce_stage4(f)
    by_style = (r.group_by("style").agg(
        pl.len().alias("wallets"), pl.col("vol_share_pct").sum().alias("vol_share_pct"),
        ((pl.col("shares") * pl.col("net1_c")).sum() / pl.col("shares").sum()).alias("net1_c"),
        ((pl.col("shares") * pl.col("net60_c")).sum() / pl.col("shares").sum()).alias("net60_c"),
        pl.col("net60_usd").sum().alias("net60_usd"), pl.col("reb_usd").sum().alias("reb_usd"),
        (pl.col("net60_lo") > 0).sum().alias("ci_above_0"), (pl.col("net60_hi") < 0).sum().alias("ci_below_0"),
    ).sort("style", descending=True))
    mm = r.filter((pl.col("style") == "two-sided") & (pl.col("days") >= 5)).sort("net60_usd", descending=True)
    two = w.filter(pl.col("style") == "two-sided")["wallet"].implode()
    pers_two = persistence(f.filter(pl.col("wallet").is_in(two)))
    # concentration of maker volume and of maker profit
    top_share = lambda n: float(w.sort("shares", descending=True).head(n)["shares"].sum() / w["shares"].sum())
    pos = r.filter(pl.col("net60_usd") > 0)
    checks = {
        "build": bc, "ranked_wallets": r.height, "ranked_vol_share": round(float(r["shares"].sum() / w["shares"].sum()), 4),
        "positive_point_60": int((r["net60_c"] > 0).sum()), "positive_ci_60": int((r["net60_lo"] > 0).sum()),
        "negative_ci_60": int((r["net60_hi"] < 0).sum()),
        "positive_point_1": int((r["net1_c"] > 0).sum()), "positive_ci_1": int((r["net1_lo"] > 0).sum()),
        "negative_ci_1": int((r["net1_hi"] < 0).sum()),
        "positive_usd_60_total": round(float(pos["net60_usd"].sum()), 1),
        "negative_usd_60_total": round(float(r.filter(pl.col("net60_usd") <= 0)["net60_usd"].sum()), 1),
        "maker_vol_top1_5_10_20": [round(top_share(n), 3) for n in (1, 5, 10, 20)],
        "persistence": pers, "persistence_two_sided": pers_two,
        "days": sorted(f["date"].unique().to_list()),
    }
    (out / "checks.json").write_text(json.dumps(checks, indent=1, default=str))
    show = ["wallet", "style", "fills", "days", "days_pos", "vol_share_pct", "one_sided", "taker_share", "h_c", "a60_c", "net1_c", "net60_c",
            "net60_lo", "net60_hi", "net60_usd", "reb_usd", "res_usd"]
    show = [c for c in show if c in r.columns]
    fmt = lambda d: d.select(show).with_columns(pl.col("wallet").map_elements(_short, return_dtype=pl.Utf8))
    # transactions for Yehor to look up on Polygonscan: the largest fills of the top two-sided maker
    # (the market-making question is about them; the overall #1 can be a one-day bettor)
    topw = mm["wallet"][0] if mm.height else r["wallet"][0]
    sample = (f.filter(pl.col("wallet") == topw).sort("size", descending=True).head(5)
              .select(pl.from_epoch(pl.col("t_recv"), time_unit="ns").dt.strftime("%Y-%m-%d %H:%M:%S").alias("time_utc"),
                      "tx_hash", "mk_side", "mk_price", pl.col("size").round(2), pl.col("M60").round(2).alias("markout60_c")))
    md = [
        "# BTC 15m makers by wallet: who earns from spread minus adverse selection",
        "",
        f"Days: {checks['days'][0]} → {checks['days'][-1]} ({len(checks['days'])} days). Source: Polymarket Data API trades "
        "(both sides, wallets) joined to our recorded book (stage 4 markout tables). Ranked: wallets with "
        f"≥ {MIN_FILLS} maker fills ({r.height} wallets, {100 * checks['ranked_vol_share']:.1f} % of maker volume).",
        "",
        "Units: ¢ per share unless marked USD. net_τ = spread earned − adverse selection after τ s (terms ① + ②), before rebates "
        "and rewards. reb = estimated maker rebate (not counted). res = P&L held to resolution (shown, not counted, D-039).",
        "",
        "## All makers together",
        _fmt_table(agg),
        "",
        "## Across ranked wallets (quantiles)",
        _fmt_table(quant),
        "",
        f"Positive at 60 s: {checks['positive_point_60']} point estimates, {checks['positive_ci_60']} with the 95 % interval above 0, "
        f"{checks['negative_ci_60']} with it below 0. At 1 s: {checks['positive_point_1']} / {checks['positive_ci_1']} / {checks['negative_ci_1']}.",
        f"Winners' total {checks['positive_usd_60_total']:,} USD, losers' total {checks['negative_usd_60_total']:,} USD (60 s).",
        "",
        "## By trading style (ranked wallets)",
        "one_sided = |net YES bought| / shares per 15-min window, volume-weighted: two-sided < 0.3, mixed 0.3–0.7, one-sided ≥ 0.7.",
        "",
        _fmt_table(by_style),
        "",
        f"## Two-sided makers active ≥ 5 days ({mm.height} wallets), top 10 by USD at 60 s",
        _fmt_table(fmt(mm.head(10))),
        "",
        "## Top 10 by USD at 60 s",
        _fmt_table(fmt(r.head(10))),
        "",
        "## Bottom 10 by USD at 60 s",
        _fmt_table(fmt(r.tail(10).reverse())),
        "",
        "## Persistence: ranked on days 1–5, checked on days 6–9",
        "```json", json.dumps(pers, indent=1), "```",
        "",
        "Two-sided makers only:",
        "```json", json.dumps(pers_two, indent=1), "```",
        "",
        "## Check 1: all makers reproduce the stage 4 average (¢ per share)",
        _fmt_table(rep),
        "",
        "## Check 2: five transactions to look up (largest fills of the top wallet)",
        f"Wallet `{topw}` — https://polymarket.com/profile/{topw}",
        "",
        _fmt_table(sample),
        "",
        "Look up each hash on https://polygonscan.com/tx/<hash>: the wallet should appear as a maker with this size and price.",
        "",
        "## Build checks",
        "```json", json.dumps(bc, indent=1), "```",
    ]
    (out / "summary.md").write_text("\n".join(md))
    print("\n".join(md))
