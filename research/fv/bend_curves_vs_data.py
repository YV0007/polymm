"""Effective pass-through of the fitted model (m0 and its size term b0 combined) against the data's own average, per move size
and per horizon. Dots: E[y | m0] / m0 in rank bins of m0, three days (11-10, 11-17, 11-21), ± bins of equal rank merged.
Lines: β_m0(h) + β_b0(h) · min(|m0|, c) at the bin's mean size (fold means of the bend run); dotted: the one-β bands run."""
import numpy as np, polars as pl
from pathlib import Path
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from polymm.fv import data as D, config as C
from polymm.fv.data import BEND_C
DAYS = ["2026-11-10", "2026-11-17", "2026-11-21"]
tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
HJ = {h: j for j, h in enumerate(C.HORIZONS_S)}
Y = {h: [] for h in C.HORIZONS_S}; M0 = []
for d in DAYS:
    t = D.build_day(Path("data_vps"), d, tokens, strikes)
    ok = t["score_ok"] & np.isfinite(t["m0"])
    for h in C.HORIZONS_S:
        Y[h].append(t["y"][HJ[h]][ok])
    M0.append(t["m0"][ok])
m0 = np.concatenate(M0); Y = {h: np.concatenate(v) for h, v in Y.items()}
edges = np.quantile(m0[m0 != 0], [0.001, 0.01, 0.05, 0.15, 0.3, 0.5, 0.7, 0.85, 0.95, 0.99, 0.999])
edges = np.unique(np.concatenate([[-np.inf], edges, [np.inf]]))
idx = np.digitize(m0, edges) - 1
rows = []
for h in C.HORIZONS_S:
    y = Y[h]; good = np.isfinite(y)
    for b in range(len(edges) - 1):
        m = good & (idx == b) & (m0 != 0)
        if m.sum() < 200: continue
        rows.append({"h": h, "bin": b, "m0_mean": m0[m].mean(), "y_mean": y[m].mean(), "y_se": y[m].std() / np.sqrt(m.sum()), "n": int(m.sum())})
B = pl.DataFrame(rows); B.write_csv("research/fv/bend_binned_allh.csv")
def beta(run, feat):
    c = pl.read_csv(f"reports/fv/{run}/curves.csv").filter((pl.col("weighting") == "W2_horizon") & (pl.col("feat") == feat))
    return c.group_by("h").agg(pl.col("beta").mean()).sort("h")["beta"].to_numpy()
hs = np.array(C.HORIZONS_S); b_bands = beta("bands", "m0"); b1 = beta("bands_bend", "m0"); b2 = beta("bands_bend", "b0")
# merge ± bins of equal rank: bins are symmetric around the median index
nb = len(edges) - 1; pairs = [(k, nb - 1 - k) for k in range(nb // 2)]
cols = plt.cm.viridis(np.linspace(0.1, 0.9, len(pairs)))
fig, ax = plt.subplots(1, 2, figsize=(15, 5.4))
for (lo, hi), col in zip(pairs, cols):
    g = B.filter(pl.col("bin").is_in([lo, hi]))
    agg = g.group_by("h").agg(a=pl.col("m0_mean").abs().mean(), r=(pl.col("y_mean") / pl.col("m0_mean")).mean(),
                              se=(pl.col("y_se") / pl.col("m0_mean").abs()).pow(2).sum().sqrt() / 2).sort("h")
    a = agg["a"][0]
    if a < 0.03: continue  # Why: the sub-tick bins (|m0| ≈ 0.014) carry BTC's own continuation, not the book's response; §2.3
    lab = f"|m0| ≈ {a:.2f} ({a/0.047:.0f} bp)"
    ax[0].errorbar(agg["h"], agg["r"], yerr=2 * agg["se"], fmt="o", ms=5, color=col, capsize=2, label=lab)
    ax[0].plot(hs, b1 + b2 * min(a, BEND_C), "-", lw=1.8, color=col)
ax[0].plot(hs, b_bands, "k:", lw=1.6, label="one β, bands run (all sizes)")
ax[0].set_xscale("log"); ax[0].set_xlabel("horizon h (s)"); ax[0].set_ylabel("pass-through  E[y | m0] / m0")
ax[0].set_title("data (dots, ±2 SE) vs the fitted effective rate β_m0(h) + β_b0(h)·min(|m0|, c) (lines)"); ax[0].legend(fontsize=8); ax[0].grid(alpha=0.25, which="both")
# right: the two coefficient curves themselves
ax[1].plot(hs, b_bands, "k:", lw=1.6, label="β_m0, bands run (one β)")
ax[1].plot(hs, b1, "o-", color="#1f8a4c", lw=1.8, label="β_m0, bend run (rate at size → 0)")
ax[1].plot(hs, b2, "s-", color="#c0392b", lw=1.8, label="β_b0, bend run (fall per unit of size)")
ax[1].plot(hs, b1 + b2 * BEND_C, "^-", color="#2b6cb0", lw=1.8, label=f"rate at and above the cap c = {BEND_C}")
ax[1].axhline(0, color="#999", lw=0.6); ax[1].set_xscale("log"); ax[1].set_xlabel("horizon h (s)"); ax[1].set_ylabel("coefficient (log-odds per unit)")
ax[1].set_title("the fitted curves that make the lines on the left"); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.25, which="both")
fig.tight_layout(); fig.savefig("research/fv/bend_curves_vs_data.png", dpi=130); print("saved")
print(B.filter(pl.col("h").is_in([0.1, 0.25, 1.0, 5.0, 60.0])).with_columns(pl.col("m0_mean", "y_mean", "y_se").round(4)).sort("h", "bin"))
