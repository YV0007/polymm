"""Guard test (research/fv_guard120.md): does minute 13 (τ 60–120 s) pull the body's shared weights?

Compares the current fit `comp_eq` (EDGE_S (30, 60)) with `guard_e120` (EDGE_S (30, 120)), paired by test day, on rows defined
identically in both runs. Why not the judges' own blocks: `score_ok` and `last_ok` follow EDGE_S, so under edge 120 the judge's
`tau:60-120s` block is empty and `last` covers 0–120 s. Here each test-day table is rebuilt once (default masks), the fold's W2 β at
0.25 s and 1 s is read from `curves.csv` (ŷ(h) = zᵀβ(h), so one vector per horizon is the whole forecast), and both fits are scored
on body = τ ≥ 120 s and block = 60 ≤ τ < 120 s.

(a) β shift / SE, two yardsticks: the i.i.d. OLS SE of the per-horizon fit from the cached sufficient statistics (understates the true
    SE because 100 ms rows overlap, so shift/SE is an upper bound), and the fold-to-fold sd of β in the baseline.
(b) body cent RMSE, paired t over the nine test days.   (c) block cent RMSE: in-fit under e60, out-of-fit under e120.
(d) heterogeneity Q = Σ_j (β_block,j − β_body,j)² / (SE²_block,j + SE²_body,j), block fit per day on 60–120 s fit rows, body = the
    pooled e120 fit (all 11 days); χ²(8) under homogeneity, inflated by the same overlap.

Usage: .venv/bin/python research/fv/guard120_compare.py          (≈ 2 min: nine day tables)
"""
from __future__ import annotations

import json
import pickle
import time
from pathlib import Path

import numpy as np
import polars as pl

from polymm.fv import config as C
from polymm.fv import stats as S
from polymm.fv.judge import DayStore
from polymm.fv.metrics import logistic

R, OUT = Path("reports/fv"), Path("research/fv")
BASE, TEST = "comp_eq", "guard_e120"
FEATS = ["m0", "m1", "m2", "m3", "m4", "u0", "u1", "b0"]
HS = (0.25, 1.0)
HJ = {h: C.HORIZONS_S.index(h) for h in HS}
J = len(FEATS)
T_EDGE = 120.0  # the block boundary; rows below it are the block, at or above it the body
CFG = pl.Config(tbl_rows=40, float_precision=4, tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True)

# Why the composite is set here: the day tables must be the same lnB the two judges saw; EDGE_S stays at its default (60), so the
# baseline hash is reproduced and only the masks (which we redefine below) depend on it.
C.set_btc_source("composite", "equal")
runs = {k: json.loads((R / k / "run.json").read_text()) for k in (BASE, TEST)}
assert runs[BASE]["config_hash"] == C.config_hash(), (runs[BASE]["config_hash"], C.config_hash())
assert runs[BASE]["days"] == runs[TEST]["days"] and runs[BASE]["feats"] == FEATS == runs[TEST]["feats"]
DAYS = runs[BASE]["days"]


def betas(name: str) -> dict[tuple[str, float], np.ndarray]:
    """{(test_day, h): β vector in FEATS order} of the scored W2 fit."""
    c = pl.read_csv(R / name / "curves.csv").filter((pl.col("weighting") == "W2_horizon") & pl.col("h").is_in(list(HS)))
    out = {}
    for (day, h), g in c.group_by(["day", "h"]):
        d = dict(zip(g["feat"].to_list(), g["beta"].to_list()))
        out[(day, float(h))] = np.array([d[f] for f in FEATS])
    return out


def pieces(name: str, day: str) -> dict:
    with open(R / "cache" / f"{day}_{'+'.join(FEATS)}_{runs[name]['config_hash']}.pkl", "rb") as f:
        return pickle.load(f)


def ols(Ssum: np.ndarray, ssum: np.ndarray, yy: float, n: float) -> tuple[np.ndarray, np.ndarray]:
    """Per-horizon OLS from sufficient statistics: β = S⁻¹ s, cov = σ̂² S⁻¹ with σ̂² = (yy − 2βᵀs + βᵀSβ)/(n − J)."""
    Sinv = np.linalg.inv(Ssum)
    b = Sinv @ ssum
    rss = yy - 2 * b @ ssum + b @ Ssum @ b
    return b, Sinv * (rss / max(n - J, 1.0))


