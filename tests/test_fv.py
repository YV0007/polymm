"""The fair-value harness recovers known answers on synthetic data (D-054): basis, table helpers, the stacked
ridge, the λ rule, the Kalman benchmark, the metrics, and the judge end to end on a fake store."""
import math

import numpy as np
import polars as pl

from polymm.fv import basis as B
from polymm.fv import config as C
from polymm.fv import data as D
from polymm.fv import fit as F
from polymm.fv import judge as J
from polymm.fv import kalman as KF
from polymm.fv import metrics as M
from polymm.fv import stats as S

H = len(C.HORIZONS_S)


def test_basis_shape_plateau_half_time():
    P = B.Phi()
    assert P.shape == (H, len(C.SPEEDS_S)) and np.all(np.diff(P, axis=0) >= -1e-12)
    a = np.array([[0.2, 0.0, 0.5, 0.0, 0.3]])
    assert math.isclose(B.plateau(a)[0], 1.0)
    # one block with θ = 1 s: half-time is ln 2
    assert abs(B.half_time(np.array([0, 0, 1.0, 0, 0])) - math.log(2)) < 0.01


def test_sign_threshold_and_hash():
    assert C.sign_threshold(13) == 10 and C.sign_threshold(10) == 9
    assert C.config_hash() == C.config_hash() and len(C.config_hash()) == 12


def test_ffill_and_warmup_and_sigma():
    pres = np.array([False, True, False, False, True, False])
    assert D.ffill_idx(pres).tolist() == [-1, 1, 1, 1, 4, 4]
    t = np.arange(0, 10 * D.STEP_NS, D.STEP_NS)
    m = D.warmup_mask(t, np.array([0, 5]), np.array([1, 2]), 0.2)
    assert m.tolist() == [True, True, True, False, False, True, True, True, False, False]
    lnB = np.cumsum(np.full(2000, 1e-4))  # constant 1 bp per second → σ = 1e-4 per √s
    sg = D.trailing_sigma(lnB, 900, 450)
    assert np.isnan(sg[100]) and abs(sg[-1] - 1e-4) < 1e-9


def test_slope_matches_numeric_derivative():
    # the slope is ∂x/∂lnB of x = logit Φ((lnB − lnK)/(σ√τ)); compare with a finite difference
    K, sigma, teff = np.array([60000.0]), np.array([5e-5]), np.array([300.0])
    for lnB in (np.log(60000.0), np.log(60050.0), np.log(59900.0)):
        s, p = D.slope_logodds(np.array([lnB]), K, sigma, teff)
        eps = 1e-6
        _, p1 = D.slope_logodds(np.array([lnB + eps]), K, sigma, teff)
        _, p0 = D.slope_logodds(np.array([lnB - eps]), K, sigma, teff)
        x1, x0 = np.log(p1 / (1 - p1)), np.log(p0 / (1 - p0))
        assert abs(s[0] - (x1 - x0)[0] / (2 * eps)) / s[0] < 1e-3


def _fake_day(seed: int, n: int = 60_000, a_true=(0.05, 0.1, 0.3, 0.1, 0.05), noise=1.0, feats=("g",)) -> dict:
    """A day table whose target is a planted curve on a Gaussian feature plus horizon-growing noise."""
    rng = np.random.default_rng(seed)
    g = rng.normal(0, 0.1, n)
    beta = B.curve(np.array([a_true]), np.asarray(C.HORIZONS_S))[0]
    y = np.empty((H, n), dtype=np.float32)
    for j, h in enumerate(C.HORIZONS_S):
        y[j] = (beta[j] * g + rng.normal(0, noise * 0.02 * math.sqrt(h / 0.1), n)).astype(np.float32)
    x = rng.normal(0, 0.5, n)
    ok = np.ones(n, dtype=bool)
    d = {"t": np.arange(n) * D.STEP_NS, "win": np.zeros(n, dtype=np.int64), "x": x.astype(np.float32), "p": (1 / (1 + np.exp(-x))).astype(np.float32),
         "g": g.astype(np.float32), "y": y, "yok": np.ones((H, n), dtype=bool), "fit_ok": ok, "score_ok": ok, "last_ok": np.zeros(n, dtype=bool),
         "w": np.ones(n, dtype=np.float32), "jump": np.abs(g) > 0.15, "session": np.zeros(n, dtype=np.int8), "tau_bucket": np.zeros(n, dtype=np.int8),
         "move_bucket": np.zeros(n, dtype=np.int8), "book_ok": ok, "spot_ok": ok, "lnB": np.cumsum(rng.normal(0, 1e-5, n)).astype(np.float32),
         "s": np.full(n, 1000.0, dtype=np.float32), "tau": np.full(n, 400.0, dtype=np.float32), "sigma": np.full(n, 5e-5, dtype=np.float32)}
    return d


