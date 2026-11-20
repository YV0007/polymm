"""Lesson L001 quick test: is a wallet's edge significant, and why the standard error must be clustered by market.

Run:  .venv/bin/python learning/L001_significance.py
Data: reports/takers/fills.parquet (the taker study, D-055). Prints the numbers used in learning/L001_significance.md.
"""
from __future__ import annotations

import numpy as np
import polars as pl

f = pl.read_parquet("reports/takers/fills.parquet", columns=["wallet", "condition_id", "date", "tM60"]).drop_nulls("tM60")
w = pl.read_parquet("reports/takers/wallets.parquet", columns=["wallet", "cls", "a60_usd"])
# The top follower by USD taken: the wallet whose edge we want to test
top = w.filter(pl.col("cls") == "follower").sort("a60_usd", descending=True)["wallet"][0]
d = f.filter(pl.col("wallet") == top)
y = d["tM60"].to_numpy()                      # one number per fill: cents the taker is up 60 s later
n, ybar, s = len(y), y.mean(), y.std(ddof=1)

# 1. Naive standard error: pretends every fill is an independent draw
se_naive = s / np.sqrt(n)


# 2. Cluster-robust standard error: residuals are summed inside each cluster first, then squared.
#    Var(ybar) = (1/n^2) * sum_g ( sum_{i in g} (y_i - ybar) )^2
def se_cluster(y: np.ndarray, g: np.ndarray) -> tuple[float, int]:
    e = y - y.mean()
    _, inv = np.unique(g, return_inverse=True)      # cluster label -> 0..G-1
    sums = np.bincount(inv, weights=e)              # residual sum per cluster, vectorised
    G = sums.size
    return float(np.sqrt((sums ** 2).sum()) / len(y) * np.sqrt(G / (G - 1))), G   # G/(G-1): small-sample correction


se_mkt, G_mkt = se_cluster(y, d["condition_id"].to_numpy())
se_day, G_day = se_cluster(y, d["date"].to_numpy())

# 3. Bootstrap by market (the method in src/polymm/takers/wallets.py::_boot): resample whole markets
rng = np.random.default_rng(7)
per = d.group_by("condition_id").agg(pl.col("tM60").sum().alias("s"), pl.len().alias("n"))
num, den = per["s"].to_numpy(), per["n"].to_numpy().astype(float)
W = rng.poisson(1.0, size=(2000, num.size))           # each row = one bootstrap world, each column = how often a market is drawn
boot = (W @ num) / (W @ den)
lo, hi = np.percentile(boot, [2.5, 97.5])

# Design effect and the implied within-market correlation: deff = 1 + (m - 1) rho
m = n / G_mkt
deff = (se_mkt / se_naive) ** 2
rho = (deff - 1) / (m - 1)

print(f"wallet {top[:6]}…{top[-4:]}: n = {n} fills in {G_mkt} markets over {G_day} days, mean fills per market m = {m:.1f}")
print(f"mean taker markout at 60 s = {ybar:.3f} ¢, sd per fill = {s:.2f} ¢")
print(f"SE naive          = {se_naive:.4f}  -> t = {ybar / se_naive:6.1f}")
print(f"SE cluster market = {se_mkt:.4f}  -> t = {ybar / se_mkt:6.1f}   (bootstrap by market 95 %: [{lo:.3f}, {hi:.3f}])")
print(f"SE cluster day    = {se_day:.4f}  -> t = {ybar / se_day:6.1f}   (only {G_day} clusters: the t-distribution with {G_day - 1} df applies)")
print(f"design effect deff = {deff:.2f}, so n_eff = n / deff = {n / deff:.0f}; implied within-market correlation rho = {rho:.3f}")

# 4. The same question for the whole market: all fills, mean taker markout at 60 s (D-055: about -0.04 ¢)
a = f["tM60"].to_numpy()
se_all_naive = a.std(ddof=1) / np.sqrt(a.size)
se_all_mkt, G_all = se_cluster(a, f["condition_id"].to_numpy())
print(f"\nwhole market: n = {a.size}, mean = {a.mean():.4f} ¢, SE naive {se_all_naive:.4f} (t = {a.mean() / se_all_naive:.1f}), "
      f"SE by market {se_all_mkt:.4f} (t = {a.mean() / se_all_mkt:.1f}), deff = {(se_all_mkt / se_all_naive) ** 2:.1f}")
