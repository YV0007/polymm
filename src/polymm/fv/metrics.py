"""D12 and E15: the judge's metrics on one test day, from forecasts in log-odds.

    cent error        |logit⁻¹(x_t + ŷ_t(h)) − p_{t+h}| in cents, the quoting error (term ① and ② in price units)
    fraction captured slope of y on ŷ on jump rows: 1 = the forecast has the right size, 0 = none of the move
    tick crossing     E15: a forecast that crosses half a tick says "the mid moves"; precision, false alarms, recall
    batch-means SE    the HAC error bar of a per-row difference series: 120 s blocks, so overlapping 60 s targets
                      sit inside one block and the blocks are nearly independent
"""
from __future__ import annotations

import numpy as np

from . import config as C

H = len(C.HORIZONS_S)


def logistic(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def cent_errors(x: np.ndarray, y: np.ndarray, yhat: np.ndarray, j: int) -> np.ndarray:
    """Per-row |p̂ − p_{t+h}| in cents at horizon index j (nan where the target is missing)."""
    p_fut = logistic(x + y[j])
    p_hat = logistic(x + yhat[j])
    return 100.0 * np.abs(p_hat - p_fut)


def capture(y: np.ndarray, yhat: np.ndarray) -> tuple[float, float]:
    """Slope Σ y ŷ / Σ ŷ² and the correlation (nan if the forecast is identically zero)."""
    d = float(np.sum(yhat * yhat))
    if d <= 0 or len(y) < 10:
        return float("nan"), float("nan")
    slope = float(np.sum(y * yhat) / d)
    c = np.corrcoef(y, yhat)[0, 1] if np.std(yhat) > 0 and np.std(y) > 0 else float("nan")
    return slope, float(c)


def tick_crossing(x: np.ndarray, y: np.ndarray, yhat: np.ndarray, j: int, mask: np.ndarray) -> dict:
    """Predicted move = p̂ − p_t crosses half a tick; actual move = p_{t+h} − p_t crosses half a tick."""
    p0 = logistic(x[mask])
    dp_hat = logistic(x[mask] + yhat[j][mask]) - p0
    dp = logistic(x[mask] + y[j][mask]) - p0
    pred = np.abs(dp_hat) >= C.TICK / 2
    act = np.abs(dp) >= C.TICK / 2
    same = np.sign(dp_hat) == np.sign(dp)
    n_pred, n_act = int(pred.sum()), int(act.sum())
    hit = int((pred & act & same).sum())
    return {"n_rows": int(mask.sum()), "n_pred": n_pred, "n_actual": n_act,
            "precision": hit / n_pred if n_pred else float("nan"),
            "false_alarm": 1 - hit / n_pred if n_pred else float("nan"),
            "recall": hit / n_act if n_act else float("nan")}


def batch_se(diff: np.ndarray, valid: np.ndarray, block_rows: int, min_rows: int = 100) -> tuple[float, int]:
    """Standard error of the mean of `diff` over valid rows from block means (grid order, fixed block length)."""
    n = len(diff)
    nb = (n + block_rows - 1) // block_rows
    means = []
    for b in range(nb):
        sl = slice(b * block_rows, (b + 1) * block_rows)
        v = valid[sl]
        if v.sum() >= min_rows:
            means.append(float(np.mean(diff[sl][v])))
    if len(means) < 2:
        return float("nan"), len(means)
    m = np.asarray(means)
    return float(m.std(ddof=1) / np.sqrt(len(m))), len(m)
