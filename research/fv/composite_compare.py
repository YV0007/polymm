"""Compare the composite runs with the perp baseline (research/fv_composite.md, D-070): paired by test day, W2, cent RMSE on
all / jump / last rows at 0.25 and 1 s, days better, t; β of m0 and b0; the per-day weights and noise shares the composite
used; and, from the day tables, the ratio sd(implied 2 s move) / sd(realised 2 s move) per source (D-060 found 1.3 on the spot).
Usage: .venv/bin/python research/fv/composite_compare.py [--tables]   (--tables builds 2 × 9 day tables, ~3 min, 1.3 GB)"""
import argparse, json, sys
from pathlib import Path
import numpy as np, polars as pl
R = Path("reports/fv"); OUT = Path("research/fv")
BASE = "perp_base9"
RUNS = ("comp_eq", "comp_prec", "comp_bnokx")
pl.Config.set_tbl_rows(40); pl.Config.set_tbl_width_chars(200); pl.Config.set_tbl_hide_dataframe_shape(True); pl.Config.set_tbl_hide_column_data_types(True)


def rows(name):
    r = pl.read_csv(R / name / "rows.csv").filter((pl.col("metric") == "cent_rmse") & (pl.col("cand") == "model"))
    return r.select("day", "h", "block", "value")


def paired(base, test):
    j = rows(base).join(rows(test).rename({"value": "test"}), on=["day", "h", "block"])
    out = []
    for (h, blk), g in sorted(j.group_by(["h", "block"]), key=lambda kv: (kv[0][0], kv[0][1])):
        if h not in (0.25, 1.0) or blk not in ("all", "jump", "last"):
            continue
        d = g["test"].to_numpy() - g["value"].to_numpy(); n = len(d)
        t = d.mean() / (d.std(ddof=1) / np.sqrt(n)) if n > 1 and d.std(ddof=1) > 0 else np.nan
        out.append({"run": test, "h": h, "block": blk, "base": g["value"].mean(), "test": g["test"].mean(),
                    "pct": 100 * (g["test"].mean() / g["value"].mean() - 1), "days_better": int((d < 0).sum()), "days": n, "t": t})
    return pl.DataFrame(out)


def betas(name, feats=("m0", "b0")):
    c = pl.read_csv(R / name / "curves.csv").filter((pl.col("weighting") == "W2_horizon") & pl.col("feat").is_in(list(feats)) & pl.col("h").is_in([0.25, 1.0]))
    return (c.group_by("feat", "h").agg(pl.col("beta").mean().alias("beta"), pl.col("beta").std().alias("sd"), pl.col("plateau").mean().alias("plateau"))
            .with_columns(pl.lit(name).alias("run")).sort("feat", "h"))


def weights_table():
    """Per day: the weights and noise shares each composite run used (reports/fv/cache/composite/runs/<hash>/<day>.json)."""
    out = []
    for run in RUNS:
        rj = R / run / "run.json"
        if not rj.exists():
            continue
        h = json.loads(rj.read_text())["config_hash"]
        for f in sorted((R / "cache" / "composite" / "runs" / h).glob("*.json")):
            d = json.loads(f.read_text())
            row = {"run": run, "day": d["day"], "fit_day": d.get("fit_day"), "fallback": d.get("fallback", False), "n_fit": d.get("n"),
                   "defined": d["coverage"]["defined"] / d["coverage"]["bins"], "all_valid": d["coverage"]["all_valid"] / d["coverage"]["bins"],
                   "bridges": d["coverage"]["bridges"], "level_diff_bp": d["coverage"]["anchor_level_diff_bp"]}
            for v, w in d["weights"].items():
                s = {"binance_perp_bbo": "bn", "okx_bbo": "okx", "bybit_book": "bybit"}[v]
                row[f"w_{s}"] = w
                row[f"noise_{s}"] = d.get("noise_share", {}).get(v)
            if d.get("corr"):
                for k, c in d["corr"].items():
                    a, b = k.split("|")
                    row[f"corr_{a[:2]}_{b[:2]}"] = c
            out.append(row)
    return pl.DataFrame(out)


