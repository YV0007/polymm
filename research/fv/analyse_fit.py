"""Read a judge run the way a desk reads a regression: where the weight goes, in which units, and how much of the
target it explains, all from the per-day sufficient statistics (no raw rows).

    .venv/bin/python research/fv/analyse_fit.py <run name> <feats csv> [config hash]

Pooled over the fit rows of every day, plain sampling weights:
    S_h = Σ ω z zᵀ   s_h = Σ ω z y_h   yy_h = Σ ω y_h²   n_h = Σ ω
Scored curve b_h = mean over folds of the scored weighting's β(h) (an out-of-fold average, applied to the pooled
statistics, so the R² below is in-sample for the pooled days: a reading aid, not the judge's number).
    R²_h   = 1 − (yy − 2 bᵀs + bᵀS b)/yy
    share_j = b_j (S b)_j / (bᵀ S b)             the part of the forecast variance owed to feature j (sums to 1)
    size_j  = b_j · sd(z_j) / σ_h                  one typical unit of feature j moves the forecast by this many
                                                   target standard deviations: the weight in effect, not in name
"""
import sys, glob, pickle
import numpy as np, polars as pl
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from polymm.fv import config as C

name, feats = sys.argv[1], sys.argv[2].split(",")
h_ = sys.argv[3] if len(sys.argv) > 3 else C.config_hash()
run = f"reports/fv/{name}"
H, hs = len(C.HORIZONS_S), np.array(C.HORIZONS_S)
J = len(feats)
files = sorted(glob.glob(f"reports/fv/cache/*_{'+'.join(feats)}_{h_}.pkl"))
days = [f.split("/")[-1][:10] for f in files]
S = np.zeros((H, J, J)); s = np.zeros((H, J)); yy = np.zeros(H); n = np.zeros(H)
for f in files:
    p = pickle.load(open(f, "rb"))["stats"]["plain"]
    S += p["S"]; s += p["s"]; yy += p["yy"]; n += p["n"]
sd_z = np.sqrt(np.diag(S[0]) / n[0])
corr = S[0] / n[0] / np.outer(sd_z, sd_z)
sigma_h = np.sqrt(yy / n)
curves = pl.read_csv(f"{run}/curves.csv")
sc = (curves.filter(pl.col("weighting") == C.SCORED_WEIGHTING).group_by("feat", "h").agg(pl.col("beta").mean(), pl.col("beta").std().alias("sd")))
B = np.array([[sc.filter((pl.col("feat") == f) & (pl.col("h") == h))["beta"][0] for h in hs] for f in feats])  # J × H
rows = []
for j_h, h in enumerate(hs):
    b = B[:, j_h]
    sse = yy[j_h] - 2 * b @ s[j_h] + b @ S[j_h] @ b
    r2 = 1 - sse / yy[j_h]
    Sb = S[j_h] @ b
    share = b * Sb / (b @ Sb)
    size = b * sd_z / sigma_h[j_h]
    for j, f in enumerate(feats):
        rows.append({"h": h, "feat": f, "beta": b[j], "sd_z": sd_z[j], "sigma_h": sigma_h[j_h], "size_sd": size[j], "share": share[j], "r2_h": r2})
T = pl.DataFrame(rows)
T.write_csv(f"research/fv/{name}_weights.csv")
pl.DataFrame({"feat": feats, **{f: corr[:, j] for j, f in enumerate(feats)}}).write_csv(f"research/fv/{name}_feature_corr.csv")
pl.Config.set_tbl_rows(80); pl.Config.set_tbl_cols(12)
print("days", len(days), days[0], days[-1], "rows per horizon", n.astype(int)[[1, 3]])
print("feature sd (log-odds)", dict(zip(feats, np.round(sd_z, 4))))
print("sigma_h", dict(zip(hs, np.round(sigma_h, 4))))
print("feature correlation\n", np.round(corr, 2))
print(T.filter(pl.col("h").is_in([0.25, 1.0, 5.0, 60.0])).with_columns(pl.col("beta", "size_sd", "share", "r2_h").round(3), pl.col("sd_z", "sigma_h").round(4)))

fig, ax = plt.subplots(1, 3, figsize=(17, 4.6))
cols = plt.cm.tab10(np.arange(J))
for j, f in enumerate(feats):
    ax[0].plot(hs, B[j] * sd_z[j] / sigma_h, "-o", ms=3, color=cols[j], label=f)
ax[0].set_xscale("log"); ax[0].axhline(0, color="#999", lw=0.6); ax[0].set_xlabel("horizon h (s)")
ax[0].set_ylabel("β_j · sd(z_j) / σ_h"); ax[0].set_title("weight in effect: one typical unit of z_j, in target sd"); ax[0].legend(fontsize=8); ax[0].grid(alpha=0.25)
sh = np.array([[T.filter((pl.col("feat") == f) & (pl.col("h") == h))["share"][0] for h in hs] for f in feats])
bottom = np.zeros(H)
for j, f in enumerate(feats):
    ax[1].bar(np.arange(H), sh[j], bottom=bottom, color=cols[j], label=f); bottom += sh[j]
ax[1].set_xticks(np.arange(H)); ax[1].set_xticklabels([str(h) for h in hs]); ax[1].set_xlabel("horizon h (s)")
ax[1].set_ylabel("share of forecast variance"); ax[1].set_title("where the forecast's variance comes from"); ax[1].legend(fontsize=7, ncol=2)
r2 = np.array([T.filter(pl.col("h") == h)["r2_h"][0] for h in hs])
ax[2].plot(hs, 100 * r2, "-o", color="#1f8a4c"); ax[2].set_xscale("log"); ax[2].set_xlabel("horizon h (s)"); ax[2].set_ylabel("R² (%)")
ax[2].set_title("explained variance of x_{t+h} − x_t, pooled days"); ax[2].grid(alpha=0.25)
fig.tight_layout(); fig.savefig(f"research/fv/{name}_weights.png", dpi=130)
fig, ax = plt.subplots(figsize=(5.2, 4.4))
im = ax.imshow(corr, vmin=-1, vmax=1, cmap="RdBu_r"); ax.set_xticks(range(J)); ax.set_yticks(range(J)); ax.set_xticklabels(feats); ax.set_yticklabels(feats)
for i in range(J):
    for k in range(J):
        ax.text(k, i, f"{corr[i, k]:.2f}", ha="center", va="center", fontsize=7)
ax.set_title("feature correlation on the fit rows"); fig.colorbar(im); fig.tight_layout(); fig.savefig(f"research/fv/{name}_feature_corr.png", dpi=130)
print("wrote", f"research/fv/{name}_weights.{{csv,png}}", f"research/fv/{name}_feature_corr.{{csv,png}}")
