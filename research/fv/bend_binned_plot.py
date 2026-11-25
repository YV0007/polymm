"""The §2.3 binned conditional mean with the two fitted curves on top: one β (bands run) and the bent pair (bend run).
Curves use the fold-mean coefficients at each horizon; the dots are the three-day bins from data_shape.py."""
import numpy as np, polars as pl
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from polymm.fv.data import BEND_C
B = pl.read_csv("research/fv/bands_binned.csv")
def beta(run, feat):
    c = pl.read_csv(f"reports/fv/{run}/curves.csv").filter((pl.col("weighting") == "W2_horizon") & (pl.col("feat") == feat))
    return {r["h"]: r["beta"] for r in c.group_by("h").agg(pl.col("beta").mean()).iter_rows(named=True)}
bm_bands, bm, bb = beta("bands", "m0"), beta("bands_bend", "m0"), beta("bands_bend", "b0")
cols = {0.25: "#1f8a4c", 1.0: "#2b6cb0", 5.0: "#e08a1e"}
fig, ax = plt.subplots(1, 2, figsize=(14, 5.2))
xx = np.linspace(-1.3, 1.3, 400)
for h, c in cols.items():
    g = B.filter(pl.col("h") == h).sort("m0_mean")
    ax[0].errorbar(g["m0_mean"], g["y_mean"], yerr=2 * g["y_se"], fmt="o", ms=5, color=c, capsize=2, label=f"data, h = {h} s")
    ax[0].plot(xx, bm_bands[h] * xx, ":", lw=1.2, color=c, alpha=0.7)
    ax[0].plot(xx, bm[h] * xx + bb[h] * xx * np.minimum(np.abs(xx), BEND_C), "-", lw=1.6, color=c, alpha=0.9)
    # ratio panel
    a = g["m0_mean"].abs().to_numpy(); r = (g["y_mean"] / g["m0_mean"]).to_numpy(); se = (g["y_se"] / g["m0_mean"].abs()).to_numpy()
    o = np.argsort(a); a, r, se = a[o], r[o], se[o]
    ap = (a[0::2] + a[1::2]) / 2; rp = (r[0::2] + r[1::2]) / 2; sp = np.sqrt(se[0::2] ** 2 + se[1::2] ** 2) / 2
    ax[1].errorbar(ap, rp, yerr=2 * sp, fmt="o", ms=5, color=c, capsize=2)
    xa = np.exp(np.linspace(np.log(0.01), np.log(1.5), 200))
    ax[1].plot(xa, np.full_like(xa, bm_bands[h]), ":", lw=1.2, color=c, alpha=0.7)
    ax[1].plot(xa, bm[h] + bb[h] * np.minimum(xa, BEND_C), "-", lw=1.6, color=c, alpha=0.9, label=f"h = {h} s")
ax[0].plot([], [], "k:", label="one β (bands run)"); ax[0].plot([], [], "k-", label="β1 m0 + β2 m0·min(|m0|, c) (bend run)")
ax[0].axhline(0, color="#999", lw=0.6); ax[0].axvline(0, color="#999", lw=0.6); ax[0].set_xlim(-1.3, 1.3); ax[0].set_ylim(-0.6, 0.6)
ax[0].set_xlabel("m0: BTC move in the last 0.2 s (log-odds)"); ax[0].set_ylabel("mean mid move after h (log-odds)"); ax[0].set_title("conditional mean: data vs the two fits"); ax[0].legend(fontsize=8); ax[0].grid(alpha=0.25)
ax[1].set_xscale("log"); ax[1].set_xlim(0.01, 1.5); ax[1].set_ylim(0, 1.25); ax[1].set_xlabel("|m0| (log-odds, log scale)"); ax[1].set_ylabel("pass-through  E[y | m0] / m0")
ax[1].set_title("pass-through by size: dotted one β, solid bent fit"); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.25, which="both")
fig.tight_layout(); fig.savefig("research/fv/bend_binned.png", dpi=130); print("saved research/fv/bend_binned.png")