def test_fit_recovers_planted_curve_and_free_fit_agrees():
    a_true = (0.05, 0.1, 0.3, 0.1, 0.05)
    stats = [S.day_stats(_fake_day(s, a_true=a_true), ["g"]) for s in range(3)]
    r = F.fit_dictionary(stats, "W3_horizon_huber")
    beta = B.curve(np.array([a_true]), np.asarray(C.HORIZONS_S))[0]
    assert np.allclose(r["B"][0], beta, atol=0.02), (r["B"][0], beta)
    assert abs(r["plateau"][0] - sum(a_true)) < 0.03
    free = F.fit_free(stats)
    assert np.allclose(free[0], beta, atol=0.03)
    # W1 and W2 agree with W3 on Gaussian noise (no outliers to down-weight)
    r1 = F.fit_dictionary(stats, "W1_none"); r2 = F.fit_dictionary(stats, "W2_horizon")
    assert np.allclose(r1["B"][0], r["B"][0], atol=0.02) and np.allclose(r2["B"][0], r["B"][0], atol=0.02)


def test_lambda_rule_prefers_small_penalty_on_clean_data():
    stats = [S.day_stats(_fake_day(s), ["g"]) for s in range(3)]
    lam, losses = F.choose_lambda(stats, F.horizon_weights(stats, "W2_horizon"), "plain")
    assert lam <= 1e-2 and losses[lam] <= losses[1.0]


def test_kalman_recovers_absorption_rate():
    # simulate the state space with κ = 0.16, π = 1 and tick-free observations
    rng = np.random.default_rng(3)
    n, kappa = 200_000, 0.16
    u = rng.normal(0, 0.02, n)
    g, x = 0.0, 0.0
    xs = np.empty(n)
    for i in range(n):
        dx = kappa * g + rng.normal(0, 0.004)
        x += dx
        g = (1 - kappa) * g + u[i] + rng.normal(0, 0.002)
        xs[i] = x
    lnB = np.cumsum(u) / 1000.0
    d = {"x": xs.astype(np.float32), "lnB": lnB.astype(np.float32), "s": np.full(n, 1000.0, dtype=np.float32), "book_ok": np.ones(n, bool), "spot_ok": np.ones(n, bool), "win": np.zeros(n, np.int64)}
    best, _ = KF.choose([KF.day_sse(d)])
    assert best[0] == 0.16 and best[2] == 1.0, best


def test_metrics_tick_capture_batch_se():
    x = np.zeros(6); y = np.array([[0.1, -0.1, 0.0, 0.1, 0.0, 0.0]]); yhat = np.array([[0.1, 0.1, 0.0, 0.0, 0.1, 0.0]])
    tc = M.tick_crossing(x, y, yhat, 0, np.ones(6, bool))
    # predicted moves: rows 0, 1, 4 (0.1 log-odds ≈ 2.5 ¢); actual moves: rows 0, 1, 3; hit = row 0 only
    assert tc["n_pred"] == 3 and tc["n_actual"] == 3 and math.isclose(tc["precision"], 1 / 3) and math.isclose(tc["recall"], 1 / 3)
    yh = np.arange(1.0, 13.0)
    sl, cr = M.capture(2 * yh, yh)
    assert math.isclose(sl, 2.0) and math.isclose(cr, 1.0)
    se, nb = M.batch_se(np.r_[np.ones(300), np.zeros(300)], np.ones(600, bool), 100, min_rows=10)
    assert nb == 6 and se > 0


class _FakeStore:
    def __init__(self, days):
        self.days = days
        self._t = {d: _fake_day(i + 10, n=40_000) for i, d in enumerate(days)}
        self.feats = ["g"]

    def table(self, day):
        return self._t[day]

    def pieces(self, day):
        t = self._t[day]
        return {"stats": S.day_stats(t, ["g"]), "kalman": KF.day_sse(t), "summary": D.day_summary(t) | {"moves_ge5bp_1s": 0}, "day": day}


def test_judge_end_to_end_on_synthetic_days():
    days = [f"2026-01-0{i}" for i in range(1, 6)]
    R = J.run_judge(_FakeStore(days), days, ["g"])
    assert len(R["folds"]) == len(days) - C.MIN_TRAIN_DAYS
    d14 = R["d14_model"].filter((pl.col("bench") == "zero") & (pl.col("block") == "all"))
    # a planted linear signal: the model beats zero on every fold at every horizon
    assert (d14["wins"] == d14["n"]).all() and (d14["mean"] > 0).all()
    # Gaussian noise, no outliers: the three weightings give the same curve to within a few thousandths
    assert (R["d13"]["delta_vs_W2"].abs() < 0.02).all()
    assert set(R["summary"]["metric"].unique().to_list()) >= {"cent_rmse", "cent_mae", "capture_slope", "tick_precision"}
