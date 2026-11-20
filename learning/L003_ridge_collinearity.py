"""L003 quick test: ridge and collinearity on our own fills.

Three BTC pre-returns (750 ms, 1000 ms, 1500 ms before the fill) are near-copies of
each other (corr 0.85-0.88) and each predicts the 5 s markout a little (corr 0.13).
We fit tM5 on the three of them, OLS and ridge, walk-forward by day, and watch what
happens to the weights, their sum, and the out-of-sample error.

Sections
  1. the features are near-copies: correlation matrix, variance along directions
  2. walk-forward OLS vs ridge on full days (n ~ 60k per day): weights per fold
  3. the same on small samples (300 fills per training day): OLS explodes, ridge does not
  4. the price list: what the fit term and the penalty charge for a step along
     the signal direction and along the noise direction
Runs in a few seconds on the laptop.
"""
from __future__ import annotations

import numpy as np
import polars as pl

FILLS = "reports/takers/fills.parquet"
FEATS = ["r_pre_750", "r_pre_1000", "r_pre_1500"]
TARGET = "tM5"
MIN_TRAIN = 3
LAM_GRID = [0.0, 0.001, 0.01, 0.1, 1.0, 10.0]   # Why: in units of n (rows); lam=0 is OLS


def load() -> pl.DataFrame:
    f = pl.read_parquet(FILLS, columns=["date"] + FEATS + [TARGET]).drop_nulls()
    return f.sort("date")


