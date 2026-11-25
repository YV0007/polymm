"""D-066: the harness on the Binance perp against the same harness on the Binance spot, same days, same features.
Reads reports/fv/perp_bands_bend and reports/fv/spot_bands_bend_1114 (polymm-fv judge, W2 scored, feats m0..m4,u0,u1,b0),
writes research/fv/perp_*.csv and research/fv/perp_vs_spot.png. Usage: python research/fv/perp_compare.py [perp_run spot_run]."""
import sys, json, numpy as np, polars as pl
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
pl.Config.set_tbl_rows(80); pl.Config.set_tbl_cols(16); pl.Config.set_tbl_width_chars(220)
P = sys.argv[1] if len(sys.argv) > 1 else "reports/fv/perp_bands_bend"
S = sys.argv[2] if len(sys.argv) > 2 else "reports/fv/spot_bands_bend_1114"
QH = [0.25, 1.0]
W2 = "W2_horizon"
runs = {"perp": json.load(open(f"{P}/run.json")), "spot": json.load(open(f"{S}/run.json"))}
print("runs:", {k: (v["btc_source"], v["config_hash"], v["days"][0], v["days"][-1], len(v["days"]), v["jump_days"]) for k, v in runs.items()})
assert runs["perp"]["days"] == runs["spot"]["days"], "the two runs must cover the same days"

# 1. RMS cents by block, mean over the common test days; paired per-day perp-vs-spot on the model
rp, rs = pl.read_csv(f"{P}/rows.csv"), pl.read_csv(f"{S}/rows.csv")
def rms(R, cand, name):
    return R.filter((pl.col("metric") == "cent_rmse") & (pl.col("cand") == cand) & pl.col("h").is_in(QH)).select("day", "h", "block", pl.col("value").alias(name))
T = (rms(rp, "zero", "zero_perp").join(rms(rs, "zero", "zero_spot"), on=["day", "h", "block"])
     .join(rms(rp, "kalman", "kalman_perp"), on=["day", "h", "block"]).join(rms(rs, "kalman", "kalman_spot"), on=["day", "h", "block"])
     .join(rms(rp, "model", "model_perp"), on=["day", "h", "block"]).join(rms(rs, "model", "model_spot"), on=["day", "h", "block"]))
T = T.with_columns(d_model=pl.col("model_spot") - pl.col("model_perp"), d_kalman=pl.col("kalman_spot") - pl.col("kalman_perp"))
T.write_csv("research/fv/perp_blocks.csv")
rows = []
for blk in ("all", "jump", "move:1.0-2.0bp", "move:2.0-5.0bp", "move:5.0-infbp", "last"):
    for h in QH:
        g = T.filter((pl.col("block") == blk) & (pl.col("h") == h))
        if g.height == 0: continue
        d = g["d_model"].to_numpy(); n = len(d)
        rows.append({"block": blk, "h": h, "n_days": n, "zero_perp": g["zero_perp"].mean(), "zero_spot": g["zero_spot"].mean(),
                     "kalman_perp": g["kalman_perp"].mean(), "kalman_spot": g["kalman_spot"].mean(), "model_perp": g["model_perp"].mean(), "model_spot": g["model_spot"].mean(),
                     "pct_perp_vs_spot": 100 * (1 - g["model_perp"].mean() / g["model_spot"].mean()),
                     "days_perp_better": int((d > 0).sum()), "t_perp_vs_spot": float(d.mean() / d.std(ddof=1) * np.sqrt(n)) if n > 1 else float("nan"),
                     "days_perp_beats_own_kalman": int((g["kalman_perp"] > g["model_perp"]).sum()), "days_spot_beats_own_kalman": int((g["kalman_spot"] > g["model_spot"]).sum())})
B = pl.DataFrame(rows)
print("\nRMS cents by block, mean over the common test days (note: the jump and move blocks are defined on each source's own 1 s BTC move, so their rows differ):")
print(B.with_columns(pl.col("^(zero|kalman|model)_.*$").round(4), pl.col("pct_perp_vs_spot", "t_perp_vs_spot").round(2)))
B.write_csv("research/fv/perp_summary.csv")

# 2. D14 of each run: vs zero and vs Kalman at the quote horizons, all and jump rows
d14 = []
for lab, run in (("perp", P), ("spot", S)):
    d = pl.read_csv(f"{run}/d14_model.csv").filter(pl.col("h").is_in(QH) & pl.col("block").is_in(["all", "jump"])).with_columns(pl.lit(lab).alias("source"))
    d14.append(d.select("source", "bench", "block", "h", "n", "wins", "sign_threshold", "mean", "se", "t", "tier", "jump_days_mean", "jump_days_ok"))
D14 = pl.concat(d14).sort("bench", "block", "h", "source")
print("\nD14 (gain in RMS ¢ over the benchmark, paired by test day):"); print(D14.with_columns(pl.col("mean", "se", "jump_days_mean").round(4), pl.col("t").round(2)))
D14.write_csv("research/fv/perp_d14.csv")

# 3. curves: plateau and β at 0.25 / 1 s per feature, mean ± fold sd, both sources; the fresh band per fold (drift)
cur = []
for lab, run in (("perp", P), ("spot", S)):
    c = pl.read_csv(f"{run}/curves.csv").filter(pl.col("weighting") == W2)
    g = (c.group_by("feat", "h").agg(pl.col("beta").mean().alias("beta"), pl.col("beta").std().alias("beta_sd"), pl.col("plateau").mean().alias("plateau"),
                                      pl.col("plateau").std().alias("plateau_sd"), pl.col("half_time").mean().alias("t50"), pl.len().alias("folds"))
         .with_columns(pl.lit(lab).alias("source")))
    cur.append(g)
