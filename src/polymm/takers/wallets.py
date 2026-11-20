"""Per-wallet taker profiles for BTC 15m: toxicity, timing against Binance, taxonomy, concentration, filterability.

Reads reports/takers/fills.parquet (build.py) and writes
    wallets.parquet          one row per taker wallet (profile, intervals, class)
    tables/*.csv             taxonomy summary, k-means clusters, concentration, cancel-rule curve, persistence, reaction times
    checks.json              the numbers behind the checks

Units: ¢ per share unless marked USD or bps. Taker markout tM_τ = 100 d (m_τ − P): what the taker
is up τ s after the fill against the mid; the maker's adverse selection on that fill is a_τ = tM_τ − t_h
(the taker's gain plus the half-spread the taker paid; t_h = −h is negative), so Σ size · a_τ over a wallet's fills is the
money that wallet took out of the makers' term ② (D-045's quantity, by counterparty).

Why fill-weighted means for the timing curves and size-weighted for the money: WHEN a wallet trades is
a property of each decision, HOW MUCH it extracts is a property of each share.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl

from .build import POST_MS, PRE_MS

MIN_FILLS = 100          # Why: below this the 1 s interval is too wide to classify; the wallet still counts in the totals
B = 1000                 # bootstrap resamples
SEED = 7
K = 5                    # k-means clusters
TOXIC_BPS = 3.0          # a mean pre-move of 3 bps in the taker's direction ≈ 1 ¢ of fair value at p = 0.5, 15 min
FILTER_X = (1, 2, 3, 5, 8, 12)         # bps thresholds of the cancel rule
FILTER_D = (250, 500, 1000, 2000, 5000)  # look-back windows of the cancel rule, ms
TOXIC = ["sniper", "follower", "anticipator", "informed_other"]
LAT_MS = 150             # Why: a rule needs the Binance print to reach us and the cancel to reach Polymarket; S1's dead time


def _wmean(c: str, w: str = "size") -> pl.Expr:
    return (pl.col(c) * pl.col(w)).sum() / pl.col(w).filter(pl.col(c).is_not_null()).sum()


def _usd(c: str) -> pl.Expr:
    return (pl.col(c) * pl.col("size")).sum() / 100


def _boot(num: np.ndarray, den: np.ndarray, rng: np.random.Generator) -> tuple[float, float]:
    """95 % interval of Σnum / Σden with whole 15-min markets resampled (Poisson bootstrap, D-045)."""
    w = rng.poisson(1.0, size=(B, num.size))
    d = w @ den
    r = np.where(d > 0, (w @ num) / np.where(d > 0, d, 1), np.nan)
    return float(np.nanpercentile(r, 2.5)), float(np.nanpercentile(r, 97.5))


def _entropy_hours(h: pl.Expr) -> pl.Expr:
    # Why: a wallet active round the clock (bot) spreads its fills over 24 hours; a person clusters in a few
    return h.value_counts().struct.field("count").cast(pl.Float64).map_batches(
        lambda s: pl.Series([float(-(p := s.to_numpy() / s.sum()) @ np.log(p) / np.log(24))]), returns_scalar=True)


def profile(f: pl.DataFrame) -> pl.DataFrame:
    f = f.filter(pl.col("wallet").is_not_null()).with_columns(
        (pl.col("tM1") - pl.col("t_h")).alias("a1"), (pl.col("tM5") - pl.col("t_h")).alias("a5"), (pl.col("tM60") - pl.col("t_h")).alias("a60"),
        (pl.col("tte_s") <= 120).alias("last2"), (pl.col("r_pre_1000") >= 5).alias("after_move"),
        pl.col("size").round(0).alias("clip"))
    g = f.group_by("wallet").agg(
        pl.len().alias("fills"), pl.col("order_key").n_unique().alias("orders"), pl.col("condition_id").n_unique().alias("markets"),
        pl.col("date").n_unique().alias("days"), pl.col("date").min().alias("first_day"), pl.col("date").max().alias("last_day"),
        pl.col("size").sum().alias("shares"), pl.col("usd").sum().alias("usd"),
        _wmean("t_h").alias("t_h"), *[_wmean(f"tM{k}").alias(f"tM{k}") for k in (1, 2, 5, 10, 30, 60)],
        *[_wmean(f"a{k}").alias(f"a{k}") for k in (1, 5, 60)], _wmean("tM1_fair").alias("tM1_fair"), _wmean("tM60_fair").alias("tM60_fair"),
        _wmean("gap0_c").alias("gap0_c"), _wmean("tM_res").alias("tM_res"),
        _usd("tM1").alias("tM1_usd"), _usd("tM60").alias("tM60_usd"), _usd("a1").alias("a1_usd"), _usd("a60").alias("a60_usd"),
        _usd("fee_c").alias("fee_usd"), _usd("tM_res").alias("res_usd"),
        *[pl.col(f"r_pre_{m}").mean().alias(f"r_pre_{m}") for m in PRE_MS],
        *[pl.col(f"r_post_{m}").mean().alias(f"r_post_{m}") for m in POST_MS],
        pl.col("after_move").mean().alias("after_move_share"),
        pl.col("size").median().alias("size_p50"), pl.col("order_size").median().alias("order_size_p50"),
        (pl.col("clip").value_counts(sort=True).struct.field("count").first() / pl.len()).alias("modal_clip_share"),
        (pl.col("order_levels") > 1).mean().alias("sweep_share"), pl.col("order_levels").mean().alias("order_levels"),
        (pl.col("size") * pl.col("last2")).sum().alias("_l2"), _entropy_hours(pl.col("hour")).alias("hours_entropy"),
        pl.col("minute").mean().alias("minute_mean"), pl.col("spread_c").mean().alias("spread_c"),
        pl.col("size_vs_touch").median().alias("size_vs_touch_p50"), pl.col("P").mean().alias("P_mean"),
    ).with_columns((pl.col("_l2") / pl.col("shares")).alias("last2min_share")).drop("_l2")
    # one-sidedness per market: a bettor adds to one side inside a window, an arb flips with BTC
    im = (f.group_by("wallet", "condition_id").agg((pl.col("taker_dir") * pl.col("size")).sum().abs().alias("net"), pl.col("size").sum().alias("sz"))
          .group_by("wallet").agg((pl.col("net").sum() / pl.col("sz").sum()).alias("one_sided")))
    g = g.join(im, on="wallet", how="left")
    # inter-arrival between the wallet's own orders, median seconds (same day)
    ia = (f.unique(subset=["wallet", "order_key"]).sort("t_exch_ms").with_columns(
        (pl.col("t_exch_ms").diff().over("wallet", "date") / 1000).alias("dt"))
          .group_by("wallet").agg(pl.col("dt").median().alias("interarrival_s_p50")))
    g = g.join(ia, on="wallet", how="left")
    # days the wallet was up at 1 s and at 60 s (robustness without interval maths)
    dp = (f.group_by("wallet", "date").agg((pl.col("size") * pl.col("tM1")).sum().alias("d1"), (pl.col("size") * pl.col("tM60")).sum().alias("d60"))
          .group_by("wallet").agg((pl.col("d1") > 0).sum().alias("days_pos1"), (pl.col("d60") > 0).sum().alias("days_pos60")))
    g = g.join(dp, on="wallet", how="left")
    tot = g["shares"].sum()
    g = g.with_columns((100 * pl.col("shares") / tot).alias("vol_share_pct"))
    # reaction time per wallet: on the fills that followed a BTC move (r_pre_2000 >= TOXIC_BPS), the median over
    # fills of the smallest window Δ that already holds 80 % of the 2 s move. Why conditional on a move: averaged
    # over all fills the pre-move curve is diluted by fills that followed no move, and its half-point says nothing
    # about speed. Why relative to the other classes: the shape of a BTC move is the same for everyone, so only
    # the DIFFERENCE between classes is a reaction time.
    g = g.join(fill_reaction(f).group_by("wallet").agg(pl.col("fill_react_ms").median().alias("react_ms_80"),
                                                        pl.len().alias("fills_after_move")), on="wallet", how="left")
    # intervals for the classifiable wallets
    rng = np.random.default_rng(SEED)
    per_mkt = f.group_by("wallet", "condition_id").agg(
        pl.col("size").sum().alias("sz"), pl.len().alias("n"),
        (pl.col("size") * pl.col("tM1")).sum().alias("s1"), (pl.col("size") * pl.col("tM60")).sum().alias("s60"),
        pl.col("r_pre_1000").sum().alias("sp1"), pl.col("r_post_1000").sum().alias("sq1"), pl.col("r_post_5000").sum().alias("sq5"))
    ranked = g.filter(pl.col("fills") >= MIN_FILLS)["wallet"].to_list()
    rows = []
    for (wal,), gg in per_mkt.filter(pl.col("wallet").is_in(ranked)).group_by("wallet"):
        sz, n = gg["sz"].to_numpy(), gg["n"].to_numpy().astype(float)
        lo1, hi1 = _boot(gg["s1"].to_numpy(), sz, rng)
        lo60, hi60 = _boot(gg["s60"].to_numpy(), sz, rng)
        plo, phi = _boot(gg["sp1"].to_numpy(), n, rng)
        qlo, qhi = _boot(gg["sq1"].to_numpy(), n, rng)
        q5lo, q5hi = _boot(gg["sq5"].to_numpy(), n, rng)
        rows.append((wal, lo1, hi1, lo60, hi60, plo, phi, qlo, qhi, q5lo, q5hi))
    ci = pl.DataFrame(rows, schema=["wallet", "tM1_lo", "tM1_hi", "tM60_lo", "tM60_hi", "r_pre_1000_lo", "r_pre_1000_hi",
                                    "r_post_1000_lo", "r_post_1000_hi", "r_post_5000_lo", "r_post_5000_hi"], orient="row")
    return g.join(ci, on="wallet", how="left")


def classify(w: pl.DataFrame) -> pl.DataFrame:
    """Rule-based taxonomy. Why the 60 s interval decides "informed": a large taker order moves the mid
    itself, so a positive 1 s markout can be the taker's own impact; by 60 s impact has reverted and
    what is left is information. The 1 s markout and the Binance curves then say HOW the wallet is informed.
    Why rules before clusters: each class is a sentence a desk understands and can act on."""
    informed = pl.col("tM60_lo") > 0
    bleeding = pl.col("tM60_hi") < 0
    impact = (pl.col("tM1_lo") > 0) & (pl.col("tM60_hi") < 0)      # wins at 1 s, loses at 60 s: own impact, then reversal
    moved_before = pl.col("r_pre_1000_lo") > 0                    # BTC already moved in their direction (last 1 s)
    moves_after = pl.col("r_post_5000_lo") > 0                    # BTC moves in their direction in the next 5 s
    fast = pl.col("react_ms_80") <= 500
    cls = (pl.when(pl.col("fills") < MIN_FILLS).then(pl.lit("small"))
           .when(informed & moved_before & fast).then(pl.lit("sniper"))        # BTC moved, book stale, hit within ~1 s
           .when(informed & moved_before).then(pl.lit("follower"))             # BTC moved seconds ago, still profitable
           .when(informed & moves_after).then(pl.lit("anticipator"))           # BTC moves AFTER they trade
           .when(informed).then(pl.lit("informed_other"))
           .when(impact).then(pl.lit("impact"))
           .when(bleeding).then(pl.lit("noise"))                                # pays the spread, no information
           .otherwise(pl.lit("flat")))
    return w.with_columns(cls.alias("cls"))


def kmeans(w: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Plain k-means in numpy on standardised ex-ante behaviour + markouts, 20 restarts, best inertia.
    Why no sklearn: not a dependency of the repo; k-means is ten lines and the point is a second, rule-free look."""
    feats = ["tM1", "tM60", "r_pre_300", "r_pre_1000", "r_pre_5000", "r_pre_60000", "r_post_1000", "r_post_5000", "after_move_share", "react_ms_80",
             "modal_clip_share", "sweep_share", "last2min_share", "one_sided", "hours_entropy", "size_p50", "interarrival_s_p50", "fills"]
    x = w.filter(pl.col("fills") >= MIN_FILLS)
    X = x.select(feats).with_columns(pl.col("size_p50", "interarrival_s_p50", "fills").log1p()).fill_null(0).fill_nan(0).to_numpy().astype(float)
    X = np.nan_to_num(X)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    Z = (X - mu) / sd
    rng = np.random.default_rng(SEED)
    best = (np.inf, None)
    for _ in range(20):
        C = Z[rng.choice(len(Z), K, replace=False)]
        for _ in range(100):
            lab = np.argmin(((Z[:, None, :] - C[None]) ** 2).sum(-1), axis=1)
            C_new = np.vstack([Z[lab == k].mean(0) if (lab == k).any() else C[k] for k in range(K)])
            if np.allclose(C_new, C):
                break
            C = C_new
        inertia = ((Z - C[lab]) ** 2).sum()
        if np.isfinite(inertia) and inertia < best[0]:
            best = (inertia, lab.copy())
    lab = best[1]
    x = x.with_columns(pl.Series("cluster", lab))
    cent = x.group_by("cluster").agg(pl.len().alias("wallets"), pl.col("vol_share_pct").sum(), *[pl.col(c).mean() for c in feats],
                                     pl.col("a1_usd").sum(), pl.col("cls").mode().first().alias("cls_mode")).sort("cluster")
    return x.select("wallet", "cluster"), cent