def pooled(name: str, days: list[str], j: int) -> tuple[np.ndarray, np.ndarray]:
    st = [pieces(name, d)["stats"]["plain"] for d in days]
    return ols(sum(s["S"][j] for s in st), sum(s["s"][j] for s in st), sum(s["yy"][j] for s in st), sum(s["n"][j] for s in st))


B = {k: betas(k) for k in (BASE, TEST)}
test_days = sorted({d for d, _ in B[BASE]})
folds = {d: DAYS[:DAYS.index(d)] for d in test_days}  # fold i trains on the days before its test day

# ---- (a) coefficient shifts -----------------------------------------------------------------------------------------------------
rows_a = []
for h in HS:
    j = HJ[h]
    shifts = np.array([B[TEST][(d, h)] - B[BASE][(d, h)] for d in test_days])  # folds × J
    base_b = np.array([B[BASE][(d, h)] for d in test_days])
    # Why the SE of the LAST fold: it has the most training days (10), so it is the smallest i.i.d. SE: the strictest yardstick.
    _, cov = pooled(BASE, folds[test_days[-1]], j)
    se_iid = np.sqrt(np.diag(cov))
    for k, f in enumerate(FEATS):
        rows_a.append({"h": h, "feat": f, "beta_e60": base_b[:, k].mean(), "beta_e120": base_b[:, k].mean() + shifts[:, k].mean(),
                       "shift": shifts[:, k].mean(), "shift_pct": 100 * shifts[:, k].mean() / base_b[:, k].mean(),
                       "se_iid": se_iid[k], "shift_over_se": shifts[:, k].mean() / se_iid[k],
                       "fold_sd": base_b[:, k].std(ddof=1), "shift_over_fold_sd": shifts[:, k].mean() / base_b[:, k].std(ddof=1),
                       "folds_same_sign": int((np.sign(shifts[:, k]) == np.sign(shifts[:, k].mean())).sum())})
A = pl.DataFrame(rows_a)
A.write_csv(OUT / "guard120_betas.csv")
print("\n(a) W2 β, mean over the nine folds; shift = e120 − e60; se_iid = i.i.d. OLS SE of the 10-day fold (a lower bound on the true SE)")
with CFG:
    print(A)

# ---- (b), (c), (d): one pass over the nine test-day tables -------------------------------------------------------------------------
store = DayStore(Path("data_vps"), Path("reports/fair/reference/markets_ref.parquet"), R / "cache", FEATS)
body_ref = {h: pooled(TEST, DAYS, HJ[h]) for h in HS}  # (β_body, cov_body) of the pooled e120 fit, all 11 days
err_rows, het_rows, block_stats = [], [], {h: [] for h in HS}
t0 = time.time()
for day in test_days:
    t = store.table(day)
    Z = S.design(t, FEATS)
    Zf = np.where(np.isfinite(Z), Z, 0.0)
    x = t["x"].astype(np.float64)
    tau = t["tau"].astype(np.float64)
    body = t["score_ok"] & (tau >= T_EDGE)  # score_ok under the default edge already has τ ≥ 60 and s_in ≥ 30
    block = t["score_ok"] & (tau < T_EDGE)
    fit_block = t["fit_ok"] & (tau < T_EDGE) & np.all(np.isfinite(Z), axis=1)
    for h in HS:
        j = HJ[h]
        y = t["y"][j].astype(np.float64)
        ok = t["yok"][j] & np.isfinite(y)
        p_fut = logistic(x + y)
        fc = {"zero": np.zeros_like(x), "e60": Zf @ B[BASE][(day, h)], "e120": Zf @ B[TEST][(day, h)]}
        for name, yh in fc.items():
            ce = 100.0 * np.abs(logistic(x + yh) - p_fut)
            for bname, bm in (("body", body), ("block", block)):
                m = bm & ok
                err_rows.append({"day": day, "h": h, "fit": name, "block": bname, "cent_rmse": float(np.sqrt(np.mean(ce[m] ** 2))), "n": int(m.sum())})
        # (d) the block's own fit on this day
        m = fit_block & ok
        Zm, ym = Z[m], y[m]
        Sb, sb, yyb, nb = Zm.T @ Zm, Zm.T @ ym, float(ym @ ym), float(m.sum())
        block_stats[h].append((Sb, sb, yyb, nb))
        bb, cb = ols(Sb, sb, yyb, nb)
        b0, c0 = body_ref[h]
        q = float(np.sum((bb - b0) ** 2 / (np.diag(cb) + np.diag(c0))))
        het_rows.append({"day": day, "h": h, "n_block": int(nb), "Q": q, **{f"ratio_{f}": bb[k] / b0[k] for k, f in enumerate(FEATS)}})
    store._tables.pop(day, None)  # Why: one table is ~100 MB; the store keeps up to three, we need one
    print(f"  {day} scored ({time.time() - t0:.0f} s)")

