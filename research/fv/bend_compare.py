"""Bent feature b0 = m0·min(|m0|, c) against the bands run: same judge, same days, one more column.
Reads reports/fv/bands (seven features) and reports/fv/bands_bend (eight), writes research/fv/bend_*.csv/png."""
import sys, json, numpy as np, polars as pl
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
pl.Config.set_tbl_rows(60); pl.Config.set_tbl_cols(14); pl.Config.set_tbl_width_chars(200)
A, B = "reports/fv/bands", "reports/fv/bands_bend"
QH = [0.25, 1.0]
# 1. the new coefficient: per fold, sign count, tier (D13 is W1/W3 vs W2; the sign test is ours, 10 of 13 like D14)
cv = pl.read_csv(f"{B}/curves.csv").filter(pl.col("weighting") == "W2_horizon")
b0 = cv.filter(pl.col("feat") == "b0").pivot(index="fold", on="h", values="beta").sort("fold")
print("β_b0 per fold (W2):"); print(b0.with_columns(pl.all().exclude("fold").round(3)))
for h in (0.1, 0.25, 0.5, 1.0, 2.0, 5.0):
    v = cv.filter((pl.col("feat") == "b0") & (pl.col("h") == h))["beta"].to_numpy()
    print(f"  h={h:<5} β_b0 mean {v.mean():+.3f} fold sd {v.std(ddof=1):.3f} t {v.mean()/v.std(ddof=1)*np.sqrt(len(v)):+.1f} negative on {int((v<0).sum())} of {len(v)} folds")
m0 = cv.filter(pl.col("feat") == "m0").group_by("h").agg(pl.col("beta").mean()).sort("h")
b0m = cv.filter(pl.col("feat") == "b0").group_by("h").agg(pl.col("beta").mean()).sort("h")
m0a = pl.read_csv(f"{A}/curves.csv").filter((pl.col("weighting") == "W2_horizon") & (pl.col("feat") == "m0")).group_by("h").agg(pl.col("beta").mean()).sort("h")
eff = m0.join(b0m, on="h", suffix="_b").join(m0a, on="h", suffix="_bands")
from polymm.fv.data import BEND_C
eff = eff.with_columns(rate_1bp=pl.col("beta") + pl.col("beta_b") * 0.05, rate_5bp=pl.col("beta") + pl.col("beta_b") * 0.23,
                       rate_25bp=pl.col("beta") + pl.col("beta_b") * BEND_C).rename({"beta": "beta_m0_bend", "beta_b": "beta_b0", "beta_bands": "beta_m0_bands"})
print("\neffective pass-through rate β1 + β2·min(|m0|, c):"); print(eff.with_columns(pl.all().exclude("h").round(3)))
eff.write_csv("research/fv/bend_rates.csv")
# 2. blocks per day: RMS cents of bands model, bend model, Kalman
ra, rb = pl.read_csv(f"{A}/rows.csv"), pl.read_csv(f"{B}/rows.csv")
def rms(R, cand, name):
    return R.filter((pl.col("metric") == "cent_rmse") & (pl.col("cand") == cand) & pl.col("h").is_in(QH)).select("day", "h", "block", pl.col("value").alias(name))
T = rms(ra, "model", "bands").join(rms(rb, "model", "bend"), on=["day", "h", "block"]).join(rms(ra, "kalman", "kalman"), on=["day", "h", "block"]).join(rms(ra, "zero", "zero"), on=["day", "h", "block"])
T = T.with_columns(d_bands=pl.col("bands") - pl.col("bend"), d_kalman=pl.col("kalman") - pl.col("bend"))
T.write_csv("research/fv/bend_blocks.csv")
rows = []
for blk in ("all", "jump", "move:1.0-2.0bp", "move:2.0-5.0bp", "move:5.0-infbp", "last"):
    for h in QH:
        g = T.filter((pl.col("block") == blk) & (pl.col("h") == h))
        if g.height == 0: continue
        rows.append({"block": blk, "h": h, "zero": g["zero"].mean(), "kalman": g["kalman"].mean(), "bands": g["bands"].mean(), "bend": g["bend"].mean(),
                     "pct_vs_bands": 100 * (1 - g["bend"].mean() / g["bands"].mean()), "days_beat_bands": int((g["d_bands"] > 0).sum()),
                     "days_beat_kalman": int((g["d_kalman"] > 0).sum()), "bands_beat_kalman": int((g["kalman"] > g["bands"]).sum()), "n": g.height})
S = pl.DataFrame(rows); print("\nRMS cents, mean over test days (days: of 13):"); print(S.with_columns(pl.col("zero", "kalman", "bands", "bend").round(4), pl.col("pct_vs_bands").round(2)))
S.write_csv("research/fv/bend_summary.csv")
# 3. verdicts: D14 of the bend model vs Kalman on jump rows, jump-day hold-out
for run, lab in ((A, "bands"), (B, "bend")):
    d = pl.read_csv(f"{run}/d14_model.csv").filter((pl.col("bench") == "kalman") & pl.col("h").is_in(QH))
    print(f"\nD14 {lab} vs Kalman:"); print(d.select("block", "h", "wins", "mean", "se", "t", "tier", "jump_days_mean", "jump_days_ok").with_columns(pl.col("mean", "se").round(5), pl.col("t").round(2)))
# 4. λ, leakage, D13
f = pl.read_csv(f"{B}/folds.csv"); print("\nλ per fold:", f["lam_scored"].to_list())
L = pl.read_csv(f"{B}/leakage.csv"); print("leakage:"); print(L)
D13 = pl.read_csv(f"{B}/d13.csv").filter(pl.col("feat") == "b0"); print("D13 (b0, W1/W3 vs W2):"); print(D13.with_columns(pl.col("beta_mean", "delta_vs_W2", "fold_sd_W2").round(4)))
print("jump days of the run:", json.load(open(f"{B}/run.json")).get("jump_days"))
