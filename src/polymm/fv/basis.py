"""C6: the dictionary of speeds. φ_k(h) = 1 − exp(−h/θ_k) sampled at the eight horizons.

Why fixed speeds: the curve β(h) = Σ_k a_k φ_k(h) is then linear in the a_k, so the fit stays a closed-form
ridge; the shape family still has β(0) = 0 and a plateau Σ_k a_k built in (research/fv_fitting_machine.md §1).
"""
from __future__ import annotations

import numpy as np

from . import config as C


def phi(h: np.ndarray | float, speeds: tuple[float, ...] = C.SPEEDS_S) -> np.ndarray:
    """φ_k(h) for every speed: shape (len(h), K) or (K,) for a scalar h."""
    h = np.asarray(h, dtype=float)
    out = 1.0 - np.exp(-h[..., None] / np.asarray(speeds))
    return out


def Phi(horizons: tuple[float, ...] = C.HORIZONS_S, speeds: tuple[float, ...] = C.SPEEDS_S) -> np.ndarray:
    """The 8 × K table: row m is the curve values at horizon h_m."""
    return phi(np.asarray(horizons), speeds)


def curve(a: np.ndarray, h: np.ndarray, speeds: tuple[float, ...] = C.SPEEDS_S) -> np.ndarray:
    """β(h) = Σ_k a_k φ_k(h) on any horizon grid; a has shape (J, K) → result (J, len(h))."""
    return np.asarray(a) @ phi(h, speeds).T


def plateau(a: np.ndarray) -> np.ndarray:
    return np.asarray(a).sum(axis=-1)


def half_time(a: np.ndarray, speeds: tuple[float, ...] = C.SPEEDS_S, h_max: float = 60.0) -> float:
    """The horizon where the curve first reaches half its plateau (nan if it never does or the plateau ≤ 0)."""
    a = np.asarray(a, dtype=float).reshape(-1)
    b = a.sum()
    if not np.isfinite(b) or b <= 0:
        return float("nan")
    hs = np.exp(np.linspace(np.log(0.01), np.log(h_max), 2000))
    c = curve(a[None, :], hs, speeds)[0]
    i = np.argmax(c >= 0.5 * b)
    return float(hs[i]) if c[i] >= 0.5 * b else float("nan")
