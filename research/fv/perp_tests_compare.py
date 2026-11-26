"""Compare the evening test runs with the local perp baseline (research/fv_perp_tests.md): paired by test day, W2, cent RMSE
on all / jump / last rows at 0.25 and 1 s, plus the fitted β of the test columns. Usage: python perp_tests_compare.py"""
import numpy as np, polars as pl
from pathlib import Path
R = Path("reports/fv")
def rows(name):
    r = pl.read_csv(R / name / "rows.csv").filter((pl.col("metric") == "cent_rmse") & (pl.col("cand") == "model"))
    return r.select("day", "h", "block", "value")
base = rows("perp_base")
def paired(test):
    t = rows(test).rename({"value": "test"})
    j = base.join(t, on=["day", "h", "block"]).with_columns(((pl.col("test") - pl.col("value")) / pl.col("value") * 100).alias("pct"))
    out = []
    for (h, blk), g in sorted(j.group_by(["h", "block"]), key=lambda kv: (kv[0][0], kv[0][1])):
        if h not in (0.25, 1.0) or blk not in ("all", "jump", "last"): continue
        d = g["test"].to_numpy() - g["value"].to_numpy(); n = len(d)
        t_stat = d.mean() / (d.std(ddof=1) / np.sqrt(n)) if n > 1 and d.std(ddof=1) > 0 else np.nan
        out.append({"h": h, "block": blk, "base": g["value"].mean(), "test": g["test"].mean(), "pct": g["pct"].mean(),
                    "days_better": int((d < 0).sum()), "days": n, "t": t_stat})
    return pl.DataFrame(out)
def betas(name, feats):
    c = pl.read_csv(R / name / "curves.csv").filter((pl.col("weighting") == "W2_horizon") & pl.col("feat").is_in(feats) & pl.col("h").is_in([0.25, 1.0]))
    return c.group_by("feat", "h").agg(pl.col("beta").mean().alias("beta"), pl.col("beta").std().alias("sd"), pl.col("plateau").mean().alias("plateau")).sort("feat", "h")
for test, feats, note in (("perp_t1_scale", ["m0", "r0"], "r0 in bp; m0 in log-odds"),
                          ("perp_t2_twap", ["w0", "w1"], "w0 vs baseline m0"),
                          ("perp_t3_dir", ["m0t", "m0a"], "toward 0.5 vs away")):
    if not (R / test / "rows.csv").exists(): print(f"\n== {test}: not finished"); continue
    print(f"\n== {test} vs perp_base (W2, cent RMSE, mean over test days; pct = test − base in %)")
    with pl.Config(tbl_rows=20, float_precision=4, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True): print(paired(test))
    print(f"β (W2, mean ± fold sd), {note}:"); 
    with pl.Config(tbl_rows=20, float_precision=3, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True): print(betas(test, feats))
print("\nbaseline β m0:"); 
with pl.Config(float_precision=3, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True): print(betas("perp_base", ["m0", "b0"]))