E = pl.DataFrame(err_rows)
E.write_csv(OUT / "guard120_errors.csv")


def paired(block: str) -> pl.DataFrame:
    out = []
    for h in HS:
        g = E.filter((pl.col("h") == h) & (pl.col("block") == block)).pivot(on="fit", index="day", values="cent_rmse").sort("day")
        a, b, z = g["e60"].to_numpy(), g["e120"].to_numpy(), g["zero"].to_numpy()
        d = b - a
        n = len(d)
        out.append({"block": block, "h": h, "zero": z.mean(), "e60": a.mean(), "e120": b.mean(), "diff": d.mean(), "diff_pct": 100 * d.mean() / a.mean(),
                    "days_e120_better": int((d < 0).sum()), "days": n, "t_paired": d.mean() / (d.std(ddof=1) / np.sqrt(n)) if d.std(ddof=1) > 0 else float("nan"),
                    "rows_per_day": int(g.join(E.filter((pl.col("h") == h) & (pl.col("block") == block) & (pl.col("fit") == "e60")).select("day", "n"), on="day")["n"].mean())})
    return pl.DataFrame(out)


print("\n(b) body rows (τ ≥ 120 s): cent RMSE, mean over the nine test days; diff = e120 − e60, paired t over days")
with CFG:
    print(paired("body"))
print("\n(c) block rows (60 ≤ τ < 120 s): e60 in-fit, e120 out-of-fit with the body weights")
with CFG:
    print(paired("block"))

# (d) pooled block fit over the nine test days against the pooled e120 body fit
Hd = pl.DataFrame(het_rows)
pooled_rows = []
for h in HS:
    Sb = sum(s for s, _, _, _ in block_stats[h]); sb = sum(s for _, s, _, _ in block_stats[h])
    yyb = sum(s for _, _, s, _ in block_stats[h]); nb = sum(s for _, _, _, s in block_stats[h])
    bb, cb = ols(Sb, sb, yyb, nb)
    b0, c0 = body_ref[h]
    q = float(np.sum((bb - b0) ** 2 / (np.diag(cb) + np.diag(c0))))
    for k, f in enumerate(FEATS):
        pooled_rows.append({"h": h, "feat": f, "beta_block": bb[k], "se_block": np.sqrt(cb[k, k]), "beta_body_e120": b0[k], "se_body": np.sqrt(c0[k, k]),
                            "ratio": bb[k] / b0[k], "z": (bb[k] - b0[k]) / np.sqrt(cb[k, k] + c0[k, k]), "Q_pooled": q, "n_block": int(nb)})
P = pl.DataFrame(pooled_rows)
Hd.write_csv(OUT / "guard120_hetero_days.csv")
P.write_csv(OUT / "guard120_hetero_pooled.csv")
print("\n(d) heterogeneity: per-day Q (χ²(8) under homogeneity, i.i.d. SE) and the block/body β ratio")
with CFG:
    print(Hd.select("day", "h", "n_block", "Q", "ratio_m0", "ratio_m1", "ratio_u0", "ratio_b0"))
print("\n(d) pooled block fit (nine test days) vs pooled e120 body fit (11 days)")
with CFG:
    print(P)
print(f"\nwritten: {OUT}/guard120_{{betas,errors,hetero_days,hetero_pooled}}.csv  ({time.time() - t0:.0f} s)")
