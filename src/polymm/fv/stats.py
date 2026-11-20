"""C7: per-day, per-horizon sufficient statistics of the stacked ridge, with the one-step Huber weights.

For features z_t (J of them), the regressor of row (t, h) is φ(h) ⊗ z_t, so everything the solver needs is

    S_h = Σ_t ω_{t,h} z_t z_tᵀ   (J×J)      s_h = Σ_t ω_{t,h} z_t y_{t,h}   (J,)      yy_h = Σ_t ω_{t,h} y_{t,h}²      n_h = Σ_t ω_{t,h}

one set per day and horizon; the kron with φ(h)φ(h)ᵀ and the horizon weights are applied at solve time, so
walk-forward, leave-one-day-out, the D13 weightings and the free per-horizon fit all come from one pass
(research/fv_fitting_machine.md §4). Two weight sets are stored: `plain` (ω = sampling weight) and `huber`
(ω = sampling weight × min(1, c / |r|) with r the scaled residual of a preliminary ridge on the same day).
"""
from __future__ import annotations

import numpy as np

from . import config as C
from .basis import Phi

H = len(C.HORIZONS_S)


def design(d: dict[str, np.ndarray], feats: list[str]) -> np.ndarray:
    """N × J float64 feature matrix from the day table."""
    return np.column_stack([d[f].astype(np.float64) for f in feats])


def _sums(Z: np.ndarray, y: np.ndarray, yok: np.ndarray, rows: np.ndarray, w: np.ndarray, extra: np.ndarray | None) -> dict:
    J = Z.shape[1]
    S, s, yy, n = np.zeros((H, J, J)), np.zeros((H, J)), np.zeros(H), np.zeros(H)
    for j in range(H):
        m = rows & yok[j]
        om = w[m] if extra is None else w[m] * extra[j][m]
        Zm, ym = Z[m], y[j][m].astype(np.float64)
        S[j] = (Zm * om[:, None]).T @ Zm
        s[j] = Zm.T @ (om * ym)
        yy[j] = np.sum(om * ym * ym)
        n[j] = om.sum()
    return {"S": S, "s": s, "yy": yy, "n": n}


def prelim_fit(st: dict, sigma_h: np.ndarray, lam: float = C.PRELIM_LAMBDA) -> np.ndarray:
    """A (J×K) from one day's plain statistics with 1/σ_h² horizon weights: the residual source for Huber."""
    from .fit import assemble, solve
    G, g, N = assemble([st], 1.0 / sigma_h ** 2, "plain")
    sd = np.sqrt(np.diag(st["plain"]["S"][0]) / max(st["plain"]["n"][0], 1.0))
    return solve(G, g, N, lam, sd)


def day_stats(d: dict[str, np.ndarray], feats: list[str]) -> dict:
    """Both weight sets for one day, plus the day's σ_h (zero-forecast RMSE on the fit rows) and row counts."""
    Z = design(d, feats)
    rows = d["fit_ok"] & np.all(np.isfinite(Z), axis=1)
    w = d["w"].astype(np.float64)
    y, yok = d["y"], d["yok"]
    plain = _sums(Z, y, yok, rows, w, None)
    sigma_h = np.sqrt(plain["yy"] / np.maximum(plain["n"], 1.0))
    st = {"plain": plain, "sigma_h": sigma_h, "feats": list(feats), "n_rows": int(rows.sum())}
    A = prelim_fit(st, sigma_h)
    pred = (Z @ A) @ Phi().T  # N × H
    om = np.ones((H, len(w)))
    for j in range(H):
        r = (y[j].astype(np.float64) - pred[:, j]) / sigma_h[j]
        with np.errstate(invalid="ignore", divide="ignore"):
            om[j] = np.where(np.isfinite(r), np.minimum(1.0, C.HUBER_C / np.abs(r)), 1.0)
    st["huber"] = _sums(Z, y, yok, rows, w, om)
    st["huber_mean_w"] = np.array([om[j][rows & yok[j]].mean() if (rows & yok[j]).any() else np.nan for j in range(H)])
    return st