def concentration(w: pl.DataFrame, f: pl.DataFrame) -> pl.DataFrame:
    """Share of the makers' total adverse selection (Σ size · a_τ, USD) taken by the top-k taker wallets, and the
    counterfactual: what the average maker would net at 60 s if those k wallets' fills had not happened."""
    ff = f.filter(pl.col("wallet").is_not_null()).select("wallet", "size", "tM60", "t_h")
    rows = []
    for col in ("a1_usd", "a60_usd"):
        s = w.sort(col, descending=True)
        total = float(s[col].sum())
        pos = float(s.filter(pl.col(col) > 0)[col].sum())
        cum = np.cumsum(s[col].to_numpy())
        cumv = np.cumsum(s["shares"].to_numpy()) / float(s["shares"].sum())
        for k in (0, 1, 3, 5, 10, 20, 50, 100, 300):
            if k > len(s):
                continue
            rest = ff.filter(~pl.col("wallet").is_in(s["wallet"].head(k).implode()))
            net = float(-(rest["tM60"] * rest["size"]).sum() / rest["size"].sum())
            a60 = float(-((rest["tM60"] - rest["t_h"]) * rest["size"]).sum() / rest["size"].sum())
            c = cum[k - 1] if k else 0.0
            cv = cumv[k - 1] if k else 0.0
            rows.append((col, k, round(c, 0), round(100 * c / total, 1), round(100 * c / pos, 1), round(100 * cv, 1),
                         round(net, 3), round(-a60, 3)))
    return pl.DataFrame(rows, schema=["measure", "top_k", "usd", "pct_of_total", "pct_of_positive", "pct_of_volume",
                                      "maker_net60_ex_topk_c", "maker_a60_ex_topk_c"], orient="row")


