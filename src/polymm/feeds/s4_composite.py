"""S4 step 1 of the nowcast plan: one BTC price from many venues (the static composite).

    polymm-feeds s4 --days 2026-11-13,2026-11-14,2026-11-15,2026-11-16 [--out research/s4]

Goal: predict the Chainlink BTC/USD print (what the strike and the settlement use) from the venues we
record, better than the Binance perp alone. Every venue is modelled as a delayed, biased, noisy copy of
one true price,

    y_i(t) = s(t − ℓ_i) + μ_i + ε_i(t),      Var ε_i = r_i²,

so the composite is   ŝ(t) = Σ_i w_i · (y_i(t − ℓ_i) − μ_i),   Σ w_i = 1,  w_i ≥ 0.

  lag ℓ_i   per venue, the shift (0 … 1.5 s) that best matches Chainlink on the training days
  bias μ_i  S3's conversion (D-050): + live β (USDT venues, 60 s median) − trailing 15-min median vs Chainlink
  noise r_i two estimates on the training days: the signature plot's intercept (E[(Δy)²] = σ²Δ + 2r²) and
            the pairwise "three-cornered hat" (Var(z_i − z_j) = r_i² + r_j²)
  weights   1/r² from each noise estimate, equal weights, and a constrained least-squares fit against
            Chainlink (Σw = 1, w ≥ 0, solved exactly over all subsets of venues)

Walk-forward by day: everything for day k is fitted on days before k; the last day is the lockbox. Every
candidate is scored on the same seconds (all five venues live) against Chainlink: RMSE in bp, skill vs the
Binance perp, block-bootstrap bands, and the settlement rebuild (mean over [T−62, T−3] vs finalPrice).
"""
from __future__ import annotations

import itertools
import json
import logging
from pathlib import Path

import numpy as np
import polars as pl

from .grid import NS, STEP_NS
from .s0_report import _md, _venue_series, read_day, read_table
from .s2_settlement import WIN_S, at_seconds, load_oracles, resolved_windows, window_means
from .s3_currency import trailing_median, usdt_series

log = logging.getLogger(__name__)

VENUES = ["bn_perp", "okx", "bybit", "bn_spot", "cb"]  # S1's venue set; Hyperliquid left out (lags ~0.5 s, information share ≈ 0)
USD_VENUES = {"cb"}  # quoted in USD: no currency correction
LAGS = list(range(0, 16))  # 100 ms bins: 0 … 1.5 s behind the Chainlink second
WS = [1, 2, 3, 5, 8, 12, 16, 20, 25, 30]  # trailing-mean windows in bins (rung "smoothed" only); up to 3 s: the first run chose the old edge, 1.2 s
MAX_FILL = 20  # a venue quote counts as current for 2 s; older = missing, so a silent feed is a gap, not a flat price
SIG_DELTAS = [1, 2, 3, 5, 7, 10, 15, 20, 30, 50]  # signature plot steps, bins
SIG_FIT_MIN = 10  # fit the line on Δ ≥ 1 s: the venue-pressure noise has decorrelated by then
BLOCK_S = 900  # bootstrap block = one 15-minute window
CENTS_PER_BP = {"5 min to go": 2.7, "30 s to go": 10.0}  # at-the-money sensitivity (nowcast plan §2)
LABEL = {"bn_perp": "Binance perp", "okx": "OKX perp", "bybit": "Bybit perp", "bn_spot": "Binance spot", "cb": "Coinbase"}


# ---- data ---------------------------------------------------------------------------------------


