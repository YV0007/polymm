"""The mid's realised volatility against the volatility the digital implies for it.
Implied log-odds sd per second of the mid, if the book followed the model one for one: s_t · σ_t (σ = trailing BTC 1 s vol).
Realised: sd of the mid's 1 s log-odds move. Ratio per bucket of time to expiry and of σ; a right conversion gives a flat ratio
(≈ the 1 s pass-through, 0.46). Three days, score rows with finite s. Writes research/fv/implied_vs_realised_vol.{csv,png}."""
import numpy as np, polars as pl
from pathlib import Path
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from polymm.fv import data as D, config as C
DAYS = ["2026-11-10", "2026-11-17", "2026-11-21"]
tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
j1 = list(C.HORIZONS_S).index(1.0)
A = {k: [] for k in ("tau", "y1", "s", "sigma", "p")}
for d in DAYS:
    t = D.build_day(Path("data_vps"), d, tokens, strikes)
    ok = t["book_ok"] & np.isfinite(t["s"]) & np.isfinite(t["y"][j1]) & (t["tau"] >= 0) & (t["tau"] < 900) & np.isfinite(t["sigma"])
    for k, v in (("tau", t["tau"]), ("y1", t["y"][j1]), ("s", t["s"]), ("sigma", t["sigma"]), ("p", t["p"])):
        A[k].append(v[ok])
A = {k: np.concatenate(v) for k, v in A.items()}
imp = A["s"] * A["sigma"]  # implied log-odds sd over 1 s
rows = []
def bucket(mask, name, key):
    y = A["y1"][mask]; im = imp[mask]
    rows.append({"axis": name, "bucket": key, "n": int(mask.sum()), "realised_sd": float(np.sqrt(np.mean(y ** 2))),
                 "implied_sd_rms": float(np.sqrt(np.mean(im ** 2))), "implied_sd_med": float(np.median(im)),
                 "ratio_rms": float(np.sqrt(np.mean(y ** 2) / np.mean(im ** 2))), "ratio_med": float(np.sqrt(np.mean(y ** 2)) / np.median(im)),
                 "sigma_med_bp": float(np.median(A["sigma"][mask]) * 1e4), "abs_p_dev": float(np.mean(np.abs(A["p"][mask] - 0.5)))})
edges = np.arange(0, 901, 60)
for a, b in zip(edges[:-1], edges[1:]):
    bucket((A["tau"] >= a) & (A["tau"] < b), "tau", f"{a}-{b}")
core = (A["tau"] >= 120)
q = np.quantile(A["sigma"][core], [0, 0.2, 0.4, 0.6, 0.8, 1.0])
for i in range(5):
    bucket(core & (A["sigma"] >= q[i]) & (A["sigma"] <= q[i + 1]), "sigma", f"q{i+1}")
pe = [0, 0.1, 0.25, 0.4, 0.6, 0.75, 0.9, 1.0]
for a, b in zip(pe[:-1], pe[1:]):
    bucket(core & (A["p"] >= a) & (A["p"] < b), "p", f"{a}-{b}")
T = pl.DataFrame(rows); T.write_csv("research/fv/implied_vs_realised_vol.csv")
pl.Config.set_tbl_rows(60); pl.Config.set_tbl_width_chars(220)
print(T.with_columns(pl.col("realised_sd", "implied_sd_rms", "implied_sd_med", "ratio_rms", "ratio_med", "abs_p_dev").round(4), pl.col("sigma_med_bp").round(2)))
fig, ax = plt.subplots(1, 3, figsize=(17, 4.8))
g = T.filter(pl.col("axis") == "tau"); x = np.arange(len(g)) + 0.5
ax[0].plot(x, g["realised_sd"], "o-", color="#2b6cb0", lw=2, label="realised sd of the 1 s mid move (log-odds)")
ax[0].plot(x, g["implied_sd_rms"], "s-", color="#e08a1e", lw=2, label="implied by the digital: rms of s·σ")
ax[0].plot(x, g["implied_sd_med"], "s--", color="#e08a1e", lw=1.2, label="implied, median of s·σ")
ax[0].set_yscale("log"); ax[0].set_xticks(x[::2]); ax[0].set_xticklabels([f"{14-i}" for i in range(0, 15, 2)]); ax[0].set_xlabel("minutes to expiry"); ax[0].set_ylabel("log-odds per √s")
ax[0].set_title("realised vs implied volatility of the mid, by time to expiry"); ax[0].legend(fontsize=8); ax[0].grid(alpha=0.25, which="both")
ax[1].plot(x, g["ratio_med"], "o-", color="#1f8a4c", lw=2, label="realised / implied (median s·σ)")
ax[1].plot(x, g["ratio_rms"], "o--", color="#1f8a4c", lw=1.2, label="realised / implied (rms s·σ)")
ax[1].axhline(0.46, color="#999", ls=":", label="1 s pass-through β = 0.46")
ax[1].set_xticks(x[::2]); ax[1].set_xticklabels([f"{14-i}" for i in range(0, 15, 2)]); ax[1].set_xlabel("minutes to expiry"); ax[1].set_ylim(0, 2)
ax[1].set_title("the ratio: flat = the conversion is right"); ax[1].legend(fontsize=8); ax[1].grid(alpha=0.25)
gs = T.filter(pl.col("axis") == "sigma"); gp = T.filter(pl.col("axis") == "p")
ax[2].plot(gs["sigma_med_bp"], gs["ratio_med"], "o-", color="#c0392b", lw=2, label="by σ quintile (x = median σ, bp)")
ax2 = ax[2].twiny(); ax2.plot(gp["abs_p_dev"], gp["ratio_med"], "s-", color="#8e44ad", lw=2, label="by mid level (x = |p − 0.5|)")
ax[2].axhline(0.46, color="#999", ls=":"); ax[2].set_xlabel("σ, bp per √s (red)"); ax2.set_xlabel("|p − 0.5| (purple)"); ax[2].set_ylabel("realised / implied"); ax[2].set_ylim(0, 1.2)
h1, l1 = ax[2].get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax[2].legend(h1 + h2, l1 + l2, fontsize=8); ax[2].set_title("same ratio, first 13 min, by σ and by moneyness"); ax[2].grid(alpha=0.25)
fig.tight_layout(); fig.savefig("research/fv/implied_vs_realised_vol.png", dpi=130); print("saved")
