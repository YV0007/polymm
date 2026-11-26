"""Tables and figures for research/fv_basis.md from basis_cells.csv, basis_series_1s.parquet and basis_strike_check.csv.
Every pooled statistic is a ratio of sums over days (days add). Writes research/fv/basis_tables.md and basis_*.png."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import polars as pl

OUT = Path("research/fv")
c = pl.read_csv(OUT / "basis_cells.csv", infer_schema_length=None)
s = pl.read_parquet("reports/fv/basis_series_1s.parquet").sort("day", "S")
LEVELS = ["a_raw", "b_med15", "c_live", "c2_med60", "c3_med1h", "d_s3"]
LABEL = {"a_raw": "(a) raw perp", "b_med15": "(b) perp − 15-min median", "c_live": "(c) Chainlink level (live)", "c2_med60": "(c2) perp − 60 s median",
         "c3_med1h": "(c3) perp − 1 h median", "d_s3": "(d) S3 split: currency live + premium 15 min"}
COL = {"a_raw": "#2a78d6", "b_med15": "#eb6834", "c_live": "#1baf7a", "c2_med60": "#eda100", "c3_med1h": "#e87ba4", "d_s3": "#008300"}
STATE_COL = {"b_al": "#2a78d6", "b_med60": "#eda100", "b_med15": "#eb6834", "b_med1h": "#e87ba4", "beta": "#1baf7a", "corr_s3": "#008300"}
STATE_LABEL = {"b_al": "b, raw 1 s (venue-aligned)", "b_med60": "60 s median", "b_med15": "15-min median", "b_med1h": "1 h median", "beta": "β (USDT/USD)", "corr_s3": "S3 split"}
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.25, "lines.linewidth": 1.6})
md: list[str] = []


def table(title: str, df: pl.DataFrame, fmt: str = "{:.2f}") -> None:
    md.append(f"\n### {title}\n")
    md.append("| " + " | ".join(df.columns) + " |")
    md.append("|" + "---|" * len(df.columns))
    for row in df.iter_rows():
        md.append("| " + " | ".join(fmt.format(v) if isinstance(v, float) else str(v) for v in row) + " |")


# ---- 1 · the level, per day -------------------------------------------------------------------------
lv = c.filter(pl.col("kind") == "level")
med = lv.filter(pl.col("key").is_in(["b_al_1s", "minus_beta", "prem_perp_1min", "prem_spot_1min", "perp_minus_spot_1min", "cb_minus_cl_1min"])).pivot(on="key", index="day", values="p50").sort("day")
sd = lv.filter(pl.col("key").is_in(["b_raw_100ms", "b_al_1s", "b_med60", "b_med15"])).pivot(on="key", index="day", values="sd").sort("day")
q = lv.filter(pl.col("key") == "b_al_1s").select("day", "p5", "p95").sort("day")
reg = c.filter(pl.col("kind") == "reg").select("day", "slope", "r2").sort("day")
day_tab = (med.join(q, on="day").join(sd.rename({"b_raw_100ms": "sd_raw_100ms", "b_al_1s": "sd_al_1s", "b_med60": "sd_med60", "b_med15": "sd_med15"}), on="day").join(reg, on="day")
           .select("day", pl.col("b_al_1s").alias("b median"), "p5", "p95", pl.col("minus_beta").alias("−β (currency)"), pl.col("prem_perp_1min").alias("perp premium"),
                   pl.col("prem_spot_1min").alias("spot premium"), pl.col("perp_minus_spot_1min").alias("perp − spot"), pl.col("cb_minus_cl_1min").alias("Coinbase − CL"),
                   "sd_raw_100ms", "sd_al_1s", "sd_med60", "sd_med15", pl.col("slope").alias("slope b on −β"), pl.col("r2").alias("R² (1-min)")))
table("Per day: the basis and its decomposition (bp; medians of the 1 s venue-aligned series, premiums from 1-min means)", day_tab)
pooled = {}
for col in ("b_raw", "b_al", "b_med60", "b_med15", "b_med1h", "beta"):
    x = s[col].drop_nulls().drop_nans().to_numpy()
    pooled[col] = dict(mean=x.mean(), sd=x.std(), p5=np.percentile(x, 5), p50=np.median(x), p95=np.percentile(x, 95), n=len(x))
table("Pooled over the 11 days (bp)", pl.DataFrame([{"series": k, **v} for k, v in pooled.items()]))

# ---- ACF, half-life, increments -------------------------------------------------------------------
acf = c.filter(pl.col("kind") == "acf").group_by("key").agg(pl.col("lag_s").first(), pl.col("rho").median().alias("rho median over days"), pl.col("rho").min().alias("min"), pl.col("rho").max().alias("max")).sort("lag_s", "key")
table("Autocorrelation of the basis (per-day ACF, median / min / max over days)", acf.filter(pl.col("key").str.starts_with("b_al_1s") | pl.col("key").str.starts_with("b_1min")))
hl = c.filter(pl.col("kind") == "halflife").select("day", "hl_min", "rho1").sort("day")
table("AR(1) half-life of the 1-min mean basis, per day (minutes)", hl)
inc = c.filter(pl.col("kind") == "incr").group_by("key").agg(pl.col("lag_s").first(), ((pl.col("sd") ** 2 * pl.col("n")).sum() / pl.col("n").sum()).sqrt().alias("sd of the change (bp)")).sort("lag_s", "key")
inc = inc.with_columns(pl.col("key").str.split("@").list.first().alias("series")).pivot(on="series", index="lag_s", values="sd of the change (bp)").sort("lag_s")
inc = inc.with_columns((100 * pl.col("b_al") / pl.col("lnB_bp")).alias("b_al as % of BTC"), (100 * pl.col("b_med60") / pl.col("lnB_bp")).alias("60 s median as % of BTC"), (100 * pl.col("beta") / pl.col("lnB_bp")).alias("β as % of BTC"))
table("The increments: sd of the change over a horizon (bp) and its share of BTC's", inc)

# ---- within-window drift ----------------------------------------------------------------------------
w = s.with_columns(((pl.col("S") - pl.col("win")) // 60).alias("minute"), (pl.col("S") - pl.col("win")).alias("sec_in"))
first = w.group_by("day", "win").agg(pl.col("sec_in").min().alias("s0"))
w = w.join(first, on=["day", "win"]).filter(pl.col("s0") == 0)
cols = ["b_al", "b_med60", "b_med15", "b_med1h", "beta", "corr_s3"]
w = w.with_columns([(pl.col(x) - pl.col(x).first().over(["day", "win"])).alias(f"d_{x}") for x in cols])
drift = w.group_by("minute").agg(*[pl.col(f"d_{x}").filter(pl.col(f"d_{x}").is_not_nan()).abs().quantile(0.5).alias(f"p50 {x}") for x in cols],
                                 *[pl.col(f"d_{x}").filter(pl.col(f"d_{x}").is_not_nan()).abs().quantile(0.9).alias(f"p90 {x}") for x in cols],
                                 *[(pl.col(f"d_{x}").filter(pl.col(f"d_{x}").is_not_nan()) ** 2).mean().sqrt().alias(f"rms {x}") for x in cols]).sort("minute")
table("Within-window drift |state(t) − state(window start)| by minute into the window (bp)", drift.select("minute", *[f"p50 {x}" for x in cols], *[f"p90 {x}" for x in cols]))
table("Within-window drift, RMS (bp)", drift.select("minute", *[f"rms {x}" for x in cols]))

# ---- funding ---------------------------------------------------------------------------------------
f8 = c.filter(pl.col("kind") == "funding8").with_columns(pl.col("key").str.split("@").list.first().alias("v")).group_by("v", "h8").agg((pl.col("s").sum() / pl.col("n").sum()).alias("mean")).pivot(on="v", index="h8", values="mean").sort("h8")
table("Premium by hour of day modulo 8 (Binance funding at 00/08/16 UTC; pooled means of 1-min values, bp)", f8)
fh = c.filter(pl.col("kind") == "hour").with_columns(pl.col("key").str.split("@").list.first().alias("v")).group_by("v", "hour").agg((pl.col("s").sum() / pl.col("n").sum()).alias("mean")).pivot(on="v", index="hour", values="mean").sort("hour")

# ---- strike -----------------------------------------------------------------------------------------
st = c.filter(pl.col("kind") == "strike")
sc = pl.read_csv(OUT / "basis_strike_check.csv")
tw = np.abs(sc["e_tw"].drop_nulls().to_numpy()); cl = sc["e_cl"].drop_nulls().to_numpy()
strike_tab = pl.DataFrame([
    {"quantity": "TWAP60 value at the start second vs K", "n": len(tw), "p50 |bp|": np.median(tw), "p90": np.percentile(tw, 90), "max": tw.max(), "mean (signed)": float(sc["e_tw"].drop_nulls().mean())},
    {"quantity": "Chainlink print at the start second vs K", "n": len(cl), "p50 |bp|": np.median(np.abs(cl)), "p90": np.percentile(np.abs(cl), 90), "max": np.abs(cl).max(), "mean (signed)": cl.mean()},
    {"quantity": "perp (venue-aligned) at the start vs K", "n": st.height, "p50 |bp|": float(st["e_perp_al_bp"].abs().median()), "p90": float(st["e_perp_al_bp"].abs().quantile(0.9)), "max": float(st["e_perp_al_bp"].abs().max()), "mean (signed)": float(st["e_perp_al_bp"].mean())},
    {"quantity": "perp at the start vs K, minus the 15-min state", "n": st.height, "p50 |bp|": float((st["e_perp_al_bp"] - st["b_med15_bp"]).abs().median()), "p90": float((st["e_perp_al_bp"] - st["b_med15_bp"]).abs().quantile(0.9)), "max": float((st["e_perp_al_bp"] - st["b_med15_bp"]).abs().max()), "mean (signed)": float((st["e_perp_al_bp"] - st["b_med15_bp"]).mean())},
    {"quantity": "(perp − K) − (CL − K) − b at the start (identity check)", "n": st.height, "p50 |bp|": float(st["diff_check"].abs().median()), "p90": float(st["diff_check"].abs().quantile(0.9)), "max": float(st["diff_check"].abs().max()), "mean (signed)": float(st["diff_check"].mean())},
])
table("The strike at the window start (bp)", strike_tab, "{:.3f}")

# ---- τ table ---------------------------------------------------------------------------------------
tt = c.filter(pl.col("kind") == "tau")
agg = [pl.col("tau_lo").first(), pl.col("tau_hi").first(), pl.col("n").sum(), pl.col("n_book").sum(),
       ((pl.col("sv_bp_med") * pl.col("n")).sum() / pl.col("n").sum()).alias("σ√τ_eff bp"), ((pl.col("err_sd_med") * pl.col("n")).sum() / pl.col("n").sum()).alias("level err sd p50"),
       ((pl.col("err_sd_p90") * pl.col("n")).sum() / pl.col("n").sum()).alias("level err sd p90"), ((pl.col("side_diff") * pl.col("n")).sum() / pl.col("n").sum()).alias("side differs"),
       ((pl.col("rel_s_med") * pl.col("n")).sum() / pl.col("n").sum()).alias("rel err of s p50")]
agg += [(pl.col(f"ss_{L}").sum() / pl.col(f"n_{L}").sum()).sqrt().alias(f"rms ¢ {L}") for L in LEVELS]
tau = tt.group_by("key").agg(*agg).sort("tau_lo")
table("By time to expiry: the level error, the slope, and the RMS gap of p_model to the mid (¢) for each level", tau.drop("key", "tau_hi"))


def rms_by_day(lo: float, hi: float) -> pl.DataFrame:
    return tt.filter((pl.col("tau_lo") >= lo) & (pl.col("tau_lo") < hi)).group_by("day").agg(*[(pl.col(f"ss_{L}").sum() / pl.col(f"n_{L}").sum()).sqrt().alias(L) for L in LEVELS]).sort("day")


for name, lo, hi in (("minutes 10–14 (60 ≤ τ < 300 s)", 60, 300), ("body (300 ≤ τ < 870 s)", 300, 870), ("last minute (τ < 60 s)", 0, 60)):
    d = rms_by_day(lo, hi)
    wins = {L: int((d["b_med15"] < d[L]).sum()) for L in LEVELS if L != "b_med15"}
    table(f"RMS ¢ per day, {name}; days on which (b) beats each other level: " + ", ".join(f"{L} {v}/{d.height}" for L, v in wins.items()), d)

tp = c.filter(pl.col("kind") == "tau_p")
grp = pl.when(pl.col("tau_lo") < 60).then(pl.lit("last 60 s")).when(pl.col("tau_lo") < 120).then(pl.lit("60–120 s")).when(pl.col("tau_lo") < 300).then(pl.lit("120–300 s")).otherwise(pl.lit("300–870 s")).alias("τ")
mon = tp.with_columns(grp).group_by("τ", "p_lo").agg(pl.col("n_book").sum(), *[(pl.col(f"ss_{L}").sum() / pl.col(f"n_{L}").sum()).sqrt().alias(f"rms ¢ {L}") for L in ("a_raw", "b_med15", "c_live", "c2_med60")]).sort("τ", "p_lo")
table("RMS ¢ of p_model vs the mid by τ group and moneyness bucket |mid − 0.5| (lower edge)", mon)

# ---- pass-through ---------------------------------------------------------------------------------
pt = c.filter(pl.col("kind") == "pass").with_columns(pl.col("key").str.split("|").list.first().alias("level"))
pt = pt.group_by("level", "h", "tau_lo").agg((pl.col("smy").sum() / pl.col("smm").sum()).alias("beta"), (pl.col("smy").sum() ** 2 / (pl.col("smm").sum() * pl.col("syy").sum())).alias("r2"), pl.col("n").sum()).sort("h", "tau_lo", "level")
for hh in (0.25, 1.0):
    b = pt.filter(pl.col("h") == hh).pivot(on="level", index="tau_lo", values="beta").sort("tau_lo")
    r = pt.filter(pl.col("h") == hh).pivot(on="level", index="tau_lo", values="r2").sort("tau_lo")
    table(f"Pass-through β = Σmy/Σm² of the {hh} s mid change on m0 = s·Δ_0.2s ln B, by τ bucket (lower edge, s)", b, "{:.3f}")
    table(f"R² of the same, {hh} s", r, "{:.3f}")

(OUT / "basis_tables.md").write_text("# Tables for research/fv_basis.md (generated by basis_report.py)\n" + "\n".join(md) + "\n")

# ---- figures ----------------------------------------------------------------------------------------
# 1 · the path
dm = s.with_columns((pl.col("S") // 60).alias("m")).group_by("m").agg(pl.col("b_al").mean(), pl.col("beta").mean(), pl.col("pc").mean()).sort("m")
tmin = (dm["m"].to_numpy() * 60).astype("datetime64[s]")
fig, ax = plt.subplots(2, 2, figsize=(12, 7), gridspec_kw={"height_ratios": [1.3, 1]})
a = ax[0, 0]; a.set_position([0.06, 0.52, 0.9, 0.42]); ax[0, 1].remove()
a.plot(tmin, dm["b_al"], color="#2a78d6", label="b = perp − Chainlink")
a.plot(tmin, -dm["beta"], color="#eb6834", label="−β = USD per USDT premium (currency)")
a.plot(tmin, dm["pc"] + dm["beta"], color="#1baf7a", label="perp premium after the currency (perp − Coinbase + β)")
a.axhline(0, color="#52514e", lw=0.8); a.set_ylabel("bp"); a.set_title("The basis and its two parts, 1-min means, 2026-11-14 → 11-24"); a.legend(loc="upper left", frameon=False)
a = ax[1, 0]
days = day_tab["day"].to_list(); xi = np.arange(len(days))
a.errorbar(xi, day_tab["b median"], yerr=[day_tab["b median"] - day_tab["p5"], day_tab["p95"] - day_tab["b median"]], fmt="o", color="#2a78d6", capsize=3, label="b: median, p5–p95")
a.plot(xi, day_tab["−β (currency)"], "s", color="#eb6834", label="−β median"); a.plot(xi, day_tab["perp premium"], "^", color="#1baf7a", label="perp premium")
a.axhline(0, color="#52514e", lw=0.8); a.set_xticks(xi); a.set_xticklabels([d[5:] for d in days], rotation=45); a.set_ylabel("bp"); a.set_title("Per day"); a.legend(frameon=False, fontsize=8)
a = ax[1, 1]
a.plot(fh["hour"], fh["prem_perp"], "o-", color="#1baf7a", label="perp premium by hour of day")
a.plot(fh["hour"], fh["perp_minus_spot"], "s-", color="#eda100", label="perp − spot")
for h in (0, 8, 16): a.axvline(h, color="#52514e", lw=0.8, ls=":")
a.set_xlabel("UTC hour (dotted: Binance funding)"); a.set_ylabel("bp"); a.set_title("No funding cycle in the premium"); a.legend(frameon=False, fontsize=8)
fig.savefig(OUT / "basis_path.png", dpi=130, bbox_inches="tight"); plt.close(fig)

# 2 · within-window drift and ACF
fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
a = ax[0]
for x in ("b_al", "b_med60", "b_med15", "b_med1h", "beta"):
    a.plot(drift["minute"], drift[f"p50 {x}"], "-", color=STATE_COL[x], label=STATE_LABEL[x])
    a.plot(drift["minute"], drift[f"p90 {x}"], "--", color=STATE_COL[x], lw=1)
a.set_xlabel("minute into the 15-min window"); a.set_ylabel("|state(t) − state(start)| bp"); a.set_title("Within-window drift of the basis state: p50 (solid) and p90 (dashed)"); a.legend(frameon=False, fontsize=8)
a = ax[1]
aa = acf.filter(pl.col("key").str.starts_with("b_al_1s"))
a.semilogx(aa["lag_s"], aa["rho median over days"], "o-", color="#2a78d6", label="b raw 1 s (median over days)")
a.fill_between(aa["lag_s"], aa["min"], aa["max"], color="#2a78d6", alpha=0.12)
am = acf.filter(pl.col("key").str.starts_with("b_med60"))
a.semilogx(am["lag_s"], am["rho median over days"], "s-", color="#eda100", label="60 s median")
a.axvline(900, color="#52514e", lw=0.8, ls=":"); a.set_xlabel("lag (s); dotted: one window"); a.set_ylabel("autocorrelation"); a.set_ylim(0, 1); a.set_title("The basis is a slow level with fast timing noise on top"); a.legend(frameon=False, fontsize=8)
fig.savefig(OUT / "basis_window.png", dpi=130, bbox_inches="tight"); plt.close(fig)

# 3 · the slope
tx = tau["tau_lo"].to_numpy() + 0.5 * (tau["tau_hi"].to_numpy() - tau["tau_lo"].to_numpy())
fig, ax = plt.subplots(1, 3, figsize=(13, 4))
a = ax[0]; a.loglog(tx, tau["level err sd p50"], "o-", color="#2a78d6", label="median"); a.loglog(tx, tau["level err sd p90"], "s--", color="#2a78d6", lw=1, label="p90")
a.axhline(1, color="#52514e", lw=0.8, ls=":"); a.set_xlabel("time to expiry (s)"); a.set_ylabel("|b| / σ√τ_eff"); a.set_title("Raw level error in settlement sd"); a.legend(frameon=False)
a = ax[1]; a.semilogx(tx, 100 * tau["side differs"], "o-", color="#eb6834"); a.set_xlabel("time to expiry (s)"); a.set_ylabel("% of rows"); a.set_title("Raw vs Chainlink level: opposite sides of K")
a = ax[2]; a.loglog(tx, tau["rel err of s p50"], "o-", color="#1baf7a"); a.axhline(1, color="#52514e", lw=0.8, ls=":"); a.set_xlabel("time to expiry (s)"); a.set_ylabel("|s_a − s_c| / s_c, median"); a.set_title("Relative error of the slope")
for a in ax: a.invert_xaxis()
fig.savefig(OUT / "basis_slope.png", dpi=130, bbox_inches="tight"); plt.close(fig)

# 4 · cents and pass-through
fig, ax = plt.subplots(1, 3, figsize=(14, 4.2))
a = ax[0]
for L in LEVELS:
    a.semilogx(tx, tau[f"rms ¢ {L}"], "o-", color=COL[L], label=LABEL[L], ms=4)
a.set_ylim(0, 45); a.set_xlabel("time to expiry (s)"); a.set_ylabel("RMS (p_model − mid), ¢"); a.set_title("Gap of the digital-model price to the book's mid"); a.legend(frameon=False, fontsize=7); a.invert_xaxis()
for j, hh in enumerate((0.25, 1.0)):
    a = ax[1 + j]
    for L in ("a_raw", "b_med15", "c_live"):
        d = pt.filter((pl.col("h") == hh) & (pl.col("level") == L) & (pl.col("tau_lo") >= 15)).sort("tau_lo")
        tl = d["tau_lo"].to_numpy().astype(float)
        a.semilogx(tl + np.where(tl < 120, 7.5, 30.0), d["beta"].to_numpy(), "o-", color=COL[L], label=LABEL[L], ms=4)
    a.set_xlabel("time to expiry (s)"); a.set_ylabel("β"); a.set_title(f"Pass-through of m0 into the {hh} s mid change"); a.legend(frameon=False, fontsize=7); a.invert_xaxis()
fig.savefig(OUT / "basis_cents.png", dpi=130, bbox_inches="tight"); plt.close(fig)
print("tables and 4 figures written")