def venue_series(root: Path, days: list[str], price: str) -> tuple[int, dict[str, np.ndarray]]:
    """Every venue's log price × 1e4 (bp) on one venue-time 100 ms axis over all days. price = 'micro' | 'mid'.
    Why venue time (D-046): a venue's lag is a property of the venue, not of our network path."""
    ws = read_table(root, "feeds_clean_windows", days)
    parts = []
    for d in days:
        cols = [c for s in VENUES for c in (f"{s}_ts_venue", f"{s}_bid", f"{s}_ask", f"{s}_micro")]
        g = read_day(root, d, cols)
        if g.height < 10_000:
            continue
        g = g.with_columns([((pl.col(f"{s}_bid") + pl.col(f"{s}_ask")) / 2).alias(f"{s}_mid") for s in VENUES])
        t = g["t"].to_numpy()
        bins = np.arange(t[0], t[-1] + STEP_NS, STEP_NS)
        parts.append((bins, {s: 1e4 * _venue_series(g, ws, s, bins, max_fill=MAX_FILL, price=f"{s}_{price}") for s in VENUES}))
    t0 = int(min(b[0] for b, _ in parts))
    n = (int(max(b[-1] for b, _ in parts)) - t0) // STEP_NS + 1
    out = {s: np.full(n, np.nan) for s in VENUES}
    for b, S in parts:
        i = ((b - t0) // STEP_NS).astype(np.int64)
        for s in VENUES:
            out[s][i] = S[s]
    return t0, out


def trailing_mean(x: np.ndarray, w: int) -> np.ndarray:
    """Mean of the last w bins (this one included), NaN unless all w exist. Uses only the past."""
    if w == 1:
        return x
    z = np.nan_to_num(x)
    cs, cn = np.r_[0, np.cumsum(z)], np.r_[0, np.cumsum(np.isfinite(x))]
    out = np.full(len(x), np.nan)
    i = np.arange(w - 1, len(x))
    ok = (cn[i + 1] - cn[i + 1 - w]) == w
    out[i[ok]] = (cs[i + 1][ok] - cs[i + 1 - w][ok]) / w
    return out


def convert(x: np.ndarray, beta_s: np.ndarray, cl: np.ndarray, usd: bool) -> np.ndarray:
    """S3's conversion (D-050) of one venue's per-second log price to Chainlink's USD level:
    x + β̃ (USDT venues only) − trailing 15-min median of (x + β̃ − Chainlink). Past data only."""
    xb = x if usd else x + beta_s
    return xb - trailing_median(xb - cl)


# ---- noise ----------------------------------------------------------------------------------------


def signature(x: dict[str, np.ndarray], keep: np.ndarray, deltas=SIG_DELTAS, fit_min=SIG_FIT_MIN) -> pl.DataFrame:
    """Signature plot per venue on the 100 ms series: mean squared change over Δ bins, on bins where every
    venue is live at both ends (so all venues are measured on the same moments). Line fitted on Δ ≥ fit_min:
    E[(Δy)²] = σ²·Δ + 2r²  → intercept / 2 = r² (noise), slope = σ² (true-price variance per bin)."""
    rows = []
    allv = np.vstack([x[s] for s in VENUES])
    for d in deltas:
        both = keep[d:] & keep[:-d] & np.isfinite(allv[:, d:]).all(0) & np.isfinite(allv[:, :-d]).all(0)
        for s in VENUES:
            dy = x[s][d:][both] - x[s][:-d][both]
            rows.append({"venue": s, "delta_bins": d, "n": int(both.sum()), "msq_bp2": float(np.mean(dy ** 2))})
    return pl.DataFrame(rows)


def signature_fit(sig: pl.DataFrame, fit_min=SIG_FIT_MIN) -> pl.DataFrame:
    out = []
    for s in VENUES:
        g = sig.filter((pl.col("venue") == s) & (pl.col("delta_bins") >= fit_min))
        b, a = np.polyfit(g["delta_bins"].to_numpy(), g["msq_bp2"].to_numpy(), 1)
        out.append({"venue": s, "intercept_bp2": a, "slope_bp2_per_bin": b, "r2_sig_bp2": a / 2})
    return pl.DataFrame(out)


def three_cornered_hat(Z: np.ndarray) -> np.ndarray:
    """Noise variance per venue from the pairwise differences of aligned, converted series (rows = seconds,
    columns = venues): Var(z_i − z_j) = r_i² + r_j² when the noises are independent; least squares over
    all pairs. Why it helps: the true price cancels in every difference, so no σ has to be modelled."""
    k = Z.shape[1]
    A, v = [], []
    for i, j in itertools.combinations(range(k), 2):
        a = np.zeros(k)
        a[[i, j]] = 1
        A.append(a)
        v.append(np.var(Z[:, i] - Z[:, j]))
    r2, *_ = np.linalg.lstsq(np.array(A), np.array(v), rcond=None)
    return r2


def inverse_variance(r2: np.ndarray, floor: float = 1e-4) -> np.ndarray:
    """w_i = (1/r_i²) / Σ_j (1/r_j²). Why the floor: a noise estimate at or below zero (a stale, batched
    venue can show one) must not get infinite weight."""
    p = 1 / np.maximum(r2, floor)
    return p / p.sum()


# ---- the regression: constrained least squares against Chainlink ------------------------------------


def simplex_ls(G: np.ndarray, h: np.ndarray, yy: float) -> tuple[np.ndarray, float]:
    """min_w  yy − 2 w'h + w'Gw   subject to  Σw = 1, w ≥ 0   (i.e. Σ_t (y_t − Σ_i w_i x_it)² from the
    moments G = X'X, h = X'y, yy = y'y). Exact: for every subset S of venues, solve the equality-constrained
    problem on S in closed form (Lagrange: w = G⁻¹(h − ν·1), ν chosen so Σw = 1); keep the best one with
    all weights ≥ 0. With 5 venues that is 31 tiny solves — no iterative solver, no tolerance to tune."""
    k = len(h)
    best, best_loss = None, np.inf
    for m in range(1, k + 1):
        for S in itertools.combinations(range(k), m):
            S = list(S)
            Gs, hs, one = G[np.ix_(S, S)], h[S], np.ones(m)
            try:
                a, b = np.linalg.solve(Gs, hs), np.linalg.solve(Gs, one)
            except np.linalg.LinAlgError:
                continue
            nu = (one @ a - 1) / (one @ b)
            ws = a - nu * b  # = G⁻¹(h − ν·1), sums to 1 by construction
            if (ws < -1e-12).any():
                continue
            w = np.zeros(k)
            w[S] = np.clip(ws, 0, None)
            loss = yy - 2 * w @ h + w @ G @ w
            if loss < best_loss:
                best, best_loss = w, loss
    return best, best_loss


def ls_moments(Z: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    """Moments of the regression in deviations from the venues' row mean. Why deviations: in levels every
    venue is ~110 000 bp and they are 0.9999 correlated (the fit would be numerically blind); because the
    weights sum to 1, y − m = Σ w_i (z_i − m) holds for any common m, so the level cancels exactly."""
    m = Z.mean(1, keepdims=True)
    X, yd = Z - m, y - m[:, 0]
    return X.T @ X, X.T @ yd, float(yd @ yd)


# ---- fitting and scoring ----------------------------------------------------------------------------


class Converted:
    """Each venue converted to Chainlink's level, per second, for any (lag, smoothing window).
    The W = 1 series are kept (they are used by every rung); smoothed ones are rebuilt on demand.
    Why rebuild instead of storing all 5 × 16 × 6 = 480 series: that is ~1 GB, and only ~10 are used."""

    def __init__(self, secs, t0, V, Vmid, beta_s, cl):
        self.secs, self.t0, self.V, self.beta_s, self.cl = secs, t0, V, beta_s, cl
        self.c = {(s, L, 1): self._make(s, L, 1) for s in VENUES for L in LAGS}
        self.c[("bn_perp_mid", 0, 1)] = convert(at_seconds(t0, Vmid["bn_perp"], secs, 0), beta_s, cl, False)

    def _make(self, s, lag, w):
        x = at_seconds(self.t0, trailing_mean(self.V[s], w), self.secs, -lag)
        return convert(x, self.beta_s, self.cl, s in USD_VENUES)

    def __getitem__(self, key):
        return self.c[key] if key in self.c else self._make(*key)


def train_mse_grid(C: Converted, cl: np.ndarray, trains: list[np.ndarray]) -> dict:
    """MSE vs Chainlink on each fold's training seconds, for every (venue, lag, window). Each series is
    built once and scored for all folds, then dropped."""
    out = {}
    for s in VENUES:
        for w in WS:
            for L in LAGS:
                x = C[(s, L, w)]
                fin = np.isfinite(x) & np.isfinite(cl)
                out[(s, L, w)] = [float(np.mean((x[m] - cl[m]) ** 2)) if (m := tr & fin).sum() > 1000 else np.inf for tr in trains]
    return out


def fit_fold(C, cl, train, k, grid, V, keep100, t0, secs):
    """All parameters for one test day, from that fold's training seconds only (k = fold index in grid)."""
    lag1 = {s: min(LAGS, key=lambda L: grid[(s, L, 1)][k]) for s in VENUES}
    lagw = {s: min(((L, w) for L in LAGS for w in WS), key=lambda p: grid[(s, *p)][k]) for s in VENUES}
    Z = np.column_stack([C[(s, lag1[s], 1)] for s in VENUES])
    ok = train & np.isfinite(Z).all(1) & np.isfinite(cl)
    # signature plot on the training days' 100 ms bins (the folds' training days are always the first days)
    tr_bins = np.zeros(len(keep100), bool)
    tr_bins[: (int(secs[train][-1]) * NS - t0) // STEP_NS] = True
    sig = signature(V, tr_bins & keep100)
    sf = signature_fit(sig)
    r2_sig = sf["r2_sig_bp2"].to_numpy()
    r2_hat = three_cornered_hat(Z[ok])
    w_ls, _ = simplex_ls(*ls_moments(Z[ok], cl[ok]))
    Zs = np.column_stack([C[(s, *lagw[s])] for s in VENUES])
    oks = train & np.isfinite(Zs).all(1) & np.isfinite(cl)
    w_lss, _ = simplex_ls(*ls_moments(Zs[oks], cl[oks]))
    return {"lag1": lag1, "lagw": lagw, "sig": sig, "sig_fit": sf, "r2_sig": r2_sig, "r2_hat": r2_hat,
            "w_sig": inverse_variance(r2_sig), "w_hat": inverse_variance(r2_hat), "w_eq": np.full(len(VENUES), 1 / len(VENUES)),
            "w_ls": w_ls, "w_ls_smooth": w_lss, "n_train": int(ok.sum())}


def rungs(C, P):
    """The candidates for one fold, as per-second series."""
    Z = np.column_stack([C[(s, P["lag1"][s], 1)] for s in VENUES])
    Zs = np.column_stack([C[(s, *P["lagw"][s])] for s in VENUES])
    comb = lambda M, w: np.where(np.isfinite(M).all(1), np.nan_to_num(M) @ w, np.nan)
    return {
        "R0 perp mid, no lag": C[("bn_perp_mid", 0, 1)],
        "R1 perp micro, lag": C[("bn_perp", P["lag1"]["bn_perp"], 1)],
        "R1s perp micro, lag + smoothing": C[("bn_perp", *P["lagw"]["bn_perp"])],
        "R2 equal weights": comb(Z, P["w_eq"]),
        "R2 1/r² signature plot": comb(Z, P["w_sig"]),
        "R2 1/r² pairwise": comb(Z, P["w_hat"]),
        "R2 least squares vs Chainlink": comb(Z, P["w_ls"]),
        "R2s least squares, smoothed": comb(Zs, P["w_ls_smooth"]),
    }


def block_skill(e: np.ndarray, e_ref: np.ndarray, blocks: np.ndarray, n_boot: int = 1000, seed: int = 7) -> tuple[float, float, float]:
    """Skill 1 − SSE/SSE_ref with a 95 % band from resampling whole 15-minute blocks (errors inside a
    window are autocorrelated, so seconds are not independent draws)."""
    u, inv = np.unique(blocks, return_inverse=True)
    a, b = np.bincount(inv, e ** 2), np.bincount(inv, e_ref ** 2)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(u), (n_boot, len(u)))
    sk = 1 - a[draws].sum(1) / b[draws].sum(1)
    return float(1 - a.sum() / b.sum()), float(np.percentile(sk, 2.5)), float(np.percentile(sk, 97.5))


def score_fold(R, cl, test, secs, W, day, fold):
    ok = test & np.isfinite(cl) & np.all([np.isfinite(x) for x in R.values()], axis=0)
    blocks = secs[ok] // BLOCK_S
    e = {k: x[ok] - cl[ok] for k, x in R.items()}
    ref0, ref1 = e["R0 perp mid, no lag"], e["R1 perp micro, lag"]
    rows = []
    tw_rows = []
    wins = W.filter((pl.col("end") > secs[test][0]) & (pl.col("end") <= secs[test][-1]) & pl.col("final").is_not_null())
    for k, x in R.items():
        sk0, lo0, hi0 = block_skill(e[k], ref0, blocks)
        sk1, lo1, hi1 = block_skill(e[k], ref1, blocks)
        rmse = float(np.sqrt(np.mean(e[k] ** 2)))
        rows.append({"day": day, "fold": fold, "rung": k, "seconds": int(ok.sum()), "rmse_bp": rmse, "mae_bp": float(np.mean(np.abs(e[k]))),
                     "p99_abs_bp": float(np.percentile(np.abs(e[k]), 99)), "bias_bp": float(np.mean(e[k])),
                     "skill_vs_R0": sk0, "skill_vs_R0_lo": lo0, "skill_vs_R0_hi": hi0,
                     "skill_vs_R1": sk1, "skill_vs_R1_lo": lo1, "skill_vs_R1_hi": hi1,
                     **{f"rmse_c_{t.split()[0]}{t.split()[1]}": rmse * c for t, c in CENTS_PER_BP.items()}})
        tw = window_means(np.exp(x / 1e4), 3)
        errs = [1e4 * np.log(tw[r["end"] - secs[0]] / r["final"]) for r in wins.iter_rows(named=True)
                if 0 <= r["end"] - secs[0] < len(tw) and np.isfinite(tw[r["end"] - secs[0]])]
        a = np.abs(np.array(errs)) if errs else np.array([np.nan])
        tw_rows.append({"day": day, "fold": fold, "rung": k, "windows": len(errs), "median_abs_bp": float(np.median(a)),
                        "p95_abs_bp": float(np.percentile(a, 95)), "max_abs_bp": float(a.max())})
    return pl.DataFrame(rows), pl.DataFrame(tw_rows)


# ---- plots --------------------------------------------------------------------------------------------


def plot_signature(sig: pl.DataFrame, sf: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from .s0_report import COLOR
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    for s in VENUES:
        g = sig.filter(pl.col("venue") == s).sort("delta_bins")
        f = sf.filter(pl.col("venue") == s).row(0, named=True)
        d = g["delta_bins"].to_numpy() / 10
        ax[0].plot(d, g["msq_bp2"], "o-", color=COLOR[s], label=LABEL[s], ms=4)
        ax[0].plot([0] + list(d), [f["intercept_bp2"] + f["slope_bp2_per_bin"] * 10 * x for x in [0] + list(d)], ":", color=COLOR[s], lw=1)
        resid = g["msq_bp2"].to_numpy() - f["slope_bp2_per_bin"] * g["delta_bins"].to_numpy()
        ax[1].plot(d, resid, "o-", color=COLOR[s], label=f"{LABEL[s]}: 2r² = {f['intercept_bp2']:.3f}", ms=4)
    ax[0].set(xlabel="step Δ (s)", ylabel="mean squared change (bp²)", title="Signature plot: E[(Δy)²] = σ²Δ + 2r²")
    ax[1].axhline(0, color="grey", lw=0.8)
    ax[1].axvline(SIG_FIT_MIN / 10, color="grey", lw=0.8, ls="--")
    ax[1].set(xlabel="step Δ (s)", ylabel="mean squared change − σ²Δ (bp²)", title="What is left after the true-price part: the noise 2r²")
    ax[0].legend(fontsize=8)
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "signature.png", dpi=130)
    plt.close(fig)


def plot_rungs(sc: pl.DataFrame, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    names = sc["rung"].unique(maintain_order=True).to_list()
    days = sc["day"].unique(maintain_order=True).to_list()
    fig, ax = plt.subplots(figsize=(11, 4.8))
    wbar = 0.8 / len(days)
    for j, d in enumerate(days):
        g = sc.filter(pl.col("day") == d)
        vals = [g.filter(pl.col("rung") == n)["rmse_bp"].item() for n in names]
        fold = g["fold"][0]
        ax.barh(np.arange(len(names)) + j * wbar, vals, height=wbar, label=f"{d} ({fold})")
    ax.set_yticks(np.arange(len(names)) + wbar * (len(days) - 1) / 2)
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    ax.set(xlabel="RMSE vs the Chainlink print (bp), lower is better", title="How well each candidate predicts Chainlink (walk-forward, same seconds)")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "rungs.png", dpi=130)
    plt.close(fig)


# ---- run ------------------------------------------------------------------------------------------------


def run(root: Path, days: list[str], out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    secs, O = load_oracles(root, days)
    cl = 1e4 * np.log(O["chainlink"]["value"])
    t0, V = venue_series(root, days, "micro")
    _, Vmid = venue_series(root, days, "mid")
    beta = usdt_series(root, days, t0, len(V["bn_perp"]))
    beta_s = trailing_median(at_seconds(t0, beta, secs), 60, 30)
    keep100 = np.isfinite(np.vstack([V[s] for s in VENUES])).all(0)
    sday = (secs * NS).astype("datetime64[ns]").astype("datetime64[D]").astype(str)
    folds = [(k, d, np.isin(sday, days[:k]), sday == d) for k, d in enumerate(days[1:], start=1)]
    log.info("converting %d venues × %d lags (+ %d smoothing windows for the grid search)", len(VENUES), len(LAGS), len(WS) - 1)
    C = Converted(secs, t0, V, Vmid, beta_s, cl)
    grid = train_mse_grid(C, cl, [tr for _, _, tr, _ in folds])
    W = resolved_windows(secs, Path("research/s2/windows.parquet"))
    scores, tws, params = [], [], {}
    for j, (k, d, train, test) in enumerate(folds):
        fold = "lockbox" if d == days[-1] else "test"
        P = fit_fold(C, cl, train, j, grid, V, keep100, t0, secs)
        R = rungs(C, P)
        s_, t_ = score_fold(R, cl, test, secs, W, d, fold)
        scores.append(s_)
        tws.append(t_)
        params[d] = P
        log.info("%s: fitted on %s (%d s), scored %d s", d, days[:k], P["n_train"], s_["seconds"][0])
    sc, tw = pl.concat(scores), pl.concat(tws)
    wt = pl.DataFrame([{"day": d, "method": m, **{s: float(P[m][i]) for i, s in enumerate(VENUES)}}
                       for d, P in params.items() for m in ("w_sig", "w_hat", "w_ls", "w_ls_smooth")])
    nz = pl.DataFrame([{"day": d, "venue": s, "lag_ms": 100 * P["lag1"][s], "smoothed_lag_ms": 100 * P["lagw"][s][0], "smooth_window_ms": 100 * P["lagw"][s][1],
                        "r_sig_bp": float(np.sqrt(max(P["r2_sig"][i], 0))), "r2_sig_bp2": float(P["r2_sig"][i]),
                        "r_pair_bp": float(np.sqrt(max(P["r2_hat"][i], 0))), "r2_pair_bp2": float(P["r2_hat"][i])}
                       for d, P in params.items() for i, s in enumerate(VENUES)])
    last = params[days[-1]]
    plot_signature(last["sig"], last["sig_fit"], out)
    plot_rungs(sc, out)
    f = lambda df: df.with_columns([pl.col(c).round(3) for c, t in df.schema.items() if t == pl.Float64])
    md = [f"# S4 step 1 tables — {', '.join(days)} (walk-forward; fitted on earlier days, scored on each day)", "",
          "## Per venue: lag, noise (signature plot and pairwise), per fold", _md(f(nz)),
          "## Weights per method, per fold", _md(f(wt)),
          "## Signature plot used for the lockbox fold (train days), mean squared change by step", _md(f(last["sig"].pivot(on="venue", index="delta_bins", values="msq_bp2"))),
          "## Scores vs the Chainlink print, same seconds for every candidate", _md(f(sc.drop("fold"))),
          "## Settlement rebuild (mean over [T−62, T−3] vs finalPrice)", _md(f(tw.drop("fold")))]
    (out / "tables.md").write_text("\n".join(md))
    for name, df in (("scores", sc), ("rebuild", tw), ("weights", wt), ("venues", nz), ("signature", last["sig"])):
        df.write_csv(out / f"{name}.csv")
    json.dump({"days": days, "venues": VENUES}, (out / "headline.json").open("w"))
    return out / "tables.md"
