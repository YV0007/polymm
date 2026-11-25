"""The data behind the band run, before any model: how the target and the features are distributed and how they relate.
Three days (calm, mid, jump), score_ok rows. Writes research/fv/bands_data_shape.png and _binned.csv."""
import numpy as np, polars as pl
from pathlib import Path
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from polymm.fv import data as D, config as C
DAYS = ["2026-11-10", "2026-11-17", "2026-11-21"]
tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
HJ = {h: j for j, h in enumerate(C.HORIZONS_S)}
Y = {h: [] for h in C.HORIZONS_S}; M0, M4, U0, P = [], [], [], []
for d in DAYS:
    t = D.build_day(Path("data_vps"), d, tokens, strikes)
    ok = t["score_ok"] & np.isfinite(t["m0"]) & np.isfinite(t["m4"]) & np.isfinite(t["u0"])
    for h in C.HORIZONS_S:
        y = t["y"][HJ[h]].astype(float); y[~t["yok"][HJ[h]]] = np.nan; Y[h].append(y[ok])
    M0.append(t["m0"][ok].astype(float)); M4.append(t["m4"][ok].astype(float)); U0.append(t["u0"][ok].astype(float)); P.append(t["p"][ok].astype(float))
Y = {h: np.concatenate(v) for h, v in Y.items()}; m0, m4, u0, p = map(np.concatenate, (M0, M4, U0, P))
print("rows", len(m0))
# 1. the target: scale by horizon, zeros (tick floor), tails
print("h, sigma_h, sigma_h/sqrt(h), share y==0, kurtosis, q99.9/sigma")
for h in C.HORIZONS_S:
    y = Y[h]; y = y[np.isfinite(y)]; s = y.std()
    k = np.mean(y ** 4) / s ** 4
    print(f"{h:5} {s:.4f} {s/np.sqrt(h):.4f} {np.mean(y == 0):.3f} {k:7.1f} {np.quantile(np.abs(y), 0.999)/s:.1f}")
# 2. the features: sparsity and tails
for name, z in (("m0", m0), ("m4", m4), ("u0", u0)):
    print(name, f"sd {z.std():.4f} share==0 {np.mean(z == 0):.3f} share |z|>sd {np.mean(np.abs(z) > z.std()):.3f} kurt {np.mean(z**4)/z.std()**4:.0f}")
# 3. the relation: conditional mean of y(h) in bins of m0 (the linearity check), with SE
edges = np.quantile(m0[m0 != 0], [0.001, 0.01, 0.05, 0.15, 0.3, 0.5, 0.7, 0.85, 0.95, 0.99, 0.999])
edges = np.unique(np.concatenate([[-np.inf], edges, [np.inf]]))
rows = []
for h in (0.25, 1.0, 5.0):
    y = Y[h]; good = np.isfinite(y)
    idx = np.digitize(m0, edges) - 1
    for b in range(len(edges) - 1):
        m = good & (idx == b) & (m0 != 0)
        if m.sum() < 200: continue
        rows.append({"h": h, "m0_mean": m0[m].mean(), "y_mean": y[m].mean(), "y_se": y[m].std() / np.sqrt(m.sum()), "n": int(m.sum())})
B = pl.DataFrame(rows); B.write_csv("research/fv/bands_binned.csv")
fig, ax = plt.subplots(1, 3, figsize=(17, 4.6))
y = Y[1.0]; y = y[np.isfinite(y)] * 100 * p.mean() * (1 - p.mean())  # log-odds → cents at the typical p, for the eye
ax[0].hist(y, bins=np.linspace(-8, 8, 161), density=True, color="#2b6cb0", alpha=0.8, label="y(1 s), cents at p̄")
xx = np.linspace(-8, 8, 400); ax[0].plot(xx, np.exp(-xx**2 / (2 * y.std()**2)) / (y.std() * np.sqrt(2 * np.pi)), "k-", lw=1, label="normal, same sd")
ax[0].set_yscale("log"); ax[0].set_ylim(1e-5, 10); ax[0].set_xlabel("mid move over 1 s (¢)"); ax[0].set_title("the target has a spike at 0 and fat tails"); ax[0].legend(fontsize=8)
for h, col in ((0.25, "#1f8a4c"), (1.0, "#2b6cb0"), (5.0, "#e08a1e")):
    g = B.filter(pl.col("h") == h)
    ax[1].errorbar(g["m0_mean"], g["y_mean"], yerr=g["y_se"], fmt="o-", ms=4, color=col, label=f"h = {h} s")
ax[1].axhline(0, color="#999", lw=0.6); ax[1].axvline(0, color="#999", lw=0.6); ax[1].set_xlabel("m0: BTC move in the last 0.2 s (log-odds)"); ax[1].set_ylabel("mean mid move after h (log-odds)")
ax[1].set_title("conditional mean of the target given m0: concave at 0.25 s and 1 s"); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.25)
hs = np.array(C.HORIZONS_S); sig = np.array([np.nanstd(Y[h]) for h in hs])
ax[2].loglog(hs, sig, "o-", color="#1f8a4c", label="σ_h measured"); ax[2].loglog(hs, sig[3] * np.sqrt(hs), "--", color="#999", label="σ_1 · √h (random walk)")
ax[2].set_xlabel("horizon h (s)"); ax[2].set_ylabel("sd of x_{t+h} − x_t (log-odds)"); ax[2].set_title("how the mid's variance grows with h"); ax[2].legend(fontsize=8); ax[2].grid(alpha=0.25, which="both")
fig.tight_layout(); fig.savefig("research/fv/bands_data_shape.png", dpi=130)
print(B.with_columns(pl.col("m0_mean", "y_mean", "y_se").round(4)))