def filter_curve(f: pl.DataFrame, w: pl.DataFrame) -> pl.DataFrame:
    """The maker's cancel rule, measured: if BTC moved ≥ x bps in the direction that makes the hit quote stale
    during the last Δ ms, ending LAT_MS before the fill (so the rule is implementable), how much of the adverse
    selection and how much of the volume would the maker have avoided by not being there?"""
    f = f.filter(pl.col("wallet").is_not_null()).join(w.select("wallet", "cls"), on="wallet", how="left").with_columns(
        (pl.col("tM1") - pl.col("t_h")).alias("a1"), (pl.col("tM60") - pl.col("t_h")).alias("a60"))
    tot_a1, tot_a60, tot_sz = (f["a1"] * f["size"]).sum() / 100, (f["a60"] * f["size"]).sum() / 100, f["size"].sum()
    tox_sz = f.filter(pl.col("cls").is_in(TOXIC))["size"].sum()
    rows = []
    for dm in FILTER_D:
        # move over (t-Δ, t-LAT]: r_pre_Δ − r_pre_LAT, both relative to S_t, so the difference is exactly that window
        mv = pl.col(f"r_pre_{dm}") - pl.col(f"r_pre_{LAT_MS}")
        for x in FILTER_X:
            st = f.with_columns((mv >= x).alias("in"))
            i = st.filter(pl.col("in"))
            o = st.filter(~pl.col("in"))
            rows.append((dm, x, round(100 * i["size"].sum() / tot_sz, 2),
                         round(100 * (i["a1"] * i["size"]).sum() / 100 / tot_a1, 1), round(100 * (i["a60"] * i["size"]).sum() / 100 / tot_a60, 1),
                         round(float((i["a1"] * i["size"]).sum() / i["size"].sum()), 3) if i.height else None,
                         round(float((o["a1"] * o["size"]).sum() / o["size"].sum()), 3) if o.height else None,
                         round(float((o["a60"] * o["size"]).sum() / o["size"].sum()), 3) if o.height else None,
                         round(float(-(o["tM60"] * o["size"]).sum() / o["size"].sum()), 3) if o.height else None,
                         round(100 * i.filter(pl.col("cls").is_in(TOXIC))["size"].sum() / tox_sz, 1)))
    return pl.DataFrame(rows, schema=["window_ms", "x_bps", "vol_in_pct", "a1_in_pct", "a60_in_pct", "a1_in_c", "a1_out_c", "a60_out_c",
                                      "maker_net60_out_c", "toxic_vol_in_pct"], orient="row")