CU = pl.concat(cur).sort("feat", "h", "source")
CU.write_csv("research/fv/perp_curves.csv")
print("\nβ(h) at the quote horizons and the plateau (W2, mean ± fold sd):")
print(CU.filter(pl.col("h").is_in(QH)).select("feat", "h", "source", "beta", "beta_sd", "plateau", "plateau_sd", "t50", "folds").with_columns(pl.col("beta", "beta_sd", "plateau", "plateau_sd", "t50").round(3)))
fresh = []
for lab, run in (("perp", P), ("spot", S)):
    f = pl.read_csv(f"{run}/folds.csv").select("test_day", "lam_scored", "kalman_kappa", "kalman_gain", "kalman_pass", pl.col("plateau_m0").alias(f"plateau_m0_{lab}"), pl.col("plateau_b0").alias(f"plateau_b0_{lab}"))
    fresh.append(f)
FR = fresh[0].join(fresh[1], on="test_day", suffix="_spot")
print("\nper fold: λ, Kalman grid point, fresh-band plateau and b0 plateau, perp then spot:"); print(FR.with_columns(pl.col("^plateau.*$").round(3)))
FR.write_csv("research/fv/perp_folds.csv")

# 4. the size term per source: sign count and t at 0.25 / 1 / 5 s
for lab, run in (("perp", P), ("spot", S)):
    c = pl.read_csv(f"{run}/curves.csv").filter((pl.col("weighting") == W2) & (pl.col("feat") == "b0"))
    for h in (0.25, 1.0, 5.0):
        v = c.filter(pl.col("h") == h)["beta"].to_numpy()
        print(f"  {lab} h={h:<5} β_b0 mean {v.mean():+.3f} fold sd {v.std(ddof=1):.3f} t {v.mean()/v.std(ddof=1)*np.sqrt(len(v)):+.1f} negative on {int((v<0).sum())} of {len(v)} folds")

# 5. days: coverage and scale per source
dp, ds = pl.read_csv(f"{P}/days.csv"), pl.read_csv(f"{S}/days.csv")
DY = dp.select("day", pl.col("spot_ok").alias("btc_ok_perp"), pl.col("score_ok").alias("score_ok_perp"), pl.col("jump_rows").alias("jump_rows_perp"),
               pl.col("moves_ge5bp_1s").alias("ge5bp_perp"), pl.col("rv_1s_bp").alias("rv1s_perp"), pl.col("s_med").alias("s_med_perp")).join(
     ds.select("day", pl.col("spot_ok").alias("btc_ok_spot"), pl.col("score_ok").alias("score_ok_spot"), pl.col("jump_rows").alias("jump_rows_spot"),
               pl.col("moves_ge5bp_1s").alias("ge5bp_spot"), pl.col("rv_1s_bp").alias("rv1s_spot"), pl.col("s_med").alias("s_med_spot")), on="day")
print("\ndays:"); print(DY.with_columns(pl.col("^(btc_ok|score_ok|rv1s|s_med).*$").round(3)))
DY.write_csv("research/fv/perp_days.csv")

# 6. leakage and D13
for lab, run in (("perp", P), ("spot", S)):
    try:
        L = pl.read_csv(f"{run}/leakage.csv"); print(f"\nleakage {lab}:"); print(L)
    except FileNotFoundError:
        print(f"\nleakage {lab}: not run")
    D13 = pl.read_csv(f"{run}/d13.csv").filter(pl.col("feat").is_in(["m0", "b0"]) & pl.col("h").is_in(QH))
    print(f"D13 {lab} (m0, b0):"); print(D13.with_columns(pl.col("beta_mean", "delta_vs_W2", "fold_sd_W2").round(4)))

# 7. figure: per-day RMS at 1 s and 0.25 s (all rows) for zero / Kalman / model on both sources, and the m0 curve per source
fig, ax = plt.subplots(1, 3, figsize=(18, 4.8))
for i, h in enumerate(QH):
    g = T.filter((pl.col("block") == "all") & (pl.col("h") == h)).sort("day")
    xi = np.arange(g.height); days = [d[5:] for d in g["day"].to_list()]
    for col, lab, st in (("zero_spot", "zero", "k:"), ("kalman_spot", "Kalman, spot", "b--"), ("kalman_perp", "Kalman, perp", "b-"), ("model_spot", "model, spot", "g--"), ("model_perp", "model, perp", "g-")):
        ax[i].plot(xi, g[col].to_numpy(), st, lw=1.4, label=lab)
    ax[i].set_xticks(xi); ax[i].set_xticklabels(days, rotation=45, fontsize=8); ax[i].set_ylabel("RMS cent error, all scored rows"); ax[i].set_title(f"h = {h} s, per test day"); ax[i].grid(alpha=0.25); ax[i].legend(fontsize=8)
for lab, st in (("perp", "-"), ("spot", "--")):
    for feat, col in (("m0", "C0"), ("m1", "C1"), ("m2", "C2")):
        g = CU.filter((pl.col("source") == lab) & (pl.col("feat") == feat)).sort("h")
        ax[2].plot(g["h"].to_numpy(), g["beta"].to_numpy(), st, color=col, marker="o", ms=3, label=f"{feat}, {lab}")
ax[2].set_xscale("log"); ax[2].set_xlabel("horizon h (s)"); ax[2].set_ylabel("β(h), W2 fold mean"); ax[2].set_title("age bands m0–m2: perp (solid) vs spot (dashed)"); ax[2].grid(alpha=0.25); ax[2].legend(fontsize=7, ncol=2)
fig.tight_layout(); fig.savefig("research/fv/perp_vs_spot.png", dpi=110)
print("\nwrote research/fv/perp_{blocks,summary,d14,curves,folds,days}.csv and research/fv/perp_vs_spot.png")
