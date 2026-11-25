"""Plots for conversion_by_state.py: raw slope (¢ per bp), converted slope β_b, and R² per state bucket, mean ± SE over days."""
import numpy as np, polars as pl
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
S = pl.read_csv("research/fv/conversion_by_state_sums.csv")
S = S.with_columns(beta=pl.col("smy") / pl.col("smm"), raw=pl.col("srdp") / pl.col("srr"))
def agg(axis):
    g = S.filter(pl.col("axis") == axis).group_by("bucket", "h").agg(
        beta_mean=pl.col("beta").mean(), beta_se=pl.col("beta").std() / pl.col("beta").count().sqrt(),
        raw_mean=pl.col("raw").mean(), raw_se=pl.col("raw").std() / pl.col("raw").count().sqrt(),
        smy=pl.col("smy").sum(), smm=pl.col("smm").sum(), syy=pl.col("syy").sum(), days=pl.col("day").n_unique(), n=pl.col("n").sum()).sort("h", "bucket")
    bp = pl.col("smy") / pl.col("smm")
    return g.with_columns(beta_pooled=bp, r2=1 - (pl.col("syy") - 2 * bp * pl.col("smy") + bp ** 2 * pl.col("smm")) / pl.col("syy"))
cols = {0.25: "#1f8a4c", 1.0: "#2b6cb0"}
pooled = {h: float(S.filter((pl.col("axis") == "tau") & (pl.col("h") == h) & (pl.col("bucket") >= "120"))["smy"].sum() / S.filter((pl.col("axis") == "tau") & (pl.col("h") == h) & (pl.col("bucket") >= "120"))["smm"].sum()) for h in cols}
def three_panels(g, xs, xlabel, title, fname, invert=False, xticks=None):
    fig, ax = plt.subplots(1, 3, figsize=(17, 4.8))
    for h, c in cols.items():
        q = g.filter(pl.col("h") == h)
        ax[0].errorbar(xs(q), q["raw_mean"], yerr=2 * q["raw_se"], fmt="o-", ms=4, lw=1.8, color=c, capsize=2, label=f"h = {h} s")
        ax[1].errorbar(xs(q), q["beta_mean"], yerr=2 * q["beta_se"], fmt="o-", ms=4, lw=1.8, color=c, capsize=2, label=f"h = {h} s")
        ax[1].axhline(pooled[h], ls=":", color=c, lw=1.2)
        ax[2].plot(xs(q), 100 * q["r2"], "o-", ms=4, lw=1.8, color=c, label=f"h = {h} s")
    ax[0].set_title("raw slope, ¢ of mid per bp of BTC"); ax[0].set_ylabel("¢ per bp")
    ax[1].set_title("converted slope β_b on m0; dotted = body β"); ax[1].set_ylabel("β_b, log-odds per converted unit")
    ax[2].set_title("R² of m0 in the bucket"); ax[2].set_ylabel("%")
    for a in ax:
        a.set_xlabel(xlabel); a.grid(alpha=0.25); a.legend(fontsize=8)
        if invert: a.invert_xaxis()
        if xticks is not None: a.set_xticks(xticks[0]); a.set_xticklabels(xticks[1], rotation=45, fontsize=8)
    fig.suptitle(title, fontsize=11); fig.tight_layout(); fig.savefig(fname, dpi=130); print("saved", fname)
g = agg("tau"); three_panels(g, lambda q: (q["bucket"].cast(int) + 15) / 60, "minutes to expiry", "by time to expiry, 13 days, ±2 SE over days", "research/fv/conversion_by_tau.png", invert=True)
g = agg("p"); labs = g.filter(pl.col("h") == 0.25)["bucket"].to_list()
three_panels(g, lambda q: np.arange(q.height), "|p − 0.5| bucket (first 13 min)", "by moneyness, first 13 minutes, 13 days", "research/fv/conversion_by_moneyness.png", xticks=(np.arange(len(labs)), labs))
# last two minutes: at-the-money vs decided. Why pooled β: in 15 s buckets some days have almost no converted move,
# so the per-day slope is unstable; the pooled slope and the median over days are the honest summaries here.
fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
for axis, ls, lab in (("tau_atm", "-", "at the money, |p − 0.5| < 0.2"), ("tau_dec", "--", "decided, |p − 0.5| ≥ 0.2")):
    g = agg(axis)
    med = S.filter(pl.col("axis") == axis).group_by("bucket", "h").agg(bmed=pl.col("beta").median(), rmed=pl.col("raw").median()).sort("h", "bucket")
    for h, c in cols.items():
        q = g.filter(pl.col("h") == h); x = (q["bucket"].cast(int) + 7.5) / 60; qm = med.filter(pl.col("h") == h)
        ax[0].plot(x, q["beta_pooled"], "o" + ls, ms=5, lw=1.6, color=c, label=f"{lab}, h = {h} s (pooled)")
        ax[0].plot(x, qm["bmed"], "x", ms=6, color=c, alpha=0.7)
        ax[1].plot(x, q["raw_mean"], "o" + ls, ms=5, lw=1.6, color=c, label=f"{lab}, h = {h} s")
for h, c in cols.items(): ax[0].axhline(pooled[h], ls=":", color=c, lw=1.2)
ax[0].set_title("last 2 min: converted slope β_b, 15 s buckets (x = median over days)"); ax[0].set_ylabel("β_b"); ax[0].set_ylim(-0.1, 0.9)
ax[1].set_title("last 2 min: raw slope, ¢ per bp (mean over days)"); ax[1].set_ylabel("¢ per bp")
for a in ax: a.set_xlabel("minutes to expiry"); a.invert_xaxis(); a.grid(alpha=0.25); a.legend(fontsize=7)
fig.tight_layout(); fig.savefig("research/fv/conversion_last2min.png", dpi=130); print("saved last2min")
pl.Config.set_tbl_rows(80); pl.Config.set_tbl_width_chars(200)
for axis in ("tau", "p", "tau_atm", "tau_dec"):
    print(axis); print(agg(axis).select("h", "bucket", "days", "n", "raw_mean", "raw_se", "beta_mean", "beta_se", "beta_pooled", "r2").with_columns(pl.col("raw_mean", "raw_se", "beta_mean", "beta_se", "beta_pooled", "r2").round(4)))