def implied_realised(days):
    """sd(implied 2 s move) / sd(realised 2 s move) on the fit rows per day: gu = s·ΔlnB(2 s), gv = Δx(2 s) of the day table."""
    from polymm.fv import config as C, data as D
    tokens, strikes = D.load_tokens(Path("data_vps")), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet"))
    out = []
    for src, kw in (("perp", {}), ("composite", {"weights": "precision"})):
        C.set_btc_source(src, **kw)
        for day in days:
            t = D.build_day(Path("data_vps"), day, tokens, strikes)
            ok = t["fit_ok"] & np.isfinite(t["gu"]) & np.isfinite(t["gv"])
            gu, gv = t["gu"][ok].astype(float), t["gv"][ok].astype(float)
            out.append({"source": src, "day": day, "n": int(ok.sum()), "sd_implied": float(np.sqrt(np.mean(gu ** 2))), "sd_realised": float(np.sqrt(np.mean(gv ** 2))),
                        "ratio": float(np.sqrt(np.mean(gu ** 2) / np.mean(gv ** 2))), "beta_2s": float(np.sum(gu * gv) / np.sum(gu ** 2)),
                        "spot_ok": float(t["spot_ok"].mean())})
            del t
    C.set_btc_source("perp")
    return pl.DataFrame(out)


def row_matched(base: str = "perp_base9_jc", test: str = "comp_eq"):
    """The row-matched jump check (caveat 1): the perp rerun with --jump-ref composite against the composite run, whose jump
    rows are the composite's own. Returns the paired table and the per-day jump-row counts of both (they should agree
    up to the rows where score_ok differs between the sources)."""
    if not (R / base / "rows.csv").exists():
        return None, None
    n = (rows_n(base).rename({"n": "n_base"}).join(rows_n(test).rename({"n": "n_test"}), on=["day", "h", "block"])
         .filter((pl.col("h") == 0.25) & (pl.col("block") == "jump")).select("day", "n_base", "n_test")
         .with_columns((pl.col("n_test") / pl.col("n_base") - 1).alias("rel")).sort("day"))
    return paired(base, test), n


def rows_n(name):
    r = pl.read_csv(R / name / "rows.csv").filter((pl.col("metric") == "cent_rmse") & (pl.col("cand") == "model"))
    return r.select("day", "h", "block", "n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--tables", action="store_true"); a = ap.parse_args()
    PM, NM = row_matched()
    if PM is not None:
        PM.write_csv(OUT / "composite_jump_matched.csv")
        print("== row-matched (jump rows defined on the composite for both): perp_base9_jc vs comp_eq")
        print(PM.with_columns(pl.col("base", "test").round(4), pl.col("pct", "t").round(2)))
        print(NM.with_columns(pl.col("rel").round(4)))
    P = pl.concat([paired(BASE, r) for r in RUNS if (R / r / "rows.csv").exists()])
    P.write_csv(OUT / "composite_paired.csv")
    print(f"== composite runs vs {BASE} (W2, cent RMSE, mean over the paired test days; pct = test − base in %)")
    print(P.with_columns(pl.col("base", "test").round(4), pl.col("pct", "t").round(2)))
    Bt = pl.concat([betas(r) for r in (BASE, *RUNS) if (R / r / "curves.csv").exists()]).select("run", "feat", "h", "beta", "sd", "plateau")
    Bt.write_csv(OUT / "composite_betas.csv")
    print("\n== β (W2, mean ± fold sd)"); print(Bt.with_columns(pl.col("beta", "sd", "plateau").round(3)))
    W = weights_table(); W.write_csv(OUT / "composite_weights.csv")
    print("\n== weights and noise shares per day (fitted on the previous day)")
    print(W.filter(pl.col("run") == "comp_prec").select(pl.exclude("run", "n_fit", "bridges")).with_columns(pl.col(pl.Float64).round(3)))
    print(W.filter(pl.col("run") == "comp_bnokx").select("day", "w_bn", "w_okx", "noise_bn", "noise_okx", "level_diff_bp").with_columns(pl.col(pl.Float64).round(3)))
    if a.tables:
        days = json.loads((R / BASE / "run.json").read_text())["days"]
        test_days = sorted(set(rows(BASE)["day"].to_list()))
        IR = implied_realised(test_days); IR.write_csv(OUT / "composite_implied_realised.csv")
        print("\n== sd(implied 2 s) / sd(realised 2 s) on fit rows, per source and day")
        print(IR.with_columns(pl.col("sd_implied", "sd_realised", "ratio", "beta_2s", "spot_ok").round(4)))
        print(IR.group_by("source").agg(pl.col("ratio").mean(), pl.col("beta_2s").mean(), pl.col("spot_ok").mean()).sort("source"))
