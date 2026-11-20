"""L004 quick test: which error should the judge score when the mid moves in ticks?

On one day of BTC 15m data: the zero forecast against a gap forecast ŷ = β·g at h = 1 s, under the mean
ABSOLUTE cent error and the ROOT-MEAN-SQUARE cent error, plus a sweep of the forecast scale c·ŷ to see where
each error is minimised. Run:  .venv/bin/python learning/L004_scoring_rule_tick_floor.py
"""
from pathlib import Path

import numpy as np

from polymm.fv import config as C
from polymm.fv import data as D

DAY = "2026-11-12"
H = C.HORIZONS_S.index(1.0)

root = Path("data_vps")
d = D.build_day(root, DAY, D.load_tokens(root), D.load_strikes(Path("reports/fair/reference/markets_ref.parquet")))
m = d["fit_ok"] & d["yok"][H]
x, g, y = d["x"][m].astype(float), d["g"][m].astype(float), d["y"][H][m].astype(float)
p0 = 1 / (1 + np.exp(-x))
p1 = 1 / (1 + np.exp(-(x + y)))
beta = (g * y).sum() / (g * g).sum()  # in-sample slope: a lesson, not a fit protocol
print(f"{DAY}: {m.sum()} rows at h = 1 s, in-sample slope beta = {beta:.3f}")
print(f"fraction of rows where the mid did not move at all in 1 s: {np.mean(p1 == p0):.3f}")
print(f"mean of the 1 s target (cents): {100 * np.mean(p1 - p0):+.4f}   median: {100 * np.median(p1 - p0):+.4f}")


def errors(c: float) -> tuple[float, float]:
    ph = 1 / (1 + np.exp(-(x + c * beta * g)))
    e = 100 * (ph - p1)
    return float(np.mean(np.abs(e))), float(np.sqrt(np.mean(e * e)))


print("\nforecast scale c on ŷ = c·β·g (c = 0 is the zero forecast, c = 1 the fitted gap forecast):")
print(f"{'c':>5} {'MAE cents':>10} {'RMSE cents':>11}")
for c in (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0):
    mae, rmse = errors(c)
    print(f"{c:5.2f} {mae:10.4f} {rmse:11.4f}")

# the same thing on the jump rows only, where the forecast is large
j = d["jump"][m]
xj, gj, yj = x[j], g[j], y[j]
p0j, p1j = 1 / (1 + np.exp(-xj)), 1 / (1 + np.exp(-(xj + yj)))
print(f"\njump rows only ({j.sum()} rows, |1 s BTC move| ≥ 1 bp): fraction with no mid move {np.mean(p1j == p0j):.3f}")
for c in (0.0, 1.0, 2.0):
    ph = 1 / (1 + np.exp(-(xj + c * beta * gj)))
    e = 100 * (ph - p1j)
    print(f"c = {c:.0f}: MAE {np.mean(np.abs(e)):.4f}  RMSE {np.sqrt(np.mean(e * e)):.4f}")