def day_stats(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """Sufficient statistics of one day: G = X'X, g = X'y, n.

    Why: the fitting machine stores these per day; any union of days is a sum,
    and leave-one-day-out is a subtraction. We never refit on raw rows.
    """
    return X.T @ X, X.T @ y, len(y)


def ridge_from_stats(G: np.ndarray, g: np.ndarray, n: int, lam: float) -> np.ndarray:
    # Why: closed form (G + lam*n*I)^{-1} g. lam is per row, so the penalty scales with n
    # and the same lam means the same shrinkage on a 300-row and a 60k-row day.
    return np.linalg.solve(G + lam * n * np.eye(G.shape[0]), g)


def pick_lam(stats: list[tuple[np.ndarray, np.ndarray, int]], days_xy: list[tuple[np.ndarray, np.ndarray]]) -> float:
    """Leave-one-day-out inside the training set: best lam on held-out days."""
    best, best_err = None, np.inf
    for lam in LAM_GRID:
        err = 0.0
        for k, (Xk, yk) in enumerate(days_xy):
            G = sum(s[0] for i, s in enumerate(stats) if i != k)
            g = sum(s[1] for i, s in enumerate(stats) if i != k)
            n = sum(s[2] for i, s in enumerate(stats) if i != k)
            b = ridge_from_stats(G, g, n, lam)
            err += float(((yk - Xk @ b) ** 2).sum())
        if err < best_err:
            best, best_err = lam, err
    return best


def walk_forward(f: pl.DataFrame, per_day: int | None, seed: int = 0) -> list[dict]:
    """Expanding-window walk-forward by day. per_day=None uses all fills, else a sample."""
    rng = np.random.default_rng(seed)
    days = f["date"].unique().sort().to_list()
    out = []
    for k in range(MIN_TRAIN, len(days)):
        tr_days, te_day = days[:k], days[k]
        # Why: centre and scale with TRAINING statistics only; the test day never
        # sees its own mean (L002: that would be a small leak).
        tr = f.filter(pl.col("date").is_in(tr_days))
        te = f.filter(pl.col("date") == te_day)
        if per_day is not None:
            tr = tr.group_by("date", maintain_order=True).map_groups(
                lambda g: g.sample(min(per_day, len(g)), seed=int(rng.integers(1 << 30))))
        mu = tr.select(FEATS + [TARGET]).mean().to_numpy()[0]
        sd = tr.select(FEATS).std().to_numpy()[0]
        def xy(d: pl.DataFrame):
            X = (d.select(FEATS).to_numpy() - mu[:-1]) / sd
            y = d[TARGET].to_numpy() - mu[-1]
            return X, y
        days_xy = [xy(tr.filter(pl.col("date") == d)) for d in tr_days]
        stats = [day_stats(X, y) for X, y in days_xy]
        G, g, n = (sum(s[0] for s in stats), sum(s[1] for s in stats), sum(s[2] for s in stats))
        lam = pick_lam(stats, days_xy)
        b_ols = ridge_from_stats(G, g, n, 0.0)
        b_rdg = ridge_from_stats(G, g, n, lam)
        Xte, yte = xy(te)
        rmse0 = float(np.sqrt((yte ** 2).mean()))
        row = dict(test_day=te_day, n_train=n, lam=lam, b_ols=b_ols, b_rdg=b_rdg,
                   err_ols=float(np.sqrt(((yte - Xte @ b_ols) ** 2).mean())) / rmse0,
                   err_rdg=float(np.sqrt(((yte - Xte @ b_rdg) ** 2).mean())) / rmse0)
        out.append(row)
    return out


def print_folds(rows: list[dict], title: str) -> None:
    print(f"\n{title}")
    print("test day    n_train   lam    OLS b750  b1000  b1500   sum | ridge b750  b1000  b1500   sum | err/zero OLS  ridge")
    for r in rows:
        bo, br = r["b_ols"], r["b_rdg"]
        print(f"{r['test_day']}  {r['n_train']:>7,}  {r['lam']:<5} "
              f"  {bo[0]:>+6.2f} {bo[1]:>+6.2f} {bo[2]:>+6.2f} {bo.sum():>+5.2f} |"
              f"  {br[0]:>+6.2f} {br[1]:>+6.2f} {br[2]:>+6.2f} {br.sum():>+5.2f} |"
              f"  {r['err_ols']:.4f}  {r['err_rdg']:.4f}")
    bo = np.array([r["b_ols"] for r in rows]); br = np.array([r["b_rdg"] for r in rows])
    print(f"sd across folds   OLS: {bo.std(0).round(2)}  sum {bo.sum(1).std():.2f}"
          f"   ridge: {br.std(0).round(2)}  sum {br.sum(1).std():.2f}")
    print(f"mean err/zero     OLS: {np.mean([r['err_ols'] for r in rows]):.4f}"
          f"   ridge: {np.mean([r['err_rdg'] for r in rows]):.4f}")


def main() -> None:
    f = load()
    X = f.select(FEATS).to_numpy(); y = f[TARGET].to_numpy()
    Xs = (X - X.mean(0)) / X.std(0)

    print("1. The three features are near-copies")
    C = np.corrcoef(Xs.T)
    print("   corr matrix:", np.round(C, 3).tolist())
    print("   corr with tM5:", [round(float(np.corrcoef(Xs[:, j], y)[0, 1]), 3) for j in range(3)])
    # Why: a direction is a unit vector in weight space; the data's variance along it
    # is v' Cov v. Signal = all three together; noise = one against another.
    cov = np.cov(Xs.T)
    for name, v in [("signal (1,1,1)", np.ones(3)), ("noise (1,0,-1)", np.array([1, 0, -1.])), ("noise (1,-2,1)", np.array([1, -2, 1.]))]:
        v = v / np.linalg.norm(v)
        print(f"   variance along {name:<16}: {v @ cov @ v:.4f}")
    w = np.linalg.eigvalsh(cov)
    print(f"   eigenvalues of the feature covariance: {np.round(w, 4).tolist()}  (ratio largest/smallest = {w[-1]/w[0]:.0f})")

    rows = walk_forward(f, per_day=None)
    print_folds(rows, "2. Walk-forward by day, all fills (~60k per day). Weights on standardised features, target in cents.")

    rows_s = walk_forward(f, per_day=300, seed=1)
    print_folds(rows_s, "3. Same, but 300 fills per training day (what a thin feature looks like).")

    print("\n4. The price list on one training day (2026-11-06, 300 fills, standardised features)")
    d0 = f.filter(pl.col("date") == "2026-11-06").sample(300, seed=1)
    X0 = d0.select(FEATS).to_numpy(); X0 = (X0 - X0.mean(0)) / X0.std(0); y0 = d0[TARGET].to_numpy() - d0[TARGET].mean()
    G, g, n = day_stats(X0, y0)
    b0 = ridge_from_stats(G, g, n, 0.1)
    lam_abs = 0.1 * n
    fit = lambda b: float(((y0 - X0 @ b) ** 2).sum())
    pen = lambda b: float(lam_abs * (b ** 2).sum())
    print(f"   start at the ridge solution b = {b0.round(2)}: fit = {fit(b0):.0f}, penalty = {pen(b0):.1f}")
    # Why: the cost of a step v from b0 has a linear part (depends on where b0 is) and a
    # curvature part v'Gv for the fit, lam*n*|v|^2 for the penalty. The curvature is the
    # honest "price per unit step squared": the fit's depends on the direction, the penalty's does not.
    print("   step of length 1 along ...       fit charges  penalty charges | curvature: fit v'Gv  penalty lam*n | data variance along v")
    for name, v in [("signal (1,1,1)/sqrt3", np.ones(3) / np.sqrt(3)), ("noise (1,0,-1)/sqrt2", np.array([1, 0, -1.]) / np.sqrt(2)), ("noise (1,-2,1)/sqrt6", np.array([1, -2, 1.]) / np.sqrt(6))]:
        b1 = b0 + v
        print(f"   {name:<30} {fit(b1) - fit(b0):>+10.1f}   {pen(b1) - pen(b0):>+10.1f}   |   {v @ G @ v:>10.1f}   {lam_abs:>10.1f}   | {v @ np.cov(X0.T) @ v:>8.4f}")


if __name__ == "__main__":
    main()
