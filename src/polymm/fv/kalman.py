"""D11 benchmark (c): the Kalman lagged-adjustment model of the unabsorbed gap (Menkveld–Koopman–Lucas form).

State: the gap g_t = m_t − x_t between the latent BTC-implied log-odds m and the book mid x.

    g_t  = (1 − κ) g_{t−1} + π u_t + η_t        u_t = s_t Δln B_t (the BTC input, known),  η ~ N(0, q)
    Δx_t = κ g_{t−1} + v_t                       the book closes a fraction κ of the gap per 100 ms,  v ~ N(0, r)

Steady-state scalar Kalman filter with gain K on the book's own move. Forecast from the filtered gap:
    E[x_{t+h} − x_t | F_t] = (1 − (1 − κ)^{h/δ}) ĝ_t
Three parameters (κ, K, π), chosen on the training days by the one-step innovation sum of squares
(Gaussian likelihood up to scale), which is additive over days, so walk-forward selection is free.
Why this is the structural benchmark: it is the gap feature with an exponentially fading memory and a fitted
pass-through instead of a hard 2 s window and π = 1; if it beats the fitted linear core, the window or the
pass-through inside the feature is wrong, and we learn the right one from (κ, π).
"""
from __future__ import annotations

import itertools

import numpy as np
from numba import njit

from . import config as C


@njit(cache=True)
def _filter(x, u, ok, win, kappa, gain, pi):
    n = len(x)
    ghat = np.full(n, np.nan)
    g = 0.0
    sse = 0.0
    cnt = 0
    prev_ok = False
    for i in range(n):
        if not ok[i] or (i > 0 and win[i] != win[i - 1]):
            g = 0.0
            prev_ok = ok[i] and not (i > 0 and win[i] != win[i - 1])
            if prev_ok:
                ghat[i] = 0.0
            continue
        if prev_ok:
            dx = x[i] - x[i - 1]
            innov = dx - kappa * g
            sse += innov * innov
            cnt += 1
            g = g + gain * innov  # what the book's move says about the gap that was there
        g = (1.0 - kappa) * g + pi * u[i]  # absorb κ of it, add BTC's new move
        ghat[i] = g
        prev_ok = True
    return ghat, sse, cnt


def inputs(d: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    x = d["x"].astype(np.float64)
    lnB = d["lnB"].astype(np.float64)
    s = d["s"].astype(np.float64)
    u = np.zeros(len(x))
    u[1:] = s[1:] * (lnB[1:] - lnB[:-1])
    ok = d["book_ok"] & d["spot_ok"] & np.isfinite(u) & np.isfinite(x)
    u = np.where(np.isfinite(u), u, 0.0)
    return x, u, ok, d["win"]


GRID = list(itertools.product(C.KALMAN_KAPPA, C.KALMAN_GAIN, C.KALMAN_PASS))


def day_sse(d: dict[str, np.ndarray]) -> dict[tuple, tuple[float, int]]:
    """One-step innovation SSE and count for every grid point on one day (additive over days)."""
    x, u, ok, win = inputs(d)
    out = {}
    for kappa, gain, pi in GRID:
        _, sse, cnt = _filter(x, u, ok, win, kappa, gain, pi)
        out[(kappa, gain, pi)] = (sse, cnt)
    return out


def choose(sse_days: list[dict]) -> tuple[tuple, float]:
    tot = {k: sum(s[k][0] for s in sse_days) / max(sum(s[k][1] for s in sse_days), 1) for k in GRID}
    best = min(tot, key=tot.get)
    return best, tot[best]


def forecast(d: dict[str, np.ndarray], params: tuple) -> np.ndarray:
    """H × N forecasts from the filtered gap under (κ, K, π)."""
    kappa, gain, pi = params
    x, u, ok, win = inputs(d)
    ghat, _, _ = _filter(x, u, ok, win, kappa, gain, pi)
    steps = np.asarray(C.HORIZON_STEPS, dtype=float)
    return (1.0 - (1.0 - kappa) ** steps)[:, None] * ghat[None, :]


def theo_forecast(d: dict[str, np.ndarray]) -> np.ndarray:
    """D11 benchmark (b): the gap closes with the S1 half-time and pass-through THEO_PASS; nothing fitted."""
    hs = np.asarray(C.HORIZONS_S)
    return (C.THEO_PASS * (1.0 - 2.0 ** (-hs / C.THEO_T50_S)))[:, None] * d["g"].astype(np.float64)[None, :]