def persistence(f: pl.DataFrame, w: pl.DataFrame) -> dict:
    """Rank on the first half of the days, check on the second: does toxicity by wallet persist?"""
    days = sorted(f["date"].unique().to_list())
    h1, h2 = days[: len(days) // 2], days[len(days) // 2:]
    ff = f.filter(pl.col("wallet").is_not_null())
    agg = lambda d: ff.filter(pl.col("date").is_in(d)).group_by("wallet").agg(
        pl.len().alias("n"), ((pl.col("tM1") * pl.col("size")).sum() / pl.col("size").sum()).alias("tM1"),
        ((pl.col("tM1") - pl.col("t_h")).mul(pl.col("size")).sum() / 100).alias("a1_usd"))
    a, b = agg(h1), agg(h2)
    j = a.join(b, on="wallet", suffix="_2").filter((pl.col("n") >= 50) & (pl.col("n_2") >= 50))
    def spearman(x, y):
        rx, ry = np.argsort(np.argsort(x)), np.argsort(np.argsort(y))
        return float(np.corrcoef(rx, ry)[0, 1])
    top = j.sort("a1_usd", descending=True).head(20)
    return {"h1_days": h1, "h2_days": h2, "wallets_both_halves": j.height,
            "spearman_tM1": round(spearman(j["tM1"].to_numpy(), j["tM1_2"].to_numpy()), 3),
            "spearman_a1_usd": round(spearman(j["a1_usd"].to_numpy(), j["a1_usd_2"].to_numpy()), 3),
            "top20_h1_still_positive_h2": int((top["tM1_2"] > 0).sum()),
            "top20_h1_a1_usd": round(float(top["a1_usd"].sum()), 0), "top20_h2_a1_usd": round(float(top["a1_usd_2"].sum()), 0),
            "top20_share_of_h2_total_pct": round(100 * float(top["a1_usd_2"].sum()) / float(b["a1_usd"].sum()), 1)}


def by_class(f: pl.DataFrame, w: pl.DataFrame) -> pl.DataFrame:
    ff = f.filter(pl.col("wallet").is_not_null()).join(w.select("wallet", "cls"), on="wallet", how="left").with_columns(
        (pl.col("tM1") - pl.col("t_h")).alias("a1"), (pl.col("tM60") - pl.col("t_h")).alias("a60"))
    tot = ff["size"].sum()
    return ff.group_by("cls").agg(
        pl.col("wallet").n_unique().alias("wallets"), pl.len().alias("fills"), (100 * pl.col("size").sum() / tot).alias("vol_pct"),
        _wmean("t_h").alias("t_h"), _wmean("tM1").alias("tM1"), _wmean("tM5").alias("tM5"), _wmean("tM60").alias("tM60"),
        _wmean("a1").alias("a1"), _wmean("a60").alias("a60"), _usd("a1").alias("a1_usd"), _usd("a60").alias("a60_usd"), _usd("fee_c").alias("fee_usd"),
        _wmean("tM1_fair").alias("tM1_fair"), _wmean("tM60_fair").alias("tM60_fair"), _usd("tM_res").alias("res_usd"),
        *[pl.col(f"r_pre_{m}").mean().alias(f"r_pre_{m}") for m in (150, 300, 500, 1000, 2000, 5000, 60000)],
        *[pl.col(f"r_post_{m}").mean().alias(f"r_post_{m}") for m in (500, 1000, 5000, 60000)],
        pl.col("size").median().alias("size_p50"), (pl.col("tte_s") <= 120).mean().alias("last2_fill_share"),
        pl.col("gap0_c").mean().alias("gap0_c")).sort("a1_usd", descending=True)


def fill_reaction(f: pl.DataFrame) -> pl.DataFrame:
    """Per fill that followed a BTC move of >= TOXIC_BPS over the last 2 s: the smallest Δ (ms) whose window
    (t-Δ, t] already holds 80 % of that move. Small Δ = the move was a jump that happened just before the fill."""
    ms = [m for m in PRE_MS if m <= 2000]
    ff = f.filter(pl.col("wallet").is_not_null() & (pl.col("r_pre_2000") >= TOXIC_BPS))
    pre = np.column_stack([ff[f"r_pre_{m}"].to_numpy() for m in ms])
    hit = pre >= 0.8 * ff["r_pre_2000"].to_numpy()[:, None]
    return ff.select("wallet", "date", "size").with_columns(pl.Series("fill_react_ms", np.array(ms)[np.argmax(hit, axis=1)]))


def reaction_hist(f: pl.DataFrame, w: pl.DataFrame) -> pl.DataFrame:
    """Reaction-time histogram by class, fills after a >= 3 bps move, share of the class's such fills per Δ."""
    ff = fill_reaction(f).join(w.select("wallet", "cls"), on="wallet", how="inner")
    return (ff.group_by("cls", "fill_react_ms").agg(pl.len().alias("fills"))
            .with_columns((100 * pl.col("fills") / pl.col("fills").sum().over("cls")).alias("pct")).sort("cls", "fill_react_ms"))


def by_day(f: pl.DataFrame, w: pl.DataFrame) -> pl.DataFrame:
    """Per day: makers' adverse selection at 60 s in USD, by class, and the top-20 wallets' share (ranked on all days)."""
    ff = f.filter(pl.col("wallet").is_not_null()).join(w.select("wallet", "cls"), on="wallet", how="left").with_columns(
        ((pl.col("tM60") - pl.col("t_h")) * pl.col("size") / 100).alias("a60_usd"), (pl.col("size") * pl.col("P")).alias("usd"))
    top20 = w.sort("a60_usd", descending=True).head(20)["wallet"].implode()
    d = ff.group_by("date").agg(pl.col("a60_usd").sum().round(0).alias("a60_usd"), pl.col("usd").sum().round(0).alias("usd_volume"),
                                pl.col("wallet").n_unique().alias("wallets"),
                                (100 * pl.col("a60_usd").filter(pl.col("wallet").is_in(top20)).sum() / pl.col("a60_usd").sum()).round(1).alias("top20_pct"),
                                *[pl.col("a60_usd").filter(pl.col("cls") == c).sum().round(0).alias(f"{c}_usd") for c in ("follower", "small", "flat", "informed_other", "sniper", "noise")])
    return d.sort("date")


def run(out: Path) -> dict:
    f = pl.read_parquet(out / "fills.parquet")
    w = classify(profile(f))
    lab, cent = kmeans(w)
    w = w.join(lab, on="wallet", how="left")
    # makers who also take: cross-reference with the D-045 league table when present
    mk = Path("reports/participants/wallets.parquet")
    if mk.exists():
        m = pl.read_parquet(mk).select("wallet", pl.col("fills").alias("maker_fills"), pl.col("shares").alias("maker_shares"),
                                       pl.col("net60_c").alias("maker_net60_c"), pl.col("style").alias("maker_style"))
        w = w.join(m, on="wallet", how="left")
    w.write_parquet(out / "wallets.parquet")
    (out / "tables").mkdir(exist_ok=True)
    tabs = {"by_class": by_class(f, w), "clusters": cent, "concentration": concentration(w, f), "filter_curve": filter_curve(f, w),
            "reaction_hist": reaction_hist(f, w), "by_day": by_day(f, w)}
    for k, t in tabs.items():
        t.write_csv(out / "tables" / f"{k}.csv")
    pers = persistence(f, w)
    ff = f.filter(pl.col("wallet").is_not_null())
    checks = {
        "fills": ff.height, "wallets": w.height, "classified": int((w["fills"] >= MIN_FILLS).sum()),
        "classified_vol_pct": round(float(w.filter(pl.col("fills") >= MIN_FILLS)["vol_share_pct"].sum()), 1),
        "class_counts": dict(w.group_by("cls").len().sort("cls").iter_rows()),
        "total_a1_usd": round(float(w["a1_usd"].sum()), 0), "total_a60_usd": round(float(w["a60_usd"].sum()), 0),
        "total_taker_fee_usd": round(float(w["fee_usd"].sum()), 0),
        "sum_wallet_a1_equals_fill_a1": bool(abs(float(w["a1_usd"].sum()) - float(((ff["tM1"] - ff["t_h"]) * ff["size"]).sum() / 100)) < 1),
        "persistence": pers,
    }
    (out / "checks.json").write_text(json.dumps(checks, indent=1, default=str))
    return checks
