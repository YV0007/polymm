"""C7–C9: the closed-form stacked ridge from sufficient statistics, the λ rule, the free fit, the curves.

    G = Σ_d Σ_h v_h  (S_{d,h} ⊗ φ(h)φ(h)ᵀ)        g = Σ_d Σ_h v_h  (s_{d,h} ⊗ φ(h))        a = (G + λ N I)⁻¹ g

with a = vec(A), A ∈ R^{J×K} indexed (j, k) → j·K + k, v_h the horizon weights (1 or 1/σ_h²), N the total
weight in G. Features are standardised by their training sd before the penalty is applied, so λ means the
same thing for a feature in log-odds and one in basis points; the coefficients are returned in raw units.
"""
from __future__ import annotations

import numpy as np

from . import config as C
from .basis import Phi, curve, half_time, plateau

H = len(C.HORIZONS_S)
K = len(C.SPEEDS_S)
PHI = Phi()


def horizon_weights(stats: list[dict], weighting: str) -> np.ndarray:
    """v_h for a D13 weighting: 1 (W1) or 1/σ_h² with σ_h pooled over the training days (W2, W3)."""
    if weighting == "W1_none":
        return np.ones(H)
    yy = sum(st["plain"]["yy"] for st in stats)
    n = sum(st["plain"]["n"] for st in stats)
    return np.maximum(n, 1.0) / np.maximum(yy, 1e-18)


def weight_set(weighting: str) -> str:
    return "huber" if weighting == "W3_horizon_huber" else "plain"


def assemble(stats: list[dict], v_h: np.ndarray | float, kind: str) -> tuple[np.ndarray, np.ndarray, float]:
    v = np.broadcast_to(np.asarray(v_h, dtype=float), (H,))
    J = stats[0][kind]["S"].shape[1]
    G, g, N = np.zeros((J * K, J * K)), np.zeros(J * K), 0.0
    for st in stats:
        for h in range(H):
            pp = np.outer(PHI[h], PHI[h])
            G += v[h] * np.kron(st[kind]["S"][h], pp)
            g += v[h] * np.kron(st[kind]["s"][h], PHI[h])
            N += v[h] * st[kind]["n"][h]
    return G, g, N


def feature_sd(stats: list[dict], kind: str = "plain") -> np.ndarray:
    S = sum(st[kind]["S"][0] for st in stats)
    n = sum(st[kind]["n"][0] for st in stats)
    return np.sqrt(np.maximum(np.diag(S) / max(n, 1.0), 1e-18))


def solve(G: np.ndarray, g: np.ndarray, N: float, lam: float, sd: np.ndarray) -> np.ndarray:
    """A (J×K). Standardise, add λ N on the diagonal, solve, un-standardise."""
    J = len(sd)
    D = np.repeat(1.0 / sd, K)
    Gs = G * np.outer(D, D)
    gs = g * D
    a = np.linalg.solve(Gs + lam * N * np.eye(J * K), gs)
    return (a * D).reshape(J, K)


def val_loss(st: dict, A: np.ndarray, v_h: np.ndarray, kind: str) -> float:
    """Σ_h v_h Σ_t ω (y − ŷ)² on one day from its statistics: yy − 2 aᵀg + aᵀ G a."""
    G, g, _ = assemble([st], v_h, kind)
    a = A.reshape(-1)
    yy = float(np.sum(np.broadcast_to(v_h, (H,)) * st[kind]["yy"]))
    return yy - 2 * a @ g + a @ G @ a


def choose_lambda(stats: list[dict], v_h: np.ndarray, kind: str, grid: tuple[float, ...] = C.LAMBDA_GRID) -> tuple[float, dict[float, float]]:
    """Leave-one-day-out over the training days; the λ with the smallest summed validation loss.
    With one training day there is nothing to leave out: the smallest positive λ is used."""
    if len(stats) < 2:
        return min(l for l in grid if l > 0), {}
    sd = feature_sd(stats)
    losses = {}
    for lam in grid:
        tot = 0.0
        for i, st in enumerate(stats):
            rest = stats[:i] + stats[i + 1:]
            G, g, N = assemble(rest, v_h, kind)
            try:
                A = solve(G, g, N, lam, sd)
            except np.linalg.LinAlgError:
                tot = np.inf
                break
            tot += val_loss(st, A, v_h, kind)
        losses[lam] = tot
    best = min(losses, key=lambda l: (losses[l], l))
    return best, losses


def fit_dictionary(stats: list[dict], weighting: str = C.SCORED_WEIGHTING, lam: float | None = None) -> dict:
    """One fold's dictionary fit: A, the curve on the eight horizons, plateau and half-time per feature."""
    kind = weight_set(weighting)
    v_h = horizon_weights(stats, weighting)
    if lam is None:
        lam, losses = choose_lambda(stats, v_h, kind)
    else:
        losses = {}
    G, g, N = assemble(stats, v_h, kind)
    sd = feature_sd(stats)
    A = solve(G, g, N, lam, sd)
    B = A @ PHI.T
    return {"A": A, "B": B, "lam": lam, "lodo": losses, "v_h": v_h, "weighting": weighting, "sd": sd,
            "plateau": plateau(A), "half_time": np.array([half_time(A[j]) for j in range(A.shape[0])]), "feats": stats[0]["feats"]}


def fit_free(stats: list[dict], kind: str = "huber", lam: float = C.FREE_FIT_LAMBDA) -> np.ndarray:
    """C8: eight separate coefficients per feature from the same statistics: B_free (J×H)."""
    sd = feature_sd(stats)
    J = len(sd)
    B = np.zeros((J, H))
    for h in range(H):
        S = sum(st[kind]["S"][h] for st in stats)
        s = sum(st[kind]["s"][h] for st in stats)
        n = sum(st[kind]["n"][h] for st in stats)
        D = 1.0 / sd
        Ss = S * np.outer(D, D)
        B[:, h] = np.linalg.solve(Ss + lam * n * np.eye(J), s * D) * D
    return B


def predict(A: np.ndarray, Z: np.ndarray) -> np.ndarray:
    """H × N forecasts of x_{t+h} − x_t for the feature matrix Z (N × J)."""
    return ((Z @ A) @ PHI.T).T


def curve_on(A: np.ndarray, h: np.ndarray) -> np.ndarray:
    return curve(A, h)
    